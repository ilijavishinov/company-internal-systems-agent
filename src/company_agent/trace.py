"""Records how a question was answered: one step per agent, model call, tool call and approval.

A step is what OpenTelemetry calls a span. Steps form a tree through `parent`; the root is the
agent that talks to the person. Summaries go to the page while it happens. The content of a step,
such as all messages of a model call, stays in the database until somebody opens it.

Recording never disturbs an answer: a failure here is logged and the work goes on.
"""

from __future__ import annotations

import json
import logging
import sqlite3
import threading
import time
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from functools import wraps
from pathlib import Path
from typing import Any, Literal

from langchain_core.messages import AIMessage, AnyMessage, HumanMessage, SystemMessage, ToolMessage
from langgraph.config import get_stream_writer

logger = logging.getLogger(__name__)

type Kind = Literal["agent", "model", "tool", "approval"]
type Status = Literal["running", "waiting", "ok", "failed", "interrupted"]

ROOT = "question"
SUMMARY = ("turn", "id", "parent", "kind", "name", "start", "end", "status", "attributes")


class TraceStore:
    def __init__(self, path: Path, keep_content: bool = True) -> None:
        self.keep_content = keep_content
        self._lock = threading.Lock()
        path.parent.mkdir(parents=True, exist_ok=True)
        # LangGraph runs some nodes in threads, so the connection is shared under a lock.
        self._db = sqlite3.connect(path, check_same_thread=False)
        self._db.row_factory = sqlite3.Row
        self._db.execute("PRAGMA journal_mode=WAL")
        self._db.execute("PRAGMA synchronous=NORMAL")
        self._db.execute(
            "CREATE TABLE IF NOT EXISTS steps (thread TEXT, turn INTEGER, id TEXT, parent TEXT, "
            'kind TEXT, name TEXT, start REAL, "end" REAL, status TEXT, attributes TEXT, '
            "sent TEXT, received TEXT, PRIMARY KEY (thread, turn, id))"
        )

    def close(self) -> None:
        self._db.close()

    def start(self, thread: str, turn: int, step: dict[str, Any], sent: Any) -> dict[str, Any]:
        """Starting the same step again continues it: the first start and content are kept."""
        with self._lock, self._db:
            self._db.execute(
                "INSERT INTO steps VALUES (?, ?, ?, ?, ?, ?, ?, NULL, ?, ?, ?, NULL) "
                'ON CONFLICT DO UPDATE SET status = excluded.status, "end" = NULL',
                (
                    *(thread, turn, step["id"], step["parent"], step["kind"], step["name"]),
                    *(time.time(), step["status"], json.dumps(step["attributes"])),
                    self._content(sent),
                ),
            )
            return self._summary(thread, turn, step["id"])

    def finish(
        self, thread: str, turn: int, step_id: str, status: Status, received: Any, more: dict
    ) -> dict[str, Any]:
        with self._lock, self._db:
            self._db.execute(
                'UPDATE steps SET "end" = ?, status = ?, received = ?, '
                "attributes = json_patch(attributes, ?) WHERE thread = ? AND turn = ? AND id = ?",
                (
                    *(time.time(), status, self._content(received), json.dumps(more)),
                    *(thread, turn, step_id),
                ),
            )
            return self._summary(thread, turn, step_id)

    def mark(self, thread: str, turn: int, step_id: str, status: Status) -> dict[str, Any]:
        with self._lock, self._db:
            self._db.execute(
                "UPDATE steps SET status = ? WHERE thread = ? AND turn = ? AND id = ?",
                (status, thread, turn, step_id),
            )
            return self._summary(thread, turn, step_id)

    def close_interrupted(self, thread: str) -> None:
        """Nothing runs any more. Open steps end where the last sign of life was."""
        with self._lock, self._db:
            self._db.execute(
                "UPDATE steps SET status = 'interrupted', \"end\" = (SELECT "
                'MAX(MAX(start), COALESCE(MAX("end"), 0)) FROM steps AS other '
                "WHERE other.thread = steps.thread AND other.turn = steps.turn) "
                'WHERE thread = ? AND "end" IS NULL',
                (thread,),
            )

    def steps(self, thread: str) -> list[dict[str, Any]]:
        with self._lock:
            rows = self._db.execute(
                "SELECT * FROM steps WHERE thread = ? ORDER BY turn, start, rowid", (thread,)
            ).fetchall()
        return [_summary(row) for row in rows]

    def content(self, thread: str, turn: int, step_id: str) -> dict[str, Any] | None:
        with self._lock:
            row = self._db.execute(
                "SELECT sent, received FROM steps WHERE thread = ? AND turn = ? AND id = ?",
                (thread, turn, step_id),
            ).fetchone()
        if row is None:
            return None
        return {key: json.loads(row[key]) if row[key] else None for key in ("sent", "received")}

    def _content(self, value: Any) -> str | None:
        if value is None or not self.keep_content:
            return None
        return json.dumps(value, ensure_ascii=False, default=str)

    def _summary(self, thread: str, turn: int, step_id: str) -> dict[str, Any]:
        row = self._db.execute(
            "SELECT * FROM steps WHERE thread = ? AND turn = ? AND id = ?", (thread, turn, step_id)
        ).fetchone()
        return _summary(row)


