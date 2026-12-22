"""The LangGraph graph.

    prepare -> agent -> review -> tools -> agent -> ... -> end
                    \\-> stop (limit ignored)

With a team, `agent` is the coordinator. Between `review` and `tools`, each task goes to the node of
its specialist, all at the same time. A specialist node runs this same graph as a subgraph, with
fewer tools. See `team.py` for who has which tools.

`review` decides and asks, `tools` executes and records. They are separate on purpose: LangGraph
runs an interrupted node again from its start, so a node that asks must not have changed anything.
"""

from __future__ import annotations

import asyncio
import json
import logging
import uuid
from collections.abc import Sequence
from dataclasses import dataclass, replace
from datetime import date
from typing import Annotated, Any, Literal, TypedDict

from langchain_core.language_models import BaseChatModel
from langchain_core.messages import (
    AIMessage,
    AnyMessage,
    SystemMessage,
    ToolCall,
    ToolMessage,
)
from langgraph.checkpoint.base import BaseCheckpointSaver
from langgraph.config import get_stream_writer
from langgraph.errors import GraphBubbleUp
from langgraph.graph import END, START, StateGraph, add_messages
from langgraph.graph.state import CompiledStateGraph
from langgraph.runtime import Runtime
from langgraph.types import Send, interrupt

from company_agent.agent.policy import reason_to_ask
from company_agent.agent.prompt import (
    coordinator_prompt,
    question,
    specialist_prompt,
    system_prompt,
)
from company_agent.agent.record import MODEL_CALL, SHOWN_AS, outcome_of, steps_of, usage_of
from company_agent.agent.team import Specialist, Team
from company_agent.agent.toolbox import SystemTool, Toolbox
from company_agent.audit import AuditLog, Decision
from company_agent.mock.people import Person
from company_agent.trace import ROOT, TurnTrace, readable

logger = logging.getLogger(__name__)

MAX_RESULT_CHARACTERS = 40_000

LIMIT_REACHED = (
    "Not run: the limit of tool rounds for this question is reached. Answer now with the facts you "
    "have, and say what is missing."
)
STOPPED = "I stopped because this question needed too many steps. Please ask a narrower question."
REFUSED = "The model declined to answer this request."
CUT_OFF = "The answer became too long and was cut off. Please ask for less at once."
UNKNOWN_OUTCOME = (
    "Outcome unknown: the application stopped before this call was recorded. It may have run or "
    "not. Check the system before repeating it."
)


class AgentState(TypedDict, total=False):
    messages: Annotated[list[AnyMessage], add_messages]
    # Written at the start of a conversation and then kept: the model API rejects a conversation
    # whose instructions or tools changed.
    system_prompt: str
    tool_definitions: list[dict[str, Any]]
    # Tool rounds since the last question.
    rounds: int
    # What the person decided, by the id of the tool call.
    decisions: dict[str, dict[str, Any]]


@dataclass(frozen=True, slots=True)
class AgentContext:
    """What a run needs and what is not stored in the conversation."""

    person: Person
    thread_id: str
    toolbox: Toolbox
    today: date
    trace: TurnTrace
    # Set while a specialist works: its label, the call that gave it the task, and its trace step.
    agent: str = ""
    task_id: str = ""
    step: str = ROOT


class Assignment(TypedDict):
    """What a specialist node receives. The conversation is deliberately not part of it."""

    call: ToolCall


type Agent = CompiledStateGraph[AgentState, AgentContext, AgentState, AgentState]


