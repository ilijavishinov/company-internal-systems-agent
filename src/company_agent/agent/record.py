"""Reads from messages what was done and what it took."""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from typing import Any, TypedDict

from langchain_core.messages import AIMessage, AnyMessage, ToolMessage

SHOWN_AS = "shown_as"
MODEL_CALL = "company_agent_model_call"


class Usage(TypedDict):
    model_calls: int
    input_tokens: int
    output_tokens: int
    # Only Claude Code reports a price, so this stays 0 with the Claude API.
    cost_usd: float


def outcome_of(message: ToolMessage) -> dict[str, Any]:
    """What the page shows about a finished call."""
    outcome: dict[str, Any] = {"ok": message.status != "error"}
    if message.status == "error":
        outcome["error"] = str(message.text)
    content = (message.artifact or {}).get("structured_content") or {}
    if isinstance(content, dict) and "document_id" in content and "filename" in content:
        outcome["document"] = {"id": content["document_id"], "filename": content["filename"]}
    return outcome


def steps_of(messages: Iterable[AnyMessage]) -> list[dict[str, Any]]:
    """The finished calls. The task of a specialist contains the specialist's own calls."""
    return [
        {**message.additional_kwargs.get(SHOWN_AS, {}), **outcome_of(message)}
        for message in messages
        if isinstance(message, ToolMessage)
    ]


def sources_of(steps: Iterable[dict[str, Any]]) -> list[str]:
    """The systems that were read successfully, by whichever agent."""
    found: list[str] = []
    for step in steps:
        if step["ok"] and step.get("read_only"):
            found.append(step["system"])
        found += sources_of(step.get("steps", []))
    return list(dict.fromkeys(found))


def usage_of(messages: Sequence[AnyMessage]) -> Usage:
    """What the model calls took, including those of specialists."""
    parts: list[Usage] = []
    for message in messages:
        if isinstance(message, AIMessage) and message.response_metadata.get(MODEL_CALL):
            tokens = message.usage_metadata
            parts.append(
                {
                    "model_calls": 1,
                    "input_tokens": tokens["input_tokens"] if tokens else 0,
                    "output_tokens": tokens["output_tokens"] if tokens else 0,
                    "cost_usd": message.response_metadata.get("cost_usd", 0.0),
                }
            )
        elif isinstance(message, ToolMessage):
            shown = message.additional_kwargs.get(SHOWN_AS, {})
            if "usage" in shown:
                parts.append(shown["usage"])
    return {
        "model_calls": sum(part["model_calls"] for part in parts),
        "input_tokens": sum(part["input_tokens"] for part in parts),
        "output_tokens": sum(part["output_tokens"] for part in parts),
        "cost_usd": sum(part["cost_usd"] for part in parts),
    }
