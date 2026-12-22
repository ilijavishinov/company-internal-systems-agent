"""Asks a single agent and the team the same questions, on fresh mock data.

The expected facts are patterns written by hand from the mock data. They show whether a fact was
mentioned, not whether the answer is good, so read the saved answers too.
"""

from __future__ import annotations

import asyncio
import re
import socket
import tempfile
import time
from collections.abc import AsyncIterator, Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from langchain_core.language_models import BaseChatModel

from company_agent.agent.record import Usage
from company_agent.application import mock_systems, open_store
from company_agent.mock.people import email_of
from company_agent.mock.store import MockStore
from company_agent.service import ChatService, Event
from company_agent.settings import Mode, Settings

ANA = email_of("ana.petrova")
MODES: tuple[Mode, ...] = ("single", "team")
NOT_NOW = {"approved": False, "reason": "Not needed for this question."}


@dataclass(frozen=True, slots=True)
class Question:
    text: str
    facts: dict[str, str]
    """What a complete answer mentions: a name for it, and a pattern."""


QUESTIONS = (
    Question(
        "Which of our projects is most at risk right now, and why?",
        {
            "Helios": r"Helios",
            "missing production keys": r"HEL-8\b",
            "blocked load test": r"HEL-10\b",
            "open security findings": r"HEL-13\b",
            "hours almost used up": r"\b9[23](\.\d+)?\s?%|115[.,]5|1[.,]?584[.,]5",
            "Marko is away": r"Marko",
        },
    ),
    Question(
        "The client has still not sent the production keys for the Helios payment integration. "
        "What does the contract let us do, by when, and what does it cost us if we do nothing?",
        {
            "written notice": r"writ(ten|ing)",
            "10 working days": r"\b(10|ten)[ -](working|business)[ -]days?",
            "2 % per week": r"\b2\s?%|1[.,]?870",
            "at most 10 %": r"\b10\s?%|9[.,]?350",
            "the issue in Jira": r"HEL-8\b",
        },
    ),
    Question(
        "Кој е отсутен следната недела и какви итни задачи има?",
        {
            "Marko": r"Марко|Marko",
            "missing production keys": r"HEL-8\b",
            "open security findings": r"HEL-13\b",
            "in Macedonian": r"[а-шѓѕјљњќџ]{4,}",
        },
    ),
)


@dataclass(frozen=True, slots=True)
class Result:
    question: Question
    mode: Mode
    text: str
    seconds: float
    usage: Usage
    failed_calls: int

    @property
    def missing(self) -> list[str]:
        return [
            name
            for name, pattern in self.question.facts.items()
            if not re.search(pattern, self.text, re.IGNORECASE)
        ]


async def compare(
    settings: Settings,
    model: BaseChatModel,
    specialist_model: BaseChatModel,
    store: MockStore,
    runs: int,
) -> AsyncIterator[Result]:
    """Both modes answer a question at the same time, so that both have the same conditions."""
    async with ChatService.open(settings, model, store, specialist_model) as chat:
        for _ in range(runs):
            for question in QUESTIONS:
                for result in await asyncio.gather(
                    *(_answer(chat, question, mode) for mode in MODES)
                ):
                    yield result


async def _answer(chat: ChatService, question: Question, mode: Mode) -> Result:
    started = time.perf_counter()
    thread = await chat.create_thread(ANA, question.text, mode)
    last = await _last(await chat.ask(ANA, thread.id, question.text))
    while last["type"] == "approval":
        decisions: dict[str, dict[str, Any]] = {a["id"]: NOT_NOW for a in last["actions"]}
        last = await _last(await chat.decide(ANA, thread.id, decisions))
    if last["type"] != "answer":
        raise RuntimeError(f"No answer from mode '{mode}': {last.get('message')}")
    return Result(
        question,
        mode,
        last["text"],
        time.perf_counter() - started,
        last["usage"],
        _failed(last["steps"]),
    )


def _failed(steps: list[dict[str, Any]]) -> int:
    """Refused or failed calls, also those of specialists. Many of them mean wasted work."""
    return sum((not step["ok"]) + _failed(step.get("steps", [])) for step in steps)


async def _last(events: AsyncIterator[Event]) -> Event:
    last: Event = {"type": "nothing"}
    async for event in events:
        last = event
    return last


@contextmanager
def separate_systems(settings: Settings) -> Iterator[tuple[Settings, MockStore]]:
    """Fresh systems in a temporary folder, so that the demo's data does not change."""
    with tempfile.TemporaryDirectory(prefix="company-agent-") as folder, socket.socket() as probe:
        probe.bind((settings.host, 0))
        port = probe.getsockname()[1]
        probe.close()
        own = settings.model_copy(update={"data_dir": Path(folder), "systems_port": port})
        store = open_store(own)
        with mock_systems(own, store):
            yield own, store
