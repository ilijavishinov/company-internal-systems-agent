"""specialist-team: the comparison itself, without a real model."""

from __future__ import annotations

from langchain_core.messages import AIMessage

from company_agent.compare import QUESTIONS, compare, separate_systems
from conftest import ScriptedModel, Systems, calls

ISSUE = ("jira_create_issue", {"project": "HEL", "title": "x"})


async def test_both_modes_get_every_question(systems: Systems) -> None:
    """A change that a model tries is declined, and the demo's own data stays as it is."""
    replies = [calls(ISSUE), calls(ISSUE), *(AIMessage("Helios, HEL-8") for _ in range(6))]
    before = systems.store.read("jira")
    with separate_systems(systems.settings) as (settings, store):
        assert settings.data_dir != systems.settings.data_dir
        issues = len(store.read("jira")["issues"])
        model = ScriptedModel(replies=replies)
        results = [r async for r in compare(settings, model, model, store, runs=1)]
        assert len(store.read("jira")["issues"]) == issues
    assert [(r.question, r.mode) for r in results] == [
        (question, mode) for question in QUESTIONS for mode in ("single", "team")
    ]
    assert results[0].usage["model_calls"] == 2
    assert results[0].failed_calls == 1
    assert "missing production keys" not in results[0].missing
    assert "blocked load test" in results[0].missing
    assert systems.store.read("jira") == before