def build_agent(
    model: BaseChatModel,
    audit: AuditLog,
    checkpointer: BaseCheckpointSaver[Any] | None,
    max_rounds: int,
    team: Team | None = None,
    specialist_model: BaseChatModel | None = None,
) -> Agent:
    """A single agent, or with `team` a coordinator and its specialists."""

    def own_toolbox(runtime: Runtime[AgentContext]) -> Toolbox:
        everything = runtime.context.toolbox
        return team.coordinator_toolbox(everything) if team else everything

    def prepare(state: AgentState, runtime: Runtime[AgentContext]) -> AgentState:
        update: AgentState = {"rounds": 0, "decisions": {}}
        if not state.get("system_prompt"):
            person, everything = runtime.context.person, runtime.context.toolbox
            definitions = [tool.definition() for tool in own_toolbox(runtime).tools.values()]
            if team:
                members = team.available(everything)
                update["system_prompt"] = coordinator_prompt(person, everything, members)
                definitions = [member.definition() for member in members] + definitions
            else:
                update["system_prompt"] = system_prompt(person, everything)
            update["tool_definitions"] = definitions
        return update

    async def agent(state: AgentState, runtime: Runtime[AgentContext]) -> AgentState:
        context, step = runtime.context, uuid.uuid4().hex
        messages = [SystemMessage(state["system_prompt"]), *state["messages"]]
        context.trace.start(
            step,
            "model",
            str(getattr(model, "model", model._llm_type)),
            context.step,
            {
                "messages": readable(messages),
                "tools": [tool["name"] for tool in state["tool_definitions"]],
            },
            effort=getattr(model, "effort", None),
        )
        try:
            reply = _usable(await model.bind_tools(state["tool_definitions"]).ainvoke(messages))
        except BaseException as error:
            context.trace.finish(step, "failed", {"error": type(error).__name__})
            raise
        context.trace.finish(
            step, "ok", readable([reply])[0], usage=usage_of([reply]), calls=len(reply.tool_calls)
        )
        return {"messages": [reply]}

    def after_agent(state: AgentState) -> Literal["review", "stop", "__end__"]:
        if not _open_calls(state["messages"]):
            return "__end__"
        return "stop" if state["rounds"] > max_rounds else "review"

    def review(state: AgentState, runtime: Runtime[AgentContext]) -> AgentState:
        if state["rounds"] >= max_rounds:
            return {}
        toolbox = own_toolbox(runtime)
        waiting = []
        for call in _open_calls(state["messages"]):
            tool = toolbox.tools.get(call["name"])
            if tool is None:
                continue
            if reason := reason_to_ask(toolbox, call["name"], call["args"]):
                waiting.append({**_describe(runtime.context, tool, call), "reason": reason})
        if not waiting:
            return {}
        # This node runs again after the decision. Its steps then continue with their first start.
        context = runtime.context
        for action in waiting:
            context.trace.start(
                f"{context.step}/{action['id']}/approval",
                "approval",
                action["tool"],
                context.step,
                {"arguments": action["arguments"], "reason": action["reason"]},
                system=action["system"],
            )
        answers = interrupt(waiting)
        for action in waiting:
            answer = answers.get(action["id"], {})
            context.trace.finish(
                f"{context.step}/{action['id']}/approval",
                "ok",
                answer,
                decision="approved" if answer.get("approved") is True else "rejected",
            )
        return {"decisions": {**state["decisions"], **answers}}

    async def tools(state: AgentState, runtime: Runtime[AgentContext]) -> AgentState:
        calls = _open_calls(state["messages"])
        if state["rounds"] >= max_rounds:
            return {
                "messages": [_failed(call, LIMIT_REACHED) for call in calls],
                "rounds": state["rounds"] + 1,
            }
        toolbox = own_toolbox(runtime)
        context = replace(runtime.context, toolbox=toolbox)

        async def run(call: ToolCall) -> ToolMessage:
            return await _run_call(call, state["decisions"], context, audit)

        def is_read(call: ToolCall) -> bool:
            tool = toolbox.tools.get(call["name"])
            return tool is None or tool.read_only

        # Reads run together. Changes run one after the other, in the order the person saw.
        by_id: dict[str | None, ToolMessage] = {}
        reads = [call for call in calls if is_read(call)]
        for call, result in zip(
            reads, await asyncio.gather(*(run(call) for call in reads)), strict=True
        ):
            by_id[call["id"]] = result
        for call in calls:
            if call["id"] not in by_id:
                by_id[call["id"]] = await run(call)
        return {
            "messages": [by_id[call["id"]] for call in calls],
            "rounds": state["rounds"] + 1,
            # A decision counts for one action only, even if a later call had the same id.
            "decisions": {},
        }

    def stop(state: AgentState) -> AgentState:
        results = [_failed(call, LIMIT_REACHED) for call in _open_calls(state["messages"])]
        return {"messages": [*results, AIMessage(STOPPED)]}

    graph = StateGraph(AgentState, context_schema=AgentContext)
    graph.add_node("prepare", prepare)
    graph.add_node("agent", agent)
    graph.add_node("review", review)
    graph.add_node("tools", tools)
    graph.add_node("stop", stop)
    graph.add_edge(START, "prepare")
    graph.add_edge("prepare", "agent")
    graph.add_conditional_edges("agent", after_agent)
    if team:
        # Specialists use the same graph without a team, so they cannot delegate further.
        worker = build_agent(specialist_model or model, audit, None, max_rounds)
        for member in team.specialists:
            graph.add_node(member.tool_name, _specialist_node(member, worker, audit))
            graph.add_edge(member.tool_name, "tools")
        members = {member.tool_name for member in team.specialists}

        def hand_out(state: AgentState) -> list[Send] | Literal["tools"]:
            """One task per call. All of them run at once, and `tools` waits for the last."""
            if state["rounds"] >= max_rounds:
                return "tools"
            calls = [call for call in _open_calls(state["messages"]) if call["name"] in members]
            return [Send(call["name"], {"call": call}) for call in calls] or "tools"

        graph.add_conditional_edges("review", hand_out, [*sorted(members), "tools"])
    else:
        graph.add_edge("review", "tools")
    graph.add_edge("tools", "agent")
    graph.add_edge("stop", END)
    return graph.compile(checkpointer=checkpointer)


