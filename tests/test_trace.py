"""observability: what is recorded, who may read it, and that it never disturbs an answer."""

from __future__ import annotations

import asyncio
from typing import Any

import pytest
from langchain_core.messages import AIMessage

from company_agent.service import NotFound
from company_agent.trace import ROOT, TraceStore
from conftest import ANA, MARKO, ScriptedModel, ScriptedTeam, Systems, calls, collect

SEARCH = ("web_search", {"query": "Nordlys Grid news"})
AWAY = ("bamboohr_whos_out", {"start_date": "2026-05-18", "end_date": "2026-05-22"})
SALARY = ("bamboohr_get_compensation", {"employee": "Stefan Mitrev"})


def team_model() -> ScriptedTeam:
    async def slowly() -> AIMessage:
        await asyncio.sleep(0.2)
        return calls(AWAY, SALARY, ids="p")

    return ScriptedTeam(
        replies={
            "coordinator": [
                calls(("ask_people", {"task": "Who is away?"}), ("ask_web", {"task": "News?"})),
                AIMessage("Finished."),
            ],
            "people": [slowly, AIMessage("Marko is away.")],
            "web": [calls(SEARCH, ids="w"), AIMessage("Nothing.")],
        }
    )


def by_name(steps: list[dict[str, Any]], name: str) -> list[dict[str, Any]]:
    return [step for step in steps if step["name"] == name]


async def test_the_trace_of_a_team_with_an_approval(systems: Systems) -> None:
    model = team_model()
    async with systems.chat(model) as chat:
        thread = await chat.create_thread(MARKO, "x", "team")
        events = await collect(await chat.ask(MARKO, thread.id, "Who is away, any news?"))
        waiting = await chat.trace(MARKO, thread.id)
        await asyncio.sleep(0.3)
    [root] = by_name(waiting, "Coordinator")
    [web] = by_name(waiting, "Web")
    assert (root["status"], root["end"]) == ("waiting", None)
    assert [s["status"] for s in waiting if s["kind"] == "approval"] == ["running"]

    # The application was started again in between.
    async with systems.chat(model) as chat:
        events += await collect(await chat.decide(MARKO, thread.id, {"w-0": {"approved": True}}))
        steps = await chat.trace(MARKO, thread.id)
        first = next(s for s in steps if s["parent"] == web["id"] and s["kind"] == "model")
        sent = (await chat.step(MARKO, thread.id, 1, first["id"]))["sent"]
        refused = await chat.step(MARKO, thread.id, 1, by_name(steps, SALARY[0])[0]["id"])
        with pytest.raises(NotFound):
            await chat.trace(ANA, thread.id)
        with pytest.raises(NotFound):
            await chat.step(ANA, thread.id, 1, first["id"])
        with pytest.raises(NotFound):
            await chat.step(MARKO, thread.id, 1, "unknown")

    assert len({step["id"] for step in steps}) == len(steps)
    assert [s["name"] for s in steps if s["kind"] == "agent"] == ["Coordinator", "People", "Web"]
    assert len([s for s in steps if s["kind"] == "model"]) == 6
    assert all(step["end"] >= step["start"] for step in steps)
    [people], [web_after] = by_name(steps, "People"), by_name(steps, "Web")
    assert web_after["start"] == web["start"]  # continued, not started again
    assert people["parent"] == web["parent"] == ROOT
    assert people["start"] < web_after["end"] and web["start"] < people["end"]
    assert by_name(steps, AWAY[0])[0]["parent"] == people["id"]

    [approval] = [s for s in steps if s["kind"] == "approval"]
    assert approval["end"] - approval["start"] >= 0.3
    assert approval["attributes"]["decision"] == "approved"
    [salary] = by_name(steps, SALARY[0])
    assert salary["status"] == "failed" and "permission" in refused["received"]["result"]

    # Exactly what the specialist was sent: its instructions and its task, not the question.
    assert [message["role"] for message in sent["messages"]] == ["instructions", "request"]
    assert "News?" in sent["messages"][1]["text"] and "Who is away" not in str(sent)
    assert sent["tools"] == ["web_search"]

    # The page got every step while it happened, and the summaries have no content.
    live = {e["step"]["id"]: e["step"] for e in events if e["type"] == "step"}
    assert live == {step["id"]: step for step in steps}
    assert "Nordlys" not in str([e for e in events if e["type"] == "step"])
    assert events[-1]["type"] == "answer"


async def test_every_question_has_its_own_trace(systems: Systems) -> None:
    model = ScriptedModel(replies=[AIMessage("One."), RuntimeError("secret"), AIMessage("Three.")])
    async with systems.chat(model) as chat:
        thread = await chat.create_thread(ANA, "x")
        for text in ("1", "2", "3"):
            await collect(await chat.ask(ANA, thread.id, text))
        steps = await chat.trace(ANA, thread.id)
        content = await chat.step(ANA, thread.id, 2, ROOT)
    assert [(s["turn"], s["kind"], s["status"]) for s in steps] == [
        (1, "agent", "ok"),
        (1, "model", "ok"),
        (2, "agent", "failed"),
        (2, "model", "failed"),
        (3, "agent", "ok"),
        (3, "model", "ok"),
    ]
    assert "secret" not in str(content)


async def test_an_interrupted_question_does_not_look_running(systems: Systems) -> None:
    async def long() -> AIMessage:
        await asyncio.sleep(60)
        return AIMessage("")

    async with systems.chat(ScriptedTeam(replies={"coordinator": [long]})) as chat:
        thread = await chat.create_thread(ANA, "x")
        await chat.ask(ANA, thread.id, "x")
        await asyncio.sleep(0.2)
        assert (await chat.trace(ANA, thread.id))[0]["status"] == "running"
        chat._running[thread.id].cancel()
        await asyncio.sleep(0.2)
        steps = await chat.trace(ANA, thread.id)
    assert steps[0]["status"] == "interrupted"
    assert all(step["end"] is not None for step in steps)


async def test_contents_can_be_left_out(systems: Systems) -> None:
    settings = systems.settings.model_copy(update={"trace_content": False})
    model = ScriptedModel(replies=[calls(SEARCH), AIMessage("Secret answer.")])
    async with Systems(settings, systems.store, systems.search).chat(model) as chat:
        thread = await chat.create_thread(ANA, "x")
        await collect(await chat.ask(ANA, thread.id, "Secret question"))
        await collect(await chat.decide(ANA, thread.id, {"call-0": {"approved": True}}))
        step = (await chat.trace(ANA, thread.id))[1]
        content = await chat.step(ANA, thread.id, 1, step["id"])
    assert content == {"sent": None, "received": None, "kept": False}
    stored = b"".join(p.read_bytes() for p in settings.data_dir.glob("traces.sqlite*"))
    assert b"web_search" in stored
    assert b"Secret" not in stored and b"Nordlys" not in stored


async def test_a_broken_recorder_does_not_stop_the_answer(
    systems: Systems, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    def broken(*args: object) -> None:
        raise OSError("disk full")

    for name in ("start", "finish", "close_interrupted"):
        monkeypatch.setattr(TraceStore, name, broken)
    model = ScriptedModel(replies=[calls(AWAY), AIMessage("Still fine.")])
    async with systems.chat(model) as chat:
        thread = await chat.create_thread(ANA, "x")
        events = await collect(await chat.ask(ANA, thread.id, "x"))
    assert events[-1]["text"] == "Still fine."
    assert "could not be recorded" in caplog.text
