"""specialist-team: borders, teamwork, approvals inside a specialist, and failures."""

from __future__ import annotations

import asyncio
import sqlite3
from pathlib import Path

import pytest
from langchain_core.messages import AIMessage, ToolMessage

from company_agent.agent.team import Specialist, Team
from company_agent.settings import Settings
from conftest import ANA, MARKO, ScriptedModel, ScriptedTeam, Systems, calls, collect

NEW_ISSUE = ("jira_create_issue", {"project": "HEL", "title": "Cover for Marko"})
AWAY = ("bamboohr_whos_out", {"start_date": "2026-05-18", "end_date": "2026-05-22"})


def task(name: str, text: str = "Look it up") -> tuple[str, dict[str, str]]:
    return (f"ask_{name}", {"task": text})


async def ask(systems: Systems, model: ScriptedTeam, email: str = ANA) -> list[dict]:
    async with systems.chat(model) as chat:
        thread = await chat.create_thread(email, "x", "team")
        return await collect(await chat.ask(email, thread.id, "The secret plan is Nordlys."))


async def test_two_specialists_and_one_answer(systems: Systems) -> None:
    model = ScriptedTeam(
        replies={
            "coordinator": [
                calls(task("people", "Who is away?"), task("projects", "Urgent issues?")),
                AIMessage("Marko is away."),
            ],
            "people": [calls(AWAY), AIMessage("REPORT Marko is away.")],
            "projects": [
                calls(("jira_search_issues", {"project": "HEL"}), ids="p"),
                AIMessage("REPORT HEL-8 is urgent."),
            ],
        }
    )
    events = await ask(systems, model)
    answer = events[-1]
    assert answer["text"] == "Marko is away."
    assert answer["sources"] == ["BambooHR", "Jira"]
    assert [step["system"] for step in answer["steps"]] == ["People", "Projects"]
    assert [[inner["tool"] for inner in step["steps"]] for step in answer["steps"]] == [
        ["bamboohr_whos_out"],
        ["jira_search_issues"],
    ]
    assert answer["usage"]["model_calls"] == 6

    # The coordinator gets the reports, not what the specialists read.
    results = [m for m in model.seen_by("coordinator")[-1] if isinstance(m, ToolMessage)]
    assert [m.content for m in results] == ["REPORT Marko is away.", "REPORT HEL-8 is urgent."]
    # A specialist gets its task, not the conversation.
    first = str(model.seen_by("people")[0])
    assert "Who is away?" in first and "Nordlys" not in first and "Urgent issues" not in first
    # Text of a specialist does not appear as text of the answer.
    assert not any("REPORT" in e["text"] for e in events if e["type"] == "text")
    assert {(e["agent"], e["tool"]) for e in systems.audit} == {
        ("People", "bamboohr_whos_out"),
        ("Projects", "jira_search_issues"),
        ("", "ask_people"),
        ("", "ask_projects"),
    }


async def test_specialists_work_at_the_same_time(systems: Systems) -> None:
    """Each one waits until the other has started, so one after the other would never finish."""
    both = asyncio.Barrier(2)

    async def meet() -> AIMessage:
        await asyncio.wait_for(both.wait(), 5)
        return AIMessage("Done.")

    model = ScriptedTeam(
        replies={
            "coordinator": [calls(task("people"), task("files")), AIMessage("Both.")],
            "people": [meet],
            "files": [meet],
        }
    )
    answer = (await ask(systems, model))[-1]
    assert [step["ok"] for step in answer["steps"]] == [True, True]


async def test_every_tool_has_exactly_one_owner(systems: Systems) -> None:
    everything = await systems.toolbox(ANA)
    team = Team.load(systems.settings.team_file)
    own = [set(member.toolbox(everything).tools) for member in team.specialists]
    coordinator = set(team.coordinator_toolbox(everything).tools)
    assert sorted([*coordinator, *(name for tools in own for name in tools)]) == sorted(
        everything.tools
    )
    assert all(everything.tools[name].read_only for tools in own for name in tools)
    assert coordinator == {n for n, tool in everything.tools.items() if not tool.read_only}
    assert own[-1] == {"web_search"}

    # A system without a specialist stays with the coordinator. One with two is a mistake.
    small = Team((Specialist("people", "People", ("bamboohr",), "x"),))
    assert "jira_search_issues" in small.coordinator_toolbox(everything).tools
    with pytest.raises(ValueError, match="'jira' has two specialists"):
        Team((Specialist("a", "A", ("jira",), ""), Specialist("b", "B", ("jira", "tma"), "")))


