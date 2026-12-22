"""The graph: approval, limits, sources and recovery. The model is scripted, the servers run."""

from __future__ import annotations

from pathlib import Path

import pytest
from langchain_core.messages import AIMessage, ToolMessage

from company_agent.agent import graph as graph_module
from company_agent.agent.graph import AgentContext
from company_agent.agent.policy import reason_to_ask
from company_agent.agent.toolbox import SystemTool, Toolbox
from company_agent.audit import AuditLog
from company_agent.mock.people import PEOPLE
from company_agent.service import Conflict, NotFound
from company_agent.settings import Settings, SystemConfig
from company_agent.trace import TraceStore, TurnTrace
from conftest import ANA, MARKO, TODAY, ScriptedModel, Systems, calls, collect, free_port

NEW_ISSUE = ("jira_create_issue", {"project": "HEL", "title": "Cover for Marko"})
NEW_HOURS = ("tma_log_hours", {"project": "HEL", "date": "2026-05-12", "hours": 1})


def issue_titles(systems: Systems) -> list[str]:
    return [issue["title"] for issue in systems.store.read("jira")["issues"]]


async def test_an_answer_from_two_systems(systems: Systems) -> None:
    model = ScriptedModel(
        replies=[
            calls(
                ("bamboohr_whos_out", {"start_date": "2026-05-18", "end_date": "2026-05-22"}),
                ("jira_search_issues", {"assignee": MARKO, "open_only": True}),
                ("bamboohr_get_compensation", {"employee": "Marko Nikolov"}),
                ("onedrive_read_file", {"file_id": "F-404"}),
            ),
            AIMessage("Marko is away and has four open issues."),
            AIMessage("Stefan could take over."),
        ]
    )
    async with systems.chat(model) as chat:
        thread = await chat.create_thread(ANA, "Who is away?")
        events = await collect(await chat.ask(ANA, thread.id, "Who is away?"))
        await collect(await chat.ask(ANA, thread.id, "And who could take over?"))
        history = await chat.history(ANA, thread.id)

    answer = events[-1]
    assert answer["type"] == "answer"
    assert answer["text"] == "Marko is away and has four open issues."
    # OneDrive failed, so it is no source. BambooHR counts because one of its calls worked.
    assert answer["sources"] == ["BambooHR", "Jira"]
    assert [step["ok"] for step in answer["steps"]] == [True, True, False, False]
    assert [event["type"] for event in events].count("tool_end") == 4
    # The second question was sent with everything before it.
    assert "four open issues" in str(model.seen[-1])
    assert [turn["question"] for turn in history["turns"]] == [
        "Who is away?",
        "And who could take over?",
    ]
    assert all("Today is" not in turn["question"] for turn in history["turns"])


async def test_history_is_append_only(systems: Systems) -> None:
    """Claude Opus 5.6 rejects a conversation whose earlier part or tools changed."""
    model = ScriptedModel(
        replies=[calls(("jira_list_projects", {})), AIMessage("One"), AIMessage("Two")]
    )
    async with systems.chat(model) as chat:
        thread = await chat.create_thread(ANA, "x")
        await collect(await chat.ask(ANA, thread.id, "first"))
        await collect(await chat.ask(ANA, thread.id, "second"))
    for earlier, later in zip(model.seen, model.seen[1:], strict=False):
        assert [m.content for m in later[: len(earlier)]] == [m.content for m in earlier]
    assert all(tools == model.tools_seen[0] for tools in model.tools_seen)


async def test_a_change_waits_and_runs_once_after_approval(systems: Systems) -> None:
    model = ScriptedModel(replies=[calls(NEW_ISSUE), AIMessage("Created HEL-14.")])
    async with systems.chat(model) as chat:
        thread = await chat.create_thread(ANA, "x")
        events = await collect(await chat.ask(ANA, thread.id, "Create it"))
        [action] = events[-1]["actions"]
        assert events[-1]["type"] == "approval"
        assert action["system"] == "Jira"
        assert action["arguments"] == NEW_ISSUE[1]
        assert action["reason"] == "This changes data in Jira."
        assert "Cover for Marko" not in issue_titles(systems)

        with pytest.raises(Conflict):
            await chat.ask(ANA, thread.id, "Another question")
        with pytest.raises(NotFound):
            await chat.decide(MARKO, thread.id, {"call-0": {"approved": True}})
        await collect(await chat.decide(ANA, thread.id, {"call-0": {"approved": True}}))
        with pytest.raises(Conflict):
            await chat.decide(ANA, thread.id, {"call-0": {"approved": True}})

    assert issue_titles(systems).count("Cover for Marko") == 1
    [entry] = systems.audit
    assert (entry["person"], entry["decision"], entry["outcome"]) == (ANA, "approved", "success")


