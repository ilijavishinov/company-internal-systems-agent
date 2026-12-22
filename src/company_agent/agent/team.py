"""Who is in the team and which tools each member has. The borders between agents are here."""

from __future__ import annotations

import tomllib
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any

from company_agent.agent.toolbox import Toolbox


@dataclass(frozen=True, slots=True)
class Specialist:
    name: str
    label: str
    systems: tuple[str, ...]
    about: str

    @property
    def tool_name(self) -> str:
        """The tool that gives this specialist a task. Also the name of its node in the graph."""
        return f"ask_{self.name}"

    def toolbox(self, everything: Toolbox) -> Toolbox:
        """Only reading, and only in the own area."""
        return replace(
            everything,
            tools={
                name: tool
                for name, tool in everything.tools.items()
                if tool.read_only and tool.system.name in self.systems
            },
        )

    def definition(self) -> dict[str, Any]:
        """The tool as the coordinator sees it."""
        return {
            "name": self.tool_name,
            "description": (
                f"Give a task to the {self.label} specialist, who can look up: {self.about}. "
                "The specialist can only read. It sees nothing but this task."
            ),
            "input_schema": {
                "type": "object",
                "properties": {
                    "task": {
                        "type": "string",
                        "description": (
                            "A complete task: what you need, for which people, projects and dates, "
                            "and what it is for."
                        ),
                    }
                },
                "required": ["task"],
                "additionalProperties": False,
            },
        }


@dataclass(frozen=True, slots=True)
class Team:
    specialists: tuple[Specialist, ...]

    def __post_init__(self) -> None:
        owners: dict[str, str] = {}
        for specialist in self.specialists:
            for system in specialist.systems:
                if system in owners:
                    raise ValueError(
                        f"The system '{system}' has two specialists: "
                        f"{owners[system]} and {specialist.name}."
                    )
                owners[system] = specialist.name

    @classmethod
    def load(cls, path: Path) -> Team:
        entries = tomllib.loads(path.read_text())["specialists"]
        return cls(
            tuple(
                Specialist(name, entry["label"], tuple(entry["systems"]), entry["about"])
                for name, entry in entries.items()
            )
        )

    def coordinator_toolbox(self, everything: Toolbox) -> Toolbox:
        """All tools that no specialist has, so that none can be forgotten."""
        taken = {name for member in self.specialists for name in member.toolbox(everything).tools}
        return replace(
            everything,
            tools={name: tool for name, tool in everything.tools.items() if name not in taken},
        )

    def available(self, everything: Toolbox) -> list[Specialist]:
        """Specialists with at least one system that answers."""
        return [member for member in self.specialists if member.toolbox(everything).tools]
