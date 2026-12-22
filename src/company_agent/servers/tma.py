"""Mock TMA, the time management system: clients, projects, hours and budgets."""

from __future__ import annotations

from collections import defaultdict
from typing import Any

from fastmcp import FastMCP

from company_agent.mock.people import PEOPLE
from company_agent.mock.store import SystemState
from company_agent.servers.common import (
    READ,
    WRITE,
    Refusal,
    ServerContext,
    current_person,
    find_person,
    new_server,
    one_of,
    parse_day,
    parse_period,
)

GROUPINGS = ["project", "person", "week"]


def create(context: ServerContext) -> FastMCP:
    server = new_server("tma", "TMA", context)
    store = context.store

    def project_row(state: SystemState, project: str) -> dict[str, Any]:
        for row in state["projects"]:
            if project.strip().casefold() in (row["code"].casefold(), row["name"].casefold()):
                found: dict[str, Any] = row
                return found
        names = ", ".join(row["code"] for row in state["projects"])
        raise Refusal(f"There is no project '{project}'. Projects: {names}.")

    @server.tool(annotations=READ)
    def tma_list_projects() -> dict[str, Any]:
        """All projects with client, manager, contract type, end date, team, and the Jira key."""
        current_person()
        state = store.read("tma")
        fields = ("code", "name", "client", "jira_key", "manager", "contract", "end", "team")
        return {
            "projects": [{key: row[key] for key in fields} for row in state["projects"]],
            "clients": [
                {key: row[key] for key in ("name", "industry", "contact")}
                for row in state["clients"]
            ],
        }

    @server.tool(annotations=READ)
    def tma_get_budget(project: str) -> dict[str, Any]:
        """Budget of a project (code or name): planned, used and remaining hours.

        Amounts in EUR are included only for the manager of the project and the CEO.
        """
        person = current_person()
        state = store.read("tma")
        row = project_row(state, project)
        used = sum(e["hours"] for e in state["entries"] if e["project"] == row["code"])
        budget = row["budget_hours"]
        result = {
            "project": row["code"],
            "name": row["name"],
            "contract": row["contract"],
            "end": row["end"],
            "budget_hours": budget,
            "used_hours": used,
            "remaining_hours": budget - used,
            "percent_used": round(100 * used / budget),
        }
        if person.role == "ceo" or person.email == row["manager"]:
            rate = row["rate_eur_per_hour"]
            result |= {
                "rate_eur_per_hour": rate,
                "budget_eur": budget * rate,
                "used_eur": used * rate,
            }
        return result

    @server.tool(annotations=READ)
    def tma_report_hours(
        start_date: str,
        end_date: str,
        group_by: str = "project",
        project: str = "",
        employee: str = "",
    ) -> dict[str, Any]:
        """Hours worked in a period, added up. The period includes both dates.

        group_by: project, person or week. Optional filters: project, employee. Hours of individual
        people are limited to what the person who asks may see; `limited` tells when that happened.
        """
        viewer = current_person()
        first, last = parse_period(start_date, end_date)
        grouping = one_of(group_by, GROUPINGS, "group_by")
        state = store.read("tma")
        code = project_row(state, project)["code"] if project else ""
        email = find_person(employee).email if employee else ""
        manages = {row["code"] for row in state["projects"] if row["manager"] == viewer.email}

        def may_see_person(entry: dict[str, Any]) -> bool:
            return (
                viewer.role in ("ceo", "hr")
                or entry["email"] == viewer.email
                or entry["project"] in manages
            )

        personal = grouping == "person" or bool(email)
        limited = False
        totals: dict[str, float] = defaultdict(float)
        for entry in state["entries"]:
            if not first.isoformat() <= entry["date"] <= last.isoformat():
                continue
            if code not in ("", entry["project"]) or email not in ("", entry["email"]):
                continue
            if personal and not may_see_person(entry):
                limited = True
                continue
            if grouping == "project":
                group = entry["project"]
            elif grouping == "person":
                group = PEOPLE[entry["email"]].name
            else:
                year, week, _ = parse_day(entry["date"], "date").isocalendar()
                group = f"{year}-W{week:02d}"
            totals[group] += entry["hours"]
        return {
            "start": start_date,
            "end": end_date,
            "group_by": grouping,
            "hours": dict(sorted(totals.items())),
            "total": sum(totals.values()),
            "limited": limited,
        }

    @server.tool(annotations=WRITE)
    def tma_log_hours(project: str, date: str, hours: float, note: str = "") -> dict[str, Any]:
        """Log hours of the person who asks on a project (code or name)."""
        viewer = current_person()
        day = parse_day(date, "date")
        if day > context.today():
            raise Refusal("Hours cannot be logged for a future date.")
        if not 0 < hours <= 24:
            raise Refusal("hours must be more than 0 and at most 24.")
        with store.change("tma") as state:
            row = project_row(state, project)
            same_day = sum(
                entry["hours"]
                for entry in state["entries"]
                if entry["email"] == viewer.email and entry["date"] == day.isoformat()
            )
            if same_day + hours > 24:
                raise Refusal(f"{same_day} hours are already logged on this day.")
            entry = {
                "id": f"T-{len(state['entries']) + 1}",
                "email": viewer.email,
                "project": row["code"],
                "date": day.isoformat(),
                "hours": hours,
                "note": note,
            }
            state["entries"].append(entry)
        return {**entry, "hours_on_this_day": same_day + hours}

    return server
