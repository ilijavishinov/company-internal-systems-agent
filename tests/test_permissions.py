"""identity-and-permissions: the systems refuse, whatever the model asks for."""

from __future__ import annotations

import time

import httpx2
import jwt
import pytest

from company_agent.identity import TokenIssuer
from conftest import ANA, ELENA, MARKO, VIKTOR, Refused, Systems

INITIALIZE = {
    "jsonrpc": "2.0",
    "id": 1,
    "method": "initialize",
    "params": {
        "protocolVersion": "2025-06-18",
        "capabilities": {},
        "clientInfo": {"name": "test", "version": "1"},
    },
}


def connect(systems: Systems, system: str, token: str | None) -> int:
    base = f"http://127.0.0.1:{systems.settings.systems_port}"
    headers = {"Accept": "application/json, text/event-stream"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    return httpx2.post(f"{base}/{system}/mcp", json=INITIALIZE, headers=headers).status_code


def test_only_a_valid_token_for_this_system_is_accepted(systems: Systems) -> None:
    secret = systems.settings.signing_secret()
    good = TokenIssuer(secret).for_system(ANA, "jira")
    claims = jwt.decode(good, options={"verify_signature": False})
    expired = jwt.encode({**claims, "exp": int(time.time()) - 60}, secret, algorithm="HS256")

    assert connect(systems, "jira", good) == 200
    assert connect(systems, "jira", None) == 401
    assert connect(systems, "jira", expired) == 401
    assert connect(systems, "jira", TokenIssuer("x" * 64).for_system(ANA, "jira")) == 401
    assert connect(systems, "jira", TokenIssuer(secret).for_system(ANA, "tma")) == 401
    assert connect(systems, "jira", TokenIssuer(secret).for_session(ANA)) == 401


async def test_no_tool_lets_the_model_choose_who_acts(systems: Systems) -> None:
    logged = await systems.call(MARKO, "tma_log_hours", project="HEL", date="2026-05-13", hours=2)
    assert logged["email"] == MARKO
    toolbox = await systems.toolbox(MARKO)
    for name in ("tma_log_hours", "bamboohr_request_leave", "jira_add_comment"):
        parameters = toolbox.tools[name].definition()["input_schema"]["properties"]
        assert not {"employee", "email", "user", "person", "author"} & set(parameters)


async def test_compensation(systems: Systems) -> None:
    question = {"employee": "Stefan Mitrev"}
    for viewer in (ELENA, VIKTOR):
        seen = await systems.call(viewer, "bamboohr_get_compensation", **question)
        assert seen["salary_eur_per_year"] == 46000
    for viewer in (MARKO, ANA):
        with pytest.raises(Refused, match="permission") as refusal:
            await systems.call(viewer, "bamboohr_get_compensation", **question)
        assert "46" not in str(refusal.value)
    own = await systems.call(MARKO, "bamboohr_get_compensation")
    assert own["name"] == "Marko Nikolov"


async def test_a_profile_never_contains_private_fields(systems: Systems) -> None:
    profile = await systems.call(ELENA, "bamboohr_get_employee", employee="Stefan Mitrev")
    assert "salary_eur_per_year" not in profile and "vacation_days_left" not in profile


async def test_reason_for_absence(systems: Systems) -> None:
    period = {"start_date": "2026-05-13", "end_date": "2026-05-13"}
    colleague = await systems.call(MARKO, "bamboohr_whos_out", **period)
    hr = await systems.call(ELENA, "bamboohr_whos_out", **period)
    assert [row["name"] for row in colleague["absences"]] == ["Petar Angelov"]
    assert "type" not in colleague["absences"][0]
    assert hr["absences"][0]["type"] == "sick leave"


async def test_leave_balance_of_others(systems: Systems) -> None:
    with pytest.raises(Refused):
        await systems.call(MARKO, "bamboohr_get_leave_balance", employee="Petar Angelov")
    # Teodora reports to Ana.
    seen = await systems.call(ANA, "bamboohr_get_leave_balance", employee="Teodora Pavlova")
    assert seen["name"] == "Teodora Pavlova"


async def test_a_restricted_file_looks_like_a_missing_one(systems: Systems) -> None:
    assert (await systems.call(ANA, "onedrive_read_file", file_id="F-1"))["text"]
    with pytest.raises(Refused) as restricted:
        await systems.call(MARKO, "onedrive_read_file", file_id="F-1")
    with pytest.raises(Refused) as missing:
        await systems.call(MARKO, "onedrive_read_file", file_id="F-999")
    assert str(restricted.value).replace("F-1", "") == str(missing.value).replace("F-999", "")

    found = await systems.call(MARKO, "onedrive_search", query="10 percent")
    assert "Contract" not in str(found)
    listing = await systems.call(MARKO, "onedrive_list_folder")
    assert "HR" not in listing["folders"]
    with pytest.raises(Refused):
        await systems.call(MARKO, "onedrive_list_folder", path="/HR")


async def test_money_is_only_for_the_project_manager_and_the_ceo(systems: Systems) -> None:
    for viewer in (ANA, VIKTOR):
        assert "budget_eur" in await systems.call(viewer, "tma_get_budget", project="HEL")
    for viewer, project in ((MARKO, "HEL"), (ELENA, "HEL"), (ANA, "ATL")):
        seen = await systems.call(viewer, "tma_get_budget", project=project)
        assert seen["used_hours"] > 0
        assert not [key for key in seen if "eur" in key]


async def test_hours_of_single_people(systems: Systems) -> None:
    period = {"start_date": "2026-04-01", "end_date": "2026-04-30", "group_by": "person"}
    own = await systems.call(MARKO, "tma_report_hours", **period)
    assert list(own["hours"]) == ["Marko Nikolov"] and own["limited"]
    # The same through a filter instead of a grouping.
    other = await systems.call(
        MARKO, "tma_report_hours", **{**period, "group_by": "week", "employee": "Sara Kostova"}
    )
    assert other["hours"] == {} and other["limited"]
    managed = await systems.call(ANA, "tma_report_hours", project="HEL", **period)
    assert "Sara Kostova" in managed["hours"] and not managed["limited"]


async def test_restricted_jira_project(systems: Systems) -> None:
    assert await systems.call(ELENA, "jira_get_issue", key="PPL-2")
    with pytest.raises(Refused):
        await systems.call(MARKO, "jira_get_issue", key="PPL-2")
    found = await systems.call(MARKO, "jira_search_issues", text="counter-offer")
    assert found["total"] == 0


async def test_a_document_can_only_be_shared_by_its_owner(systems: Systems) -> None:
    made = await systems.call(ANA, "documents_create_word", title="Report", body="Text", sources=[])
    with pytest.raises(Refused, match="no document"):
        await systems.call(
            MARKO, "onedrive_save_document", document_id=made["document_id"], folder="/Projects"
        )