def _specialist_node(member: Specialist, worker: Agent, audit: AuditLog) -> Any:
    async def specialist(state: Assignment, runtime: Runtime[AgentContext]) -> AgentState:
        """Runs one task and gives back only the report.

        When the specialist waits for an approval, LangGraph runs this node again from its start.
        The subgraph then continues where it stopped, so nothing is looked up twice.
        """
        call, context = state["call"], runtime.context
        toolbox = member.toolbox(context.toolbox)
        shown: dict[str, Any] = {
            "id": call["id"],
            "tool": call["name"],
            "system": member.label,
            "read_only": False,
            "arguments": call["args"],
            "agent": context.agent,
            "task_id": context.task_id,
            "specialist": True,
        }
        write_event = get_stream_writer()
        write_event({"type": "tool_start", **shown})
        task = call["args"].get("task")
        step = f"{context.step}/{call['id']}"
        context.trace.start(step, "agent", member.label, context.step, {"task": task})
        if not toolbox.tools:
            message = _failed(call, f"The {member.label} specialist has no system available now.")
        elif not isinstance(task, str) or not task.strip():
            message = _failed(call, "The task is empty.")
        else:
            try:
                result = await worker.ainvoke(
                    {
                        "messages": [question(task, context.today)],
                        "system_prompt": specialist_prompt(context.person, toolbox, member),
                        "tool_definitions": [t.definition() for t in toolbox.tools.values()],
                    },
                    context=replace(
                        context,
                        toolbox=toolbox,
                        agent=member.label,
                        task_id=str(call["id"]),
                        step=step,
                    ),
                )
            except GraphBubbleUp:
                raise  # Not an error: the specialist waits for an approval.
            except Exception as error:
                logger.exception("The %s specialist failed", member.label)
                message = _failed(call, f"The specialist failed ({type(error).__name__}).")
            else:
                report = str(result["messages"][-1].text)
                shown |= {
                    "steps": steps_of(result["messages"]),
                    "usage": usage_of(result["messages"]),
                    "report": report,
                }
                if report in (STOPPED, REFUSED, CUT_OFF) or not report.strip():
                    message = _failed(call, f"The specialist gave no report. {report}".strip())
                else:
                    message = ToolMessage(
                        report, tool_call_id=str(call["id"]), name=call["name"], status="success"
                    )
        message.additional_kwargs = {SHOWN_AS: shown}
        context.trace.finish(
            step, "failed" if message.status == "error" else "ok", {"report": str(message.text)}
        )
        audit.record(
            person=context.person.email,
            thread=context.thread_id,
            agent="",
            tool=call["name"],
            arguments=call["args"],
            decision="automatic",
            outcome=message.status,
            detail=str(message.text)[:300] if message.status == "error" else "",
        )
        write_event({"type": "tool_end", **shown, **outcome_of(message)})
        return {"messages": [message]}

    return specialist


def close_interrupted(messages: Sequence[AnyMessage]) -> list[ToolMessage]:
    """All results for the last calls, so that the conversation can go on after an interruption.

    Results that exist are repeated on purpose. A specialist that finished before the interruption
    is visible in the state, but LangGraph has not saved it with the conversation yet. Messages
    that are saved already keep their id, so they are not doubled.
    """
    finished: list[ToolMessage] = []
    for message in reversed(messages):
        if not isinstance(message, ToolMessage):
            break
        finished.insert(0, message)
    return [*finished, *(_failed(call, UNKNOWN_OUTCOME) for call in _open_calls(messages))]


