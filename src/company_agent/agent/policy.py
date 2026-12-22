"""Decides which calls wait for the person. This file is the whole rule."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from company_agent.agent.toolbox import Toolbox

WEB_SEARCH = "web_search"


def reason_to_ask(toolbox: Toolbox, tool_name: str, arguments: Mapping[str, Any]) -> str | None:
    """Why this call needs approval, or None when it may run at once."""
    tool = toolbox.tools[tool_name]
    match tool.system.approval:
        case "never":
            return None
        case "always":
            return f"Every action in {tool.system.label} needs your approval."
    if not tool.read_only:
        return f"This changes data in {tool.system.label}."
    if tool_name == WEB_SEARCH:
        if toolbox.names is None:
            return "This leaves the company, and the list of internal names could not be checked."
        # All arguments, because everything in the call leaves the company.
        found = toolbox.names.find(" ".join(str(value) for value in arguments.values()))
        if found:
            return f"This leaves the company and contains: {', '.join(found)}."
    return None