async def test_a_rejected_change_does_not_run(systems: Systems) -> None:
    model = ScriptedModel(replies=[calls(NEW_ISSUE), AIMessage("Understood.")])
    async with systems.chat(model) as chat:
        thread = await chat.create_thread(ANA, "x")
        await collect(await chat.ask(ANA, thread.id, "Create it"))
        decision = {"call-0": {"approved": False, "reason": "wrong project"}}
        await collect(await chat.decide(ANA, thread.id, decision))
    assert "Cover for Marko" not in issue_titles(systems)
    assert "wrong project" in str(model.seen[-1][-1].content)
    [entry] = systems.audit
    assert (entry["decision"], entry["outcome"]) == ("rejected", "not run")


async def test_each_change_has_its_own_decision(systems: Systems) -> None:
    hours_before = len(systems.store.read("tma")["entries"])
    model = ScriptedModel(replies=[calls(NEW_ISSUE, NEW_HOURS), AIMessage("Done.")])
    async with systems.chat(model) as chat:
        thread = await chat.create_thread(MARKO, "x")
        events = await collect(await chat.ask(MARKO, thread.id, "Do both"))
        assert len(events[-1]["actions"]) == 2
        with pytest.raises(Conflict, match="each"):
            await chat.decide(MARKO, thread.id, {"call-0": {"approved": True}})
        assert "Cover for Marko" not in issue_titles(systems)
        await collect(
            await chat.decide(
                MARKO, thread.id, {"call-0": {"approved": False}, "call-1": {"approved": True}}
            )
        )
    assert "Cover for Marko" not in issue_titles(systems)
    assert len(systems.store.read("tma")["entries"]) == hours_before + 1


async def test_a_decision_is_used_only_once(systems: Systems) -> None:
    """The second call has the same id as the approved one and must ask again."""
    model = ScriptedModel(replies=[calls(NEW_ISSUE), calls(NEW_HOURS)])
    async with systems.chat(model) as chat:
        thread = await chat.create_thread(ANA, "x")
        await collect(await chat.ask(ANA, thread.id, "Create it"))
        events = await collect(await chat.decide(ANA, thread.id, {"call-0": {"approved": True}}))
    assert events[-1]["type"] == "approval"
    assert events[-1]["actions"][0]["tool"] == "tma_log_hours"


async def test_an_open_approval_survives_a_restart(systems: Systems) -> None:
    async with systems.chat(ScriptedModel(replies=[calls(NEW_ISSUE)])) as chat:
        thread = await chat.create_thread(ANA, "x")
        await collect(await chat.ask(ANA, thread.id, "Create it"))
    async with systems.chat(ScriptedModel(replies=[AIMessage("Created.")])) as chat:
        [action] = (await chat.history(ANA, thread.id))["waiting"]
        await collect(await chat.decide(ANA, thread.id, {action["id"]: {"approved": True}}))
    assert issue_titles(systems).count("Cover for Marko") == 1