async def _run_call(
    call: ToolCall, decisions: dict[str, dict[str, Any]], context: AgentContext, audit: AuditLog
) -> ToolMessage:
    """Run one call if it is allowed, and record it in every case."""
    toolbox, call_id = context.toolbox, str(call["id"])
    tool = toolbox.tools.get(call["name"])
    description = _describe(context, tool, call)
    write_event = get_stream_writer()
    step = f"{context.step}/{call_id}"
    context.trace.start(
        step,
        "tool",
        call["name"],
        context.step,
        {"arguments": call["args"]},
        system=description["system"],
        read_only=description["read_only"],
    )

    def finish(message: ToolMessage, decision: Decision, ran: bool) -> ToolMessage:
        # Kept with the message, so that an old conversation can be shown without its systems.
        message = message.model_copy(
            update={"additional_kwargs": {SHOWN_AS: {**description, "decision": decision}}}
        )
        audit.record(
            person=context.person.email,
            thread=context.thread_id,
            agent=context.agent,
            tool=call["name"],
            arguments=call["args"],
            decision=decision,
            outcome=message.status if ran else "not run",
            detail=str(message.text)[:300] if message.status == "error" else "",
        )
        context.trace.finish(
            step,
            "failed" if message.status == "error" else "ok",
            {"result": str(message.text)},
            decision=decision,
            ran=ran,
        )
        write_event({"type": "tool_end", **description, **outcome_of(message)})
        return message

    if tool is None:
        text = f"The tool '{call['name']}' is not available to you now."
        return finish(_failed(call, text), "automatic", ran=False)

    decision: Decision = "automatic"
    # Checked again here, so that nothing runs without approval even if `review` was skipped.
    if reason_to_ask(toolbox, call["name"], call["args"]):
        answer = decisions.get(call_id, {})
        if answer.get("approved") is not True:
            reason = str(answer.get("reason") or "").strip()
            text = "Not run: the person rejected this action."
            return finish(
                _failed(call, f"{text} Reason: {reason}" if reason else text), "rejected", ran=False
            )
        decision = "approved"

    write_event({"type": "tool_start", **description})
    try:
        message: ToolMessage = await tool.tool.ainvoke(call)
    except Exception as error:
        logger.exception("%s failed", call["name"])
        message = _failed(call, f"The call failed ({type(error).__name__}).")
    return finish(_shortened(message), decision, ran=True)


def _describe(context: AgentContext, tool: SystemTool | None, call: ToolCall) -> dict[str, Any]:
    return {
        "id": call["id"],
        "tool": call["name"],
        "system": tool.system.label if tool else "",
        "read_only": tool.read_only if tool else False,
        "arguments": call["args"],
        "agent": context.agent,
        "task_id": context.task_id,
    }


def _open_calls(messages: Sequence[AnyMessage]) -> list[ToolCall]:
    """Tool calls of the last reply that have no result yet."""
    answered = set()
    for message in reversed(messages):
        if isinstance(message, ToolMessage):
            answered.add(message.tool_call_id)
        elif isinstance(message, AIMessage):
            return [call for call in message.tool_calls if call["id"] not in answered]
        else:
            return []
    return []


def _failed(call: ToolCall, text: str) -> ToolMessage:
    return ToolMessage(text, tool_call_id=str(call["id"]), name=call["name"], status="error")


def _shortened(message: ToolMessage) -> ToolMessage:
    text = str(message.text)
    if len(text) <= MAX_RESULT_CHARACTERS:
        return message
    note = (
        f"\n[Cut off after {MAX_RESULT_CHARACTERS} of {len(text)} characters. Narrow the request.]"
    )
    return message.model_copy(update={"content": text[:MAX_RESULT_CHARACTERS] + note})


def _usable(reply: AIMessage) -> AIMessage:
    """Mark the reply as a model call. Replace a refused or cut-off one as a whole, because its
    tool calls may be incomplete."""
    metadata = {**reply.response_metadata, MODEL_CALL: True}
    reason = reply.response_metadata.get("stop_reason")
    if reason == "refusal":
        logger.warning("Refused: %s", json.dumps(reply.response_metadata.get("stop_details")))
        text = REFUSED
    elif reason == "max_tokens":
        text = CUT_OFF
    else:
        return reply.model_copy(update={"response_metadata": metadata})
    return AIMessage(
        text, id=reply.id, usage_metadata=reply.usage_metadata, response_metadata=metadata
    )