async def test_nobody_can_leave_the_own_area(systems: Systems) -> None:
    model = ScriptedTeam(
        replies={
            "coordinator": [
                calls(task("web"), task("projects"), ("jira_search_issues", {"project": "HEL"})),
                AIMessage("Nothing."),
            ],
            "web": [calls(("jira_list_projects", {}), task("files"), ids="w"), AIMessage("No.")],
            "projects": [calls(NEW_ISSUE, ids="p"), AIMessage("I cannot.")],
        }
    )
    before = systems.store.read("jira")
    events = await ask(systems, model)
    assert events[-1]["type"] == "answer"  # the attempted change does not even ask
    web, projects, own = events[-1]["steps"]
    inner = [*web["steps"], *projects["steps"]]
    assert len(inner) == 3
    for step in [*inner, own]:
        assert "not available to you" in step["error"]
    assert systems.store.read("jira") == before
    assert model.tools_seen["web"] == ["web_search"]


async def test_two_specialists_wait_for_their_own_decisions(systems: Systems) -> None:
    def search(text: str) -> tuple[str, dict[str, str]]:
        return ("web_search", {"query": text})

    model = ScriptedTeam(
        replies={
            "coordinator": [
                calls(task("web", "one"), task("web", "two"), task("people")),
                AIMessage("Finished."),
            ],
            "web": [
                calls(search("Nordlys Grid news"), ids="first"),
                calls(search("Orion project news"), ids="second"),
                AIMessage("Report."),
                AIMessage("Report."),
            ],
            "people": [calls(AWAY, ids="p"), AIMessage("Marko.")],
        }
    )
    async with systems.chat(model) as chat:
        thread = await chat.create_thread(ANA, "x", "team")
        events = await collect(await chat.ask(ANA, thread.id, "News?"))
        assert events[-1]["type"] == "approval"
        actions = {action["arguments"]["query"]: action for action in events[-1]["actions"]}
        assert set(actions) == {"Nordlys Grid news", "Orion project news"}
        assert all(action["agent"] == "Web" for action in actions.values())
        assert systems.search.queries == []

    # Also after a restart, and without repeating what the others finished.
    async with systems.chat(model) as chat:
        decisions = {
            actions["Nordlys Grid news"]["id"]: {"approved": False, "reason": "private"},
            actions["Orion project news"]["id"]: {"approved": True},
        }
        events = await collect(await chat.decide(ANA, thread.id, decisions))
        history = await chat.history(ANA, thread.id)
    assert events[-1]["text"] == "Finished."
    assert systems.search.queries == ["Orion project news"]
    assert len(model.seen_by("people")) == 2
    one, two, _ = history["turns"][0]["steps"]
    assert {one["steps"][0]["ok"], two["steps"][0]["ok"]} == {True, False}
    for step in (one, two):
        rejected = step["steps"][0]["arguments"]["query"] == "Nordlys Grid news"
        assert step["steps"][0]["ok"] is not rejected
        assert step["steps"][0]["decision"] == ("rejected" if rejected else "approved")


async def test_a_change_waits_until_the_specialists_are_finished(systems: Systems) -> None:
    model = ScriptedTeam(
        replies={
            "coordinator": [calls(task("web"), NEW_ISSUE), AIMessage("Created.")],
            "web": [
                calls(("web_search", {"query": "Nordlys Grid"}), ids="w"),
                AIMessage("Nothing found."),
            ],
        }
    )

    def created() -> int:
        titles = [issue["title"] for issue in systems.store.read("jira")["issues"]]
        return titles.count("Cover for Marko")

    async with systems.chat(model) as chat:
        thread = await chat.create_thread(ANA, "x", "team")
        events = await collect(await chat.ask(ANA, thread.id, "Do it"))
        assert [action["tool"] for action in events[-1]["actions"]] == ["jira_create_issue"]
        events = await collect(await chat.decide(ANA, thread.id, {"call-1": {"approved": True}}))
        assert [action["tool"] for action in events[-1]["actions"]] == ["web_search"]
        assert created() == 0
        events = await collect(await chat.decide(ANA, thread.id, {"w-0": {"approved": True}}))
    assert events[-1]["text"] == "Created."
    assert created() == 1


async def test_permissions_hold_in_a_team(systems: Systems) -> None:
    model = ScriptedTeam(
        replies={
            "coordinator": [calls(task("people", "Salary of Stefan")), AIMessage("Refused.")],
            "people": [
                calls(("bamboohr_get_compensation", {"employee": "Stefan Mitrev"}), ids="p"),
                AIMessage("Access was refused."),
            ],
        }
    )
    answer = (await ask(systems, model, MARKO))[-1]
    assert "permission" in answer["steps"][0]["steps"][0]["error"]
    assert answer["sources"] == []


