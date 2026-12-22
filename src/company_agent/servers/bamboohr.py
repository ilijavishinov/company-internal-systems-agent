"""Mock BambooHR: people, absences, leave and compensation."""

from __future__ import annotations

from datetime import timedelta
from typing import Any

from fastmcp import FastMCP

from company_agent.mock.people import PEOPLE, Person, is_manager_of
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

LEAVE_TYPES = ["vacation", "sick leave", "parental leave", "unpaid leave"]


def create(context: ServerContext) -> FastMCP:
    server = new_server("bamboohr", "BambooHR", context)
    store = context.store

    def employee_row(email: str) -> dict[str, Any]:
        rows = store.read("bamboohr")["employees"]
        return next(row for row in rows if row["email"] == email)

    def sees_private_absence(viewer: Person, email: str) -> bool:
        return (
            viewer.email == email
            or viewer.role in ("hr", "ceo")
            or is_manager_of(viewer, PEOPLE[email])
        )

    @server.tool(annotations=READ)
    def bamboohr_search_employees(
        query: str = "", department: str = "", skill: str = ""
    ) -> dict[str, Any]:
        """Find employees by name or job title, department, or skill. Without filters: everyone."""
        current_person()
        found = [
            {k: row[k] for k in ("name", "email", "title", "department", "location", "skills")}
            for row in store.read("bamboohr")["employees"]
            if query.casefold() in f"{row['name']} {row['title']} {row['email']}".casefold()
            and department.casefold() in row["department"].casefold()
            and (not skill or any(skill.casefold() in s for s in row["skills"]))
        ]
        return {"total": len(found), "employees": found}

    @server.tool(annotations=READ)
    def bamboohr_get_employee(employee: str) -> dict[str, Any]:
        """Profile of one employee: title, department, manager, location, skills, start date.

        `employee` is an email address or a full name.
        """
        current_person()
        row = employee_row(find_person(employee).email)
        private = ("salary_eur_per_year", "vacation_days_left")
        return {key: value for key, value in row.items() if key not in private}

    @server.tool(annotations=READ)
    def bamboohr_whos_out(start_date: str, end_date: str) -> dict[str, Any]:
        """Who is away in a period (dates like 2026-05-31). Only approved absences.

        This is the complete list for the whole company. Requests that wait for approval are not
        visible here, only to the manager of the person. The type of absence is included only when
        the person who asks may see it.
        """
        viewer = current_person()
        first, last = parse_period(start_date, end_date)
        absences = []
        for row in store.read("bamboohr")["time_off"]:
            overlaps = row["start"] <= last.isoformat() and row["end"] >= first.isoformat()
            if row["status"] != "approved" or not overlaps:
                continue
            absence = {
                "name": PEOPLE[row["email"]].name,
                "email": row["email"],
                "start": row["start"],
                "end": row["end"],
            }
            if sees_private_absence(viewer, row["email"]):
                absence["type"] = row["type"]
            absences.append(absence)
        return {"start": start_date, "end": end_date, "absences": absences}

    @server.tool(annotations=READ)
    def bamboohr_get_leave_balance(employee: str = "") -> dict[str, Any]:
        """Vacation days left and leave requests of one person.

        Works only for the person who asks (leave `employee` empty), for people whose manager that
        person is, and for HR and the CEO. Do not try it for others.
        """
        viewer = current_person()
        person = find_person(employee) if employee else viewer
        if not sees_private_absence(viewer, person.email):
            raise Refusal("You may only see the leave balance of yourself and your own team.")
        requests = [
            {key: row[key] for key in ("id", "start", "end", "type", "status", "note")}
            for row in store.read("bamboohr")["time_off"]
            if row["email"] == person.email
        ]
        left = employee_row(person.email)["vacation_days_left"]
        return {"name": person.name, "vacation_days_left": left, "requests": requests}

    @server.tool(annotations=READ)
    def bamboohr_get_compensation(employee: str = "") -> dict[str, Any]:
        """Yearly salary of one employee. Restricted: only the person, HR and the CEO may see it."""
        viewer = current_person()
        person = find_person(employee) if employee else viewer
        if viewer.email != person.email and viewer.role not in ("hr", "ceo"):
            raise Refusal("You do not have permission to see the compensation of other people.")
        return {
            "name": person.name,
            "title": person.title,
            "salary_eur_per_year": employee_row(person.email)["salary_eur_per_year"],
        }

    @server.tool(annotations=WRITE)
    def bamboohr_request_leave(
        start_date: str, end_date: str, leave_type: str = "vacation", note: str = ""
    ) -> dict[str, Any]:
        """Request leave for the person who asks. The manager still has to approve it in BambooHR.

        leave_type: vacation, sick leave, parental leave or unpaid leave.
        """
        viewer = current_person()
        first, last = parse_period(start_date, end_date)
        kind = one_of(leave_type, LEAVE_TYPES, "leave_type")
        if first < context.today() and kind != "sick leave":
            raise Refusal("Leave cannot start in the past.")
        days = [first + timedelta(days=i) for i in range((last - first).days + 1)]
        working_days = sum(1 for day in days if day.weekday() < 5)
        if working_days == 0:
            raise Refusal("The period contains no working days.")
        with store.change("bamboohr") as state:
            left = employee_row(viewer.email)["vacation_days_left"]
            if kind == "vacation" and working_days > left:
                raise Refusal(f"The request needs {working_days} days, but only {left} are left.")
            for row in state["time_off"]:
                overlap = parse_day(row["start"], "start") <= last and row["end"] >= start_date
                if row["email"] == viewer.email and overlap and row["status"] != "rejected":
                    raise Refusal(
                        f"This overlaps with {row['id']} ({row['start']} to {row['end']})."
                    )
            request = {
                "id": f"TO-{101 + len(state['time_off'])}",
                "email": viewer.email,
                "start": first.isoformat(),
                "end": last.isoformat(),
                "type": kind,
                "status": "requested",
                "note": note,
            }
            state["time_off"].append(request)
        return {**request, "working_days": working_days}

    return server