def _summary(row: sqlite3.Row) -> dict[str, Any]:
    return {key: row[key] for key in SUMMARY} | {"attributes": json.loads(row["attributes"])}


def _harmless[**P, R](method: Callable[P, R]) -> Callable[P, R | None]:
    @wraps(method)
    def guarded(*args: P.args, **kwargs: P.kwargs) -> R | None:
        try:
            return method(*args, **kwargs)
        except Exception:
            logger.exception("A step could not be recorded")
            return None

    return guarded


@dataclass(frozen=True, slots=True)
class TurnTrace:
    """Records the steps of one question."""

    store: TraceStore
    thread: str
    turn: int
    emit: Callable[[dict[str, Any]], None] | None = None
    """Where summaries go. By default to the stream of the running graph."""

    @_harmless
    def start(
        self, step_id: str, kind: Kind, name: str, parent: str, sent: Any = None, **attributes: Any
    ) -> None:
        step: dict[str, Any] = {"id": step_id, "parent": parent, "kind": kind, "name": name}
        step |= {"status": "running", "attributes": attributes}
        self._show(self.store.start(self.thread, self.turn, step, sent))

    @_harmless
    def finish(self, step_id: str, status: Status, received: Any = None, **attributes: Any) -> None:
        self._show(self.store.finish(self.thread, self.turn, step_id, status, received, attributes))

    @_harmless
    def wait(self, step_id: str) -> None:
        """The step goes on after a decision of the person."""
        self._show(self.store.mark(self.thread, self.turn, step_id, "waiting"))

    @_harmless
    def close_earlier(self) -> None:
        self.store.close_interrupted(self.thread)

    def _show(self, summary: dict[str, Any]) -> None:
        (self.emit or get_stream_writer())({"type": "step", "step": summary})


def readable(messages: Sequence[AnyMessage]) -> list[dict[str, Any]]:
    """Messages as the panel shows them, in the order in which the model gets them."""
    names = {
        call["id"]: call["name"]
        for message in messages
        if isinstance(message, AIMessage)
        for call in message.tool_calls
    }
    shown: list[dict[str, Any]] = []
    for message in messages:
        entry: dict[str, Any] = {"role": "message", "text": str(message.text)}
        if isinstance(message, SystemMessage):
            entry["role"] = "instructions"
        elif isinstance(message, HumanMessage):
            entry["role"] = "request"
        elif isinstance(message, AIMessage):
            entry["role"] = "reply"
            entry["calls"] = [
                {"name": call["name"], "arguments": call["args"]} for call in message.tool_calls
            ]
        elif isinstance(message, ToolMessage):
            entry["role"] = "result"
            entry["name"] = names.get(message.tool_call_id, message.name)
        shown.append(entry)
    return shown