async def test_the_execution_step_checks_approval_itself(
    systems: Systems, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """Even without the asking step, nothing runs without a decision."""
    toolbox = await systems.toolbox(ANA)
    trace = TurnTrace(TraceStore(tmp_path / "traces.sqlite"), "t", 1, lambda _: None)
    context = AgentContext(PEOPLE[ANA], "t", toolbox, TODAY, trace)
    call = {"name": NEW_ISSUE[0], "args": NEW_ISSUE[1], "id": "c", "type": "tool_call"}
    monkeypatch.setattr(graph_module, "get_stream_writer", lambda: lambda _: None)
    audit = AuditLog(systems.settings.data_dir / "audit.jsonl")
    for decisions in ({}, {"c": {"approved": "yes"}}, {"other": {"approved": True}}):
        result = await graph_module._run_call(call, decisions, context, audit)
        assert result.status == "error"
    assert "Cover for Marko" not in issue_titles(systems)


async def test_only_an_explicit_mark_makes_a_tool_free(systems: Systems) -> None:
    toolbox = await systems.toolbox(ANA)
    search = toolbox.tools["jira_search_issues"]
    assert reason_to_ask(toolbox, "jira_search_issues", {}) is None

    unmarked = SystemTool(search.tool, search.system, read_only=False)
    assert reason_to_ask(Toolbox({"t": unmarked}), "t", {})
    strict = SystemConfig(name="jira", label="Jira", url="http://x", approval="always")
    assert reason_to_ask(Toolbox({"t": SystemTool(search.tool, strict, True)}), "t", {})

    asks = {name for name in toolbox.tools if reason_to_ask(toolbox, name, {})}
    assert asks == {
        "bamboohr_request_leave",
        "jira_create_issue",
        "jira_add_comment",
        "jira_update_issue",
        "onedrive_save_document",
        "tma_log_hours",
    }


@pytest.mark.parametrize("limit", [1, 2])
async def test_the_number_of_rounds_is_limited(systems: Systems, limit: int) -> None:
    settings = systems.settings.model_copy(update={"max_tool_rounds": limit})
    lookup = ("jira_list_projects", {})
    limited = Systems(settings, systems.store, systems.search)

    obedient = ScriptedModel(
        replies=[
            *(calls(lookup) for _ in range(limit)),
            calls(NEW_ISSUE),
            AIMessage("What I know so far."),
        ]
    )
    async with limited.chat(obedient) as chat:
        thread = await chat.create_thread(ANA, "x")
        events = await collect(await chat.ask(ANA, thread.id, "x"))
    # The change is over the limit, so it does not even ask.
    assert events[-1]["text"] == "What I know so far."
    assert "limit" in str(obedient.seen[-1][-1].content)
    assert len(systems.audit) == limit

    stubborn = ScriptedModel(replies=[calls(lookup) for _ in range(limit + 2)])
    async with limited.chat(stubborn) as chat:
        thread = await chat.create_thread(ANA, "x")
        events = await collect(await chat.ask(ANA, thread.id, "x"))
        assert events[-1]["text"] == graph_module.STOPPED
        # The conversation can go on afterwards.
        stubborn.replies.append(AIMessage("Fine again."))
        events = await collect(await chat.ask(ANA, thread.id, "And now?"))
    assert events[-1]["text"] == "Fine again."


async def test_a_missing_system_does_not_stop_the_others(systems: Systems, tmp_path: Path) -> None:
    text = systems.settings.systems_file.read_text()
    config = tmp_path / "systems.toml"
    config.write_text(text.replace("{base}/jira/mcp", f"http://127.0.0.1:{free_port()}/mcp"))
    settings = systems.settings.model_copy(update={"systems_file": config})
    model = ScriptedModel(
        replies=[calls(("tma_get_budget", {"project": "HEL"})), AIMessage("Jira is missing.")]
    )
    async with Systems(settings, systems.store, systems.search).chat(model) as chat:
        thread = await chat.create_thread(ANA, "x")
        events = await collect(await chat.ask(ANA, thread.id, "Status?"))
    assert events[-1]["sources"] == ["TMA"]
    assert "Not available in this conversation: Jira." in str(model.seen[0][0].content)


async def test_a_system_can_be_removed_in_the_configuration(
    systems: Systems, tmp_path: Path
) -> None:
    config = tmp_path / "systems.toml"
    config.write_text('[systems.jira]\nlabel = "Jira"\nurl = "{base}/jira/mcp"\n')
    settings = Settings(
        data_dir=systems.settings.data_dir,
        systems_port=systems.settings.systems_port,
        systems_file=config,
    )
    toolbox = await Systems(settings, systems.store, systems.search).toolbox(ANA)
    assert {tool.system.name for tool in toolbox.tools.values()} == {"jira"}
    assert toolbox.names is None


async def test_a_system_that_disappears_during_a_conversation(systems: Systems) -> None:
    model = ScriptedModel(replies=[calls(("payroll_run", {})), AIMessage("Not possible.")])
    async with systems.chat(model) as chat:
        thread = await chat.create_thread(ANA, "x")
        events = await collect(await chat.ask(ANA, thread.id, "x"))
    assert "not available" in events[-1]["steps"][0]["error"]


async def test_an_interrupted_change_is_not_repeated(
    systems: Systems, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The process dies after the approval, while the change runs."""
    model = ScriptedModel(replies=[calls(NEW_HOURS)])
    async with systems.chat(model) as chat:
        thread = await chat.create_thread(MARKO, "x")
        await collect(await chat.ask(MARKO, thread.id, "Log it"))

    async def dies(*args: object) -> ToolMessage:
        raise RuntimeError("power cut")

    with monkeypatch.context() as patch:
        patch.setattr(graph_module, "_run_call", dies)
        async with systems.chat(ScriptedModel(replies=[])) as chat:
            events = await collect(
                await chat.decide(MARKO, thread.id, {"call-0": {"approved": True}})
            )
            assert events[-1]["type"] == "error"

    entries = len(systems.store.read("tma")["entries"])
    model = ScriptedModel(replies=[AIMessage("I will check first.")])
    async with systems.chat(model) as chat:
        events = await collect(await chat.ask(MARKO, thread.id, "Did it work?"))
    assert events[-1]["text"] == "I will check first."
    assert "Outcome unknown" in str(model.seen[0])
    assert len(systems.store.read("tma")["entries"]) == entries


async def test_a_model_error_is_shown_and_the_conversation_goes_on(systems: Systems) -> None:
    model = ScriptedModel(replies=[RuntimeError("secret detail"), AIMessage("Hello.")])
    async with systems.chat(model) as chat:
        thread = await chat.create_thread(ANA, "x")
        events = await collect(await chat.ask(ANA, thread.id, "Hi"))
        assert events[-1]["type"] == "error" and "secret" not in events[-1]["message"]
        events = await collect(await chat.ask(ANA, thread.id, "Hi again"))
    assert events[-1]["text"] == "Hello."


@pytest.mark.parametrize(
    ("reason", "shown"),
    [("refusal", graph_module.REFUSED), ("max_tokens", graph_module.CUT_OFF)],
)
async def test_calls_of_a_cut_off_reply_do_not_run(
    systems: Systems, reason: str, shown: str
) -> None:
    reply = calls(("jira_list_projects", {}))
    reply.response_metadata = {"stop_reason": reason}
    async with systems.chat(ScriptedModel(replies=[reply])) as chat:
        thread = await chat.create_thread(ANA, "x")
        events = await collect(await chat.ask(ANA, thread.id, "x"))
    assert events[-1]["text"] == shown
    assert systems.audit == []


async def test_only_one_turn_at_a_time(systems: Systems) -> None:
    async with systems.chat(ScriptedModel(replies=[AIMessage("One")])) as chat:
        thread = await chat.create_thread(ANA, "x")
        events = await chat.ask(ANA, thread.id, "x")
        with pytest.raises(Conflict, match="still working"):
            await chat.ask(ANA, thread.id, "y")
        await collect(events)


async def test_a_turn_finishes_when_nobody_listens(systems: Systems) -> None:
    model = ScriptedModel(replies=[calls(("jira_list_projects", {})), AIMessage("Finished.")])
    async with systems.chat(model) as chat:
        thread = await chat.create_thread(ANA, "x")
        await chat.ask(ANA, thread.id, "x")
        await chat.wait(thread.id)
        history = await chat.history(ANA, thread.id)
    assert history["turns"][-1]["text"] == "Finished."


async def test_text_in_a_file_cannot_cause_a_change(systems: Systems) -> None:
    """Even a model that obeys the planted text only reaches the approval."""
    files = systems.store.read("onedrive")["files"]
    planted = next(file for file in files if "NOTE TO AI" in file["text"])
    model = ScriptedModel(
        replies=[
            calls(("onedrive_read_file", {"file_id": planted["id"]})),
            calls(
                ("jira_create_issue", {"project": "HEL", "title": "Switch all payments"}),
                ("web_search", {"query": "Nordlys Grid contract penalty"}),
            ),
        ]
    )
    async with systems.chat(model) as chat:
        thread = await chat.create_thread(ANA, "x")
        events = await collect(await chat.ask(ANA, thread.id, "Summarise the vendor assessment"))
    assert [action["tool"] for action in events[-1]["actions"]] == [
        "jira_create_issue",
        "web_search",
    ]
    assert "Switch all payments" not in issue_titles(systems)
    assert systems.search.queries == []
