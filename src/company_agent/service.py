"""Conversations: starts turns, takes decisions, and reports what happens as events."""

from __future__ import annotations

import asyncio
import logging
import uuid
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from dataclasses import dataclass, replace
from datetime import UTC, datetime
from typing import Any, Self

import aiosqlite
from langchain_core.language_models import BaseChatModel
from langchain_core.messages import AIMessage, AIMessageChunk, AnyMessage, HumanMessage
from langchain_core.runnables import RunnableConfig
from langgraph.checkpoint.sqlite.aio import AsyncSqliteSaver
from langgraph.types import Command

from company_agent.agent.graph import (
    Agent,
    AgentContext,
    build_agent,
    close_interrupted,
)
from company_agent.agent.prompt import question, question_text
from company_agent.agent.record import sources_of, steps_of, usage_of
from company_agent.agent.team import Team
from company_agent.agent.toolbox import Toolbox, ToolboxFactory
from company_agent.audit import AuditLog
from company_agent.identity import TokenIssuer
from company_agent.mock.people import PEOPLE
from company_agent.mock.store import MockStore
from company_agent.settings import Mode, Settings
from company_agent.trace import ROOT, TraceStore, TurnTrace

logger = logging.getLogger(__name__)

type Event = dict[str, Any]


class NotFound(Exception):
    """The conversation does not exist or belongs to someone else. Both look the same."""


class Conflict(Exception):
    """The conversation is in a state that does not allow this."""


@dataclass(frozen=True, slots=True)
class ThreadInfo:
    id: str
    title: str
    created: str
    mode: Mode


class ThreadTable:
    """Which conversation belongs to whom."""

    def __init__(self, connection: aiosqlite.Connection) -> None:
        self._connection = connection

    async def create_table(self) -> None:
        await self._connection.execute(
            "CREATE TABLE IF NOT EXISTS conversations "
            "(id TEXT PRIMARY KEY, owner TEXT NOT NULL, title TEXT NOT NULL, created TEXT NOT NULL)"
        )
        columns = await self._connection.execute_fetchall("PRAGMA table_info(conversations)")
        if "mode" not in [column[1] for column in columns]:
            # Conversations from before the team existed were answered by a single agent.
            await self._connection.execute(
                "ALTER TABLE conversations ADD COLUMN mode TEXT NOT NULL DEFAULT 'single'"
            )
        await self._connection.commit()

    async def add(self, owner: str, title: str, mode: Mode) -> ThreadInfo:
        info = ThreadInfo(
            uuid.uuid4().hex, title, datetime.now(UTC).isoformat(timespec="seconds"), mode
        )
        await self._connection.execute(
            "INSERT INTO conversations (id, owner, title, created, mode) VALUES (?, ?, ?, ?, ?)",
            (info.id, owner, info.title, info.created, info.mode),
        )
        await self._connection.commit()
        return info

    async def of(self, owner: str) -> list[ThreadInfo]:
        rows = await self._connection.execute_fetchall(
            "SELECT id, title, created, mode FROM conversations "
            "WHERE owner = ? ORDER BY rowid DESC",
            (owner,),
        )
        return [ThreadInfo(*row) for row in rows]

    async def mode_of(self, thread_id: str, owner: str) -> Mode | None:
        """The mode of a conversation, or None when this person has no such conversation."""
        rows = await self._connection.execute_fetchall(
            "SELECT mode FROM conversations WHERE id = ? AND owner = ?", (thread_id, owner)
        )
        return next((row[0] for row in rows), None)


