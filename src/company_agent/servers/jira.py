"""Mock Jira: projects and issues."""

from __future__ import annotations

from collections import Counter
from typing import Any

from fastmcp import FastMCP

from company_agent.mock.seed import PRIORITIES, STATUSES
from company_agent.mock.store import SystemState
from company_agent.servers.common import (
    MAX_RESULTS,
    READ,
    WRITE,
    Refusal,
    ServerContext,
    current_person,
    find_person,
    may_read,
    new_server,
    one_of,
    parse_day,
)

_SUMMARY_FIELDS = (
    "key", "title", "status", "priority", "assignee", "story_points", "due", "updated",
)  # fmt: skip


def create(context: ServerContext) -> FastMCP:
    server = new_server("jira", "Jira", context)
    store = context.store

    def visible_projects(state: SystemState) -> dict[str, dict[str, Any]]:
        person = current_person()
        return {p["key"]: p for p in state["projects"] if may_read(person, p["readers"])}

    def project_key(state: SystemState, project: str) -> str:
        """The key for a key or a name, only among projects the person may see."""
        for key, row in visible_projects(state).items():
            if project.strip().casefold() in (key.casefold(), row["name"].casefold()):
                return key
        raise Refusal(f"There is no project '{project}', or you have no access to it.")

    def issue_by_key(state: SystemState, key: str) -> dict[str, Any]:
        visible = visible_projects(state)
        for issue in state["issues"]:
            if issue["key"].casefold() == key.strip().casefold() and issue["project"] in visible:
                found: dict[str, Any] = issue
                return found
        raise Refusal(f"There is no issue '{key}', or you have no access to it.")

    def is_overdue(issue: dict[str, Any]) -> bool:
        due = issue["due"]
        return issue["status"] != "Done" and bool(due) and due < context.today().isoformat()

    @server.tool(annotations=READ)
    def jira_list_projects() -> dict[str, Any]:
        """All Jira projects with key, name and lead."""
        projects = visible_projects(store.read("jira")).values()
        return {"projects": [{k: p[k] for k in ("key", "name", "lead")} for p in projects]}

    @server.tool(annotations=READ)
    def jira_project_summary(project: str) -> dict[str, Any]:
        """Progress of one project (key or name): issues per status, story points, overdue and
        blocked issues."""
        state = store.read("jira")
        key = project_key(state, project)
        issues = [issue for issue in state["issues"] if issue["project"] == key]
        total = sum(issue["story_points"] for issue in issues)
        done = sum(issue["story_points"] for issue in issues if issue["status"] == "Done")
        return {
            "project": key,
            "issues_per_status": dict(Counter(issue["status"] for issue in issues)),
            "story_points_total": total,
            "story_points_done": done,
            "percent_done": round(100 * done / total) if total else 0,
            "overdue": [i["key"] for i in issues if is_overdue(i)],
            "blocked": [i["key"] for i in issues if i["status"] == "Blocked"],
        }

    @server.tool(annotations=READ)
    def jira_search_issues(
        project: str = "",
        assignee: str = "",
        status: str = "",
        priority: str = "",
        text: str = "",
        open_only: bool = False,
        overdue_only: bool = False,
    ) -> dict[str, Any]:
        """Find issues. All filters are optional and are combined.

        assignee: email or full name. status: To Do, In Progress, Blocked, In Review or Done.
        priority: Low, Medium, High or Critical. text: searched in title and description.
        """
        state = store.read("jira")
        keys = {project_key(state, project)} if project else set(visible_projects(state))
        email = find_person(assignee).email if assignee else ""
        wanted_status = one_of(status, STATUSES, "status") if status else ""
        wanted_priority = one_of(priority, PRIORITIES, "priority") if priority else ""
        found = [
            {field: issue[field] for field in _SUMMARY_FIELDS}
            for issue in state["issues"]
            if issue["project"] in keys
            and email in ("", issue["assignee"])
            and wanted_status in ("", issue["status"])
            and wanted_priority in ("", issue["priority"])
            and text.casefold() in f"{issue['title']} {issue['description']}".casefold()
            and not (open_only and issue["status"] == "Done")
            and not (overdue_only and not is_overdue(issue))
        ]
        return {"total": len(found), "issues": found[:MAX_RESULTS]}

    @server.tool(annotations=READ)
    def jira_get_issue(key: str) -> dict[str, Any]:
        """One issue with all fields and comments."""
        return issue_by_key(store.read("jira"), key)

    @server.tool(annotations=WRITE)
    def jira_create_issue(
        project: str,
        title: str,
        description: str = "",
        priority: str = "Medium",
        assignee: str = "",
        due_date: str = "",
        story_points: int = 0,
    ) -> dict[str, Any]:
        """Create an issue. The person who asks becomes the reporter."""
        person = current_person()
        if not title.strip():
            raise Refusal("title must not be empty.")
        with store.change("jira") as state:
            key = project_key(state, project)
            number = 1 + sum(1 for issue in state["issues"] if issue["project"] == key)
            today = context.today().isoformat()
            issue: dict[str, Any] = {
                "key": f"{key}-{number}",
                "project": key,
                "title": title.strip(),
                "description": description,
                "status": "To Do",
                "priority": one_of(priority, PRIORITIES, "priority"),
                "assignee": find_person(assignee).email if assignee else None,
                "reporter": person.email,
                "story_points": max(story_points, 0),
                "created": today,
                "due": parse_day(due_date, "due_date").isoformat() if due_date else None,
                "updated": today,
                "resolved": None,
                "comments": [],
            }
            state["issues"].append(issue)
        return issue

    @server.tool(annotations=WRITE)
    def jira_add_comment(key: str, text: str) -> dict[str, Any]:
        """Add a comment to an issue in the name of the person who asks."""
        person = current_person()
        if not text.strip():
            raise Refusal("text must not be empty.")
        today = context.today().isoformat()
        with store.change("jira") as state:
            issue = issue_by_key(state, key)
            issue["comments"].append({"author": person.email, "date": today, "text": text})
            issue["updated"] = today
        return {"key": issue["key"], "comments": len(issue["comments"])}

    @server.tool(annotations=WRITE)
    def jira_update_issue(key: str, status: str = "", assignee: str = "") -> dict[str, Any]:
        """Change the status or the assignee of an issue, or both.

        status: To Do, In Progress, Blocked, In Review or Done.
        """
        current_person()
        if not status and not assignee:
            raise Refusal("Give a new status, a new assignee, or both.")
        today = context.today().isoformat()
        with store.change("jira") as state:
            issue = issue_by_key(state, key)
            if status:
                issue["status"] = one_of(status, STATUSES, "status")
                issue["resolved"] = today if issue["status"] == "Done" else None
            if assignee:
                issue["assignee"] = find_person(assignee).email
            issue["updated"] = today
        return {field: issue[field] for field in _SUMMARY_FIELDS}

    return server