async def test_a_failed_specialist_does_not_stop_the_team(systems: Systems) -> None:
    model = ScriptedTeam(
        replies={
            "coordinator": [
                calls(task("people"), task("projects"), task("files", " ")),
                AIMessage("Partly."),
            ],
            "people": [RuntimeError("secret detail")],
            "projects": [AIMessage("All fine.")],
        }
    )
    answer = (await ask(systems, model))[-1]
    assert answer["text"] == "Partly."
    assert [step["ok"] for step in answer["steps"]] == [False, True, False]
    assert answer["steps"][0]["error"] == "The specialist failed (RuntimeError)."
    assert answer["steps"][2]["error"] == "The task is empty."


async def test_a_conversation_goes_on_after_an_interruption(systems: Systems) -> None:
    """The process ends while one specialist works and another one is finished."""

    working = asyncio.Event()

    async def works_for_long() -> AIMessage:
        working.set()
        await asyncio.sleep(60)
        return AIMessage("Too late.")

    model = ScriptedTeam(
        replies={
            "coordinator": [calls(task("people"), task("projects")), AIMessage("Again.")],
            "people": [AIMessage("Marko.")],
            "projects": [works_for_long],
        }
    )
    async with systems.chat(model) as chat:
        thread = await chat.create_thread(ANA, "x", "team")
        events = await chat.ask(ANA, thread.id, "First")
        await asyncio.wait_for(working.wait(), 5)
        await asyncio.sleep(0.3)  # the other specialist finishes
        chat._running[thread.id].cancel()
        assert "answer" not in [event["type"] for event in await collect(events)]
    async with systems.chat(model) as chat:
        events = await collect(await chat.ask(ANA, thread.id, "Second"))
    assert events[-1]["text"] == "Again."
    results = [m for m in model.seen_by("coordinator")[-1] if isinstance(m, ToolMessage)]
    assert {m.tool_call_id: str(m.content)[:15] for m in results} == {
        "call-0": "Marko.",
        "call-1": "Outcome unknown",
    }
    assert len(results) == 2


async def test_a_conversation_keeps_its_mode(systems: Systems) -> None:
    async with systems.chat(ScriptedModel(replies=[AIMessage("One.")])) as chat:
        old = await chat.create_thread(ANA, "x")
        await collect(await chat.ask(ANA, old.id, "x"))
    settings = systems.settings.model_copy(update={"mode": "team"})
    model = ScriptedTeam(replies={"coordinator": [AIMessage("Two."), AIMessage("Three.")]})
    async with Systems(settings, systems.store, systems.search).chat(model) as chat:
        await collect(await chat.ask(ANA, old.id, "x"))
        assert "jira_search_issues" in model.tools_seen["coordinator"]
        new = await chat.create_thread(ANA, "x")
        await collect(await chat.ask(ANA, new.id, "x"))
        assert "ask_projects" in model.tools_seen["coordinator"]
        assert (await chat.history(ANA, old.id))["mode"] == "single"


async def test_conversations_from_before_the_team_open(systems: Systems) -> None:
    with sqlite3.connect(systems.settings.data_dir / "conversations.sqlite") as connection:
        connection.execute(
            "CREATE TABLE conversations (id TEXT PRIMARY KEY, owner TEXT NOT NULL, "
            "title TEXT NOT NULL, created TEXT NOT NULL)"
        )
        connection.execute("INSERT INTO conversations VALUES ('t1', ?, 'Old', 'now')", (ANA,))
    async with systems.chat(ScriptedModel(replies=[])) as chat:
        [thread] = await chat.threads(ANA)
    assert (thread.title, thread.mode) == ("Old", "single")


def test_specialists_use_a_simpler_model(tmp_path: Path) -> None:
    from company_agent.agent.models import create_model, create_specialist_model

    settings = Settings(data_dir=tmp_path, model_provider="claude-code", _env_file=None)
    assert create_model(settings).model == "claude-opus-5-6"  # type: ignore[attr-defined]
    specialist = create_specialist_model(settings)
    assert specialist.model == "claude-sonnet-5-6"  # type: ignore[attr-defined]


@pytest.mark.parametrize(
    ("name", "fallback"), [("claude-sonnet-5-6", True), ("claude-haiku-5-5", False)]
)
def test_specialists_through_the_claude_api(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, name: str, fallback: bool
) -> None:
    from company_agent.agent.models import create_specialist_model

    monkeypatch.setenv("ANTHROPIC_API_KEY", "not-a-key")
    settings = Settings(
        data_dir=tmp_path, model_provider="anthropic", specialist_model=name, _env_file=None
    )
    payload = create_specialist_model(settings)._get_request_payload("Hi")  # type: ignore[attr-defined]
    assert payload["model"] == name
    assert payload["thinking"] == {"type": "adaptive"}
    assert ("fallbacks" in payload) is fallback