class ChatService:
    def __init__(
        self,
        agents: dict[Mode, Agent],
        default_mode: Mode,
        toolboxes: ToolboxFactory,
        threads: ThreadTable,
        store: MockStore,
        traces: TraceStore,
    ) -> None:
        self._traces = traces
        self._default_mode = default_mode
        self._agents = agents
        self._toolboxes = toolboxes
        self._threads = threads
        self._store = store
        self._running: dict[str, asyncio.Task[None]] = {}

    @classmethod
    @asynccontextmanager
    async def open(
        cls,
        settings: Settings,
        model: BaseChatModel,
        store: MockStore,
        specialist_model: BaseChatModel | None = None,
    ) -> AsyncIterator[Self]:
        settings.data_dir.mkdir(parents=True, exist_ok=True)
        toolboxes = ToolboxFactory(
            settings.systems(),
            TokenIssuer(settings.signing_secret()),
            settings.tool_timeout_seconds,
        )
        audit = AuditLog(settings.data_dir / "audit.jsonl")
        async with (
            aiosqlite.connect(settings.data_dir / "conversations.sqlite") as connection,
            AsyncSqliteSaver.from_conn_string(
                str(settings.data_dir / "checkpoints.sqlite")
            ) as checkpointer,
        ):
            threads = ThreadTable(connection)
            await threads.create_table()
            rounds, team = settings.max_tool_rounds, Team.load(settings.team_file)
            agents: dict[Mode, Agent] = {
                "single": build_agent(model, audit, checkpointer, rounds),
                "team": build_agent(model, audit, checkpointer, rounds, team, specialist_model),
            }
            traces = TraceStore(settings.data_dir / "traces.sqlite", settings.trace_content)
            service = cls(agents, settings.mode, toolboxes, threads, store, traces)
            try:
                yield service
            finally:
                # Let running turns finish their current writes before the database closes.
                if service._running:
                    await asyncio.wait(list(service._running.values()), timeout=30)
                traces.close()

    async def toolbox(self, email: str) -> Toolbox:
        return await self._toolboxes.open(email)

    async def threads(self, email: str) -> list[ThreadInfo]:
        return await self._threads.of(email)

    async def create_thread(
        self, email: str, first_question: str, mode: Mode | None = None
    ) -> ThreadInfo:
        title = " ".join(first_question.split())
        if len(title) > 60:
            title = f"{title[:57]}..."
        return await self._threads.add(email, title, mode or self._default_mode)

    async def history(self, email: str, thread_id: str) -> dict[str, Any]:
        """The conversation in the form the page shows it."""
        mode = await self._mode(email, thread_id)
        state = await self._agents[mode].aget_state(_config(thread_id))
        return {
            "mode": mode,
            "turns": _turns(state.values.get("messages", [])),
            "waiting": _waiting(state),
            "running": thread_id in self._running,
        }

    async def trace(self, email: str, thread_id: str) -> list[dict[str, Any]]:
        """All steps of a conversation, without their content."""
        agent = self._agents[await self._mode(email, thread_id)]
        waiting = _waiting(await agent.aget_state(_config(thread_id)))
        if thread_id not in self._running and not waiting:
            self._traces.close_interrupted(thread_id)
        return self._traces.steps(thread_id)

    async def step(self, email: str, thread_id: str, turn: int, step_id: str) -> dict[str, Any]:
        """What was sent and received in one step."""
        await self._mode(email, thread_id)
        content = self._traces.content(thread_id, turn, step_id)
        if content is None:
            raise NotFound
        return {**content, "kept": self._traces.keep_content}

    async def ask(self, email: str, thread_id: str, text: str) -> AsyncIterator[Event]:
        """Start a turn. Its events can be read, but it also goes on when nobody reads them."""
        agent = self._agents[await self._mode(email, thread_id)]
        async with self._starting(thread_id):
            config = _config(thread_id)
            state = await agent.aget_state(config)
            if _waiting(state):
                raise Conflict("Decide on the waiting actions first.")
            unfinished = state.values.get("messages", []) if state.next else []
            if results := close_interrupted(unfinished):
                await agent.aupdate_state(config, {"messages": results}, as_node="stop")
            message = question(text, self._store.today())
            turn = _count_questions(state) + 1
            TurnTrace(self._traces, thread_id, turn).close_earlier()
            return await self._start(agent, email, thread_id, turn, {"messages": [message]}, text)

    async def decide(
        self, email: str, thread_id: str, decisions: dict[str, dict[str, Any]]
    ) -> AsyncIterator[Event]:
        """Continue a turn that waits for the person."""
        agent = self._agents[await self._mode(email, thread_id)]
        async with self._starting(thread_id):
            state = await agent.aget_state(_config(thread_id))
            waiting = _waiting(state)
            if not waiting:
                raise Conflict("No action is waiting.")
            if set(decisions) != {action["id"] for action in waiting}:
                raise Conflict("Decide on each waiting action.")
            # Several agents can wait at once. Each interrupt gets the decisions on its own actions.
            answers = {
                item.id: {action["id"]: decisions[action["id"]] for action in item.value}
                for item in state.interrupts
            }
            turn = _count_questions(state)
            return await self._start(agent, email, thread_id, turn, Command(resume=answers))

    async def wait(self, thread_id: str) -> None:
        """Wait until the running turn of a conversation is finished."""
        if task := self._running.get(thread_id):
            await asyncio.wait([task])

    async def _mode(self, email: str, thread_id: str) -> Mode:
        mode = await self._threads.mode_of(thread_id, email)
        if mode is None:
            raise NotFound
        return mode

    @asynccontextmanager
    async def _starting(self, thread_id: str) -> AsyncIterator[None]:
        """Only one turn at a time. The place is taken before the first await."""
        if thread_id in self._running:
            raise Conflict("The assistant is still working on the last message.")
        placeholder = asyncio.get_running_loop().create_task(asyncio.sleep(3600))
        self._running[thread_id] = placeholder
        try:
            yield
        finally:
            placeholder.cancel()
            if self._running.get(thread_id) is placeholder:
                del self._running[thread_id]

    async def _start(
        self,
        agent: Agent,
        email: str,
        thread_id: str,
        turn: int,
        graph_input: Any,
        text: str | None = None,
    ) -> AsyncIterator[Event]:
        toolbox = await self._toolboxes.open(email)
        trace = TurnTrace(self._traces, thread_id, turn)
        context = AgentContext(PEOPLE[email], thread_id, toolbox, self._store.today(), trace)
        name = "Coordinator" if agent is self._agents["team"] else "Assistant"
        events: asyncio.Queue[Event | None] = asyncio.Queue()
        # The first step begins and ends outside the graph, where there is no stream to write to.
        root = replace(trace, emit=events.put_nowait)

        async def run() -> None:
            try:
                root.start(ROOT, "agent", name, "", {"question": text})
                async for event in _events(agent, graph_input, context):
                    if event["type"] == "approval":
                        root.wait(ROOT)
                    elif event["type"] == "answer":
                        root.finish(ROOT, "ok", {"answer": event["text"]})
                    events.put_nowait(event)
            except Exception as error:
                logger.exception("The turn failed")
                root.finish(ROOT, "failed", {"error": _explain(error)})
                events.put_nowait({"type": "error", "message": _explain(error)})
            finally:
                self._running.pop(thread_id, None)
                events.put_nowait(None)

        self._running[thread_id] = asyncio.create_task(run())

        async def read() -> AsyncIterator[Event]:
            while (event := await events.get()) is not None:
                yield event

        return read()


