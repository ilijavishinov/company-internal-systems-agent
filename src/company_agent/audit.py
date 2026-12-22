"""A record of every tool call, one JSON object per line."""

from __future__ import annotations

import json
import threading
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Literal

type Decision = Literal["automatic", "approved", "rejected"]
type Outcome = Literal["success", "error", "not run"]


class AuditLog:
    def __init__(self, path: Path) -> None:
        self._path = path
        self._lock = threading.Lock()

    def record(
        self,
        *,
        person: str,
        thread: str,
        agent: str,
        tool: str,
        arguments: dict[str, Any],
        decision: Decision,
        outcome: Outcome,
        detail: str = "",
    ) -> None:
        entry = {
            "time": datetime.now(UTC).isoformat(timespec="seconds"),
            "person": person,
            "thread": thread,
            "agent": agent,
            "tool": tool,
            "arguments": arguments,
            "decision": decision,
            "outcome": outcome,
            "detail": detail,
        }
        with self._lock:
            self._path.parent.mkdir(parents=True, exist_ok=True)
            with self._path.open("a") as file:
                file.write(json.dumps(entry, ensure_ascii=False) + "\n")

    def entries(self) -> list[dict[str, Any]]:
        if not self._path.exists():
            return []
        return [json.loads(line) for line in self._path.read_text().splitlines()]
