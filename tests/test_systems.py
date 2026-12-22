"""company-system-access: what the mock systems offer, called through MCP."""

from __future__ import annotations

from datetime import timedelta

import pytest

from conftest import ANA, MARKO, TODAY, VIKTOR, Refused, Systems


async def test_every_system_offers_tools(systems: Systems) -> None:
    toolbox = await systems.toolbox(ANA)
    assert toolbox.unavailable == []
    assert {tool.system.name for tool in toolbox.tools.values()} == {
        "bamboohr", "jira", "onedrive", "tma", "web", "documents",
    }  # fmt: skip


async def test_each_system_knows_a_part_of_the_helios_story(systems: Systems) -> None:
    progress = await systems.call(ANA, "jira_project_summary", project="Helios")
    budget = await systems.call(ANA, "tma_get_budget", project="HEL")
    away = await systems.call(
        ANA, "bamboohr_whos_out", start_date="2026-05-18", end_date="2026-05-22"
    )
    contract = await systems.call(ANA, "onedrive_search", query="penalty reduced percent delay")

    assert progress["percent_done"] == 55
    assert "HEL-8" in progress["blocked"] and "HEL-8" in progress["overdue"]
    assert budget["percent_used"] == 93
    assert MARKO in [absence["email"] for absence in away["absences"]]
    assert "Contract Helios" in contract["files"][0]["path"]


async def test_the_contract_and_tma_agree(systems: Systems) -> None:
    budget = await systems.call(ANA, "tma_get_budget", project="HEL")
    contract = await systems.call(ANA, "onedrive_read_file", file_id="F-1")
    assert f"{budget['budget_hours']:.0f} hours" in contract["text"]
    assert f"goes live on {budget['end']}" in contract["text"]


async def test_overdue_search_returns_only_open_issues_past_their_date(systems: Systems) -> None:
    found = await systems.call(ANA, "jira_search_issues", overdue_only=True)
    assert found["total"] == len(found["issues"]) > 0
    for issue in found["issues"]:
        assert issue["status"] != "Done"
        assert issue["due"] < TODAY.isoformat()


async def test_unknown_status_is_refused_with_the_allowed_values(systems: Systems) -> None:
    with pytest.raises(Refused, match="To Do, In Progress, Blocked, In Review, Done"):
        await systems.call(ANA, "jira_update_issue", key="HEL-9", status="Finished")


async def test_issue_life(systems: Systems) -> None:
    issue = await systems.call(ANA, "jira_create_issue", project="HEL", title="Cover for Marko")
    assert issue["key"] == "HEL-14" and issue["reporter"] == ANA
    # An issue without a due date is never overdue.
    overdue = await systems.call(ANA, "jira_search_issues", project="HEL", overdue_only=True)
    assert "HEL-14" not in [row["key"] for row in overdue["issues"]]
    await systems.call(ANA, "jira_update_issue", key="HEL-14", status="done")
    assert (await systems.call(ANA, "jira_get_issue", key="HEL-14"))["resolved"] == "2026-05-13"


async def test_file_search_shows_the_place_of_the_match(systems: Systems) -> None:
    found = await systems.call(MARKO, "onedrive_search", query="economy")
    assert [file["path"] for file in found["files"]] == ["/Company/Travel and expenses.md"]
    assert "economy flight" in found["files"][0]["excerpt"]


async def test_hours_report_adds_up(systems: Systems) -> None:
    period = {"start_date": "2026-04-01", "end_date": "2026-04-30"}
    by_project = await systems.call(VIKTOR, "tma_report_hours", group_by="project", **period)
    by_person = await systems.call(VIKTOR, "tma_report_hours", group_by="person", **period)
    by_week = await systems.call(VIKTOR, "tma_report_hours", group_by="week", **period)
    assert by_project["total"] == sum(by_project["hours"].values()) > 0
    assert by_project["total"] == by_person["total"] == by_week["total"]
    assert not by_person["limited"]


@pytest.mark.parametrize(
    ("entry", "problem"),
    [
        ({"project": "HEL", "date": "2026-05-14", "hours": 4}, "future"),
        ({"project": "XYZ", "date": "2026-05-12", "hours": 4}, "no project"),
        ({"project": "HEL", "date": "2026-05-12", "hours": 0}, "more than 0"),
        ({"project": "HEL", "date": "2026-05-12", "hours": 20}, "already logged"),
        ({"project": "HEL", "date": "12.05.2026", "hours": 4}, "must be a date"),
    ],
)
async def test_wrong_hours_are_refused(systems: Systems, entry: dict, problem: str) -> None:
    before = systems.store.read("tma")
    with pytest.raises(Refused, match=problem):
        await systems.call(MARKO, "tma_log_hours", **entry)
    assert systems.store.read("tma") == before


@pytest.mark.parametrize(
    ("start", "end", "problem"),
    [
        ("2026-05-20", "2026-05-21", "overlaps"),
        ("2026-06-01", "2026-06-30", "only 11 are left"),
        ("2026-05-16", "2026-05-17", "no working days"),
        ("2026-05-04", "2026-05-05", "in the past"),
        ("2026-06-05", "2026-06-01", "before start_date"),
    ],
)
async def test_wrong_leave_is_refused(systems: Systems, start: str, end: str, problem: str) -> None:
    with pytest.raises(Refused, match=problem):
        await systems.call(MARKO, "bamboohr_request_leave", start_date=start, end_date=end)


async def test_reset_brings_back_the_original_data(systems: Systems) -> None:
    original = systems.store.read("jira")
    await systems.call(ANA, "jira_create_issue", project="HEL", title="Temporary")
    assert systems.store.read("jira") != original
    systems.store.reset()
    assert systems.store.read("jira") == original


def test_data_age(systems: Systems) -> None:
    assert systems.store.age_in_days() == 0
    today = systems.store.today
    systems.store.today = lambda: TODAY + timedelta(days=4)
    try:
        assert systems.store.age_in_days() == 4
    finally:
        systems.store.today = today