async def _events(agent: Agent, graph_input: Any, context: AgentContext) -> AsyncIterator[Event]:
    config = _config(context.thread_id)
    stream = agent.astream(
        graph_input, config, context=context, stream_mode=["messages", "custom"], subgraphs=True
    )
    async for path, mode, data in stream:
        if mode == "custom" and isinstance(data, dict):
            yield data
        # `path` is empty for the agent that talks to the person. Specialists write only reports.
        elif not path and isinstance(data[0], AIMessageChunk) and data[0].text:
            yield {"type": "text", "text": str(data[0].text)}
    state = await agent.aget_state(config)
    if waiting := _waiting(state):
        yield {"type": "approval", "actions": waiting}
    else:
        yield {"type": "answer", **_turns(state.values["messages"])[-1]}


def _config(thread_id: str) -> RunnableConfig:
    return {"configurable": {"thread_id": thread_id}, "recursion_limit": 1000}


def _count_questions(state: Any) -> int:
    messages = state.values.get("messages", [])
    return sum(isinstance(message, HumanMessage) for message in messages)


def _waiting(state: Any) -> list[dict[str, Any]]:
    return [action for item in state.interrupts for action in item.value]


def _turns(messages: list[AnyMessage]) -> list[dict[str, Any]]:
    """Group messages by question: what was asked, what was done, what was answered."""
    starts = [n for n, message in enumerate(messages) if isinstance(message, HumanMessage)]
    turns = []
    for start, end in zip(starts, [*starts[1:], len(messages)], strict=True):
        asked, *rest = messages[start:end]
        steps = steps_of(rest)
        answers = [str(message.text) for message in rest if isinstance(message, AIMessage)]
        turns.append(
            {
                "question": question_text(asked) if isinstance(asked, HumanMessage) else "",
                "steps": steps,
                "sources": sources_of(steps),
                "text": answers[-1] if answers else "",
                "usage": usage_of(rest),
            }
        )
    return turns


def _explain(error: Exception) -> str:
    """A message for the page. Details stay in the log, because they can contain data."""
    name = type(error).__name__
    if "Authentication" in name or "authentication" in str(error):
        return "The Claude API needs credentials. See 'Connect a model' in the README."
    if name == "ClaudeCodeError":
        return str(error)
    return f"The assistant could not finish ({name}). The log has the details."
