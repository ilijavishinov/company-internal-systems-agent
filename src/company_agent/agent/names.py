"""Recognises internal names in a text that is about to leave the company."""

from __future__ import annotations

import logging
import re
import unicodedata
from collections.abc import Iterable, Mapping
from typing import Any, Self

from langchain_core.tools import BaseTool

logger = logging.getLogger(__name__)

_CYRILLIC = str.maketrans(
    {
        "а": "a", "б": "b", "в": "v", "г": "g", "д": "d", "ѓ": "gj", "е": "e", "ж": "z", "з": "z",
        "ѕ": "dz", "и": "i", "ј": "j", "к": "k", "л": "l", "љ": "lj", "м": "m", "н": "n", "њ": "nj",
        "о": "o", "п": "p", "р": "r", "с": "s", "т": "t", "ќ": "kj", "у": "u", "ф": "f", "х": "h",
        "ц": "c", "ч": "c", "џ": "dz", "ш": "s",
    }
)  # fmt: skip
# Spellings that sound alike, so that "Нордлис" matches "Nordlys" and "Тесерикс" matches "Tesserix".
_SOUNDS = (("ph", "f"), ("sh", "s"), ("ch", "c"), ("zh", "z"), ("x", "ks"), ("y", "i"), ("w", "v"))
_SHORTEST_SINGLE_WORD = 5


def fold(text: str) -> str:
    """Lower case, Latin script, without accents, punctuation and double letters."""
    text = unicodedata.normalize("NFC", text).casefold().translate(_CYRILLIC)
    text = "".join(c for c in unicodedata.normalize("NFKD", text) if not unicodedata.combining(c))
    for spelling, sound in _SOUNDS:
        text = text.replace(spelling, sound)
    text = re.sub(r"(.)\1+", r"\1", text)
    return " ".join(re.findall(r"[a-z0-9]+", text))


class InternalNames:
    """Names of clients, client projects and colleagues."""

    def __init__(
        self, clients: Iterable[str], projects: Iterable[str], people: Iterable[str]
    ) -> None:
        self._patterns: dict[str, str] = {}
        for client in clients:
            self._patterns[fold(client)] = client
            # "Nordlys" alone also points to the client "Nordlys Grid".
            first = client.split()[0]
            if len(first) >= _SHORTEST_SINGLE_WORD:
                self._patterns.setdefault(fold(first), client)
        for project in projects:
            self._patterns.setdefault(fold(project), project)
        for person in people:
            self._patterns[fold(person)] = person
            self._patterns[fold(" ".join(reversed(person.split())))] = person

    @classmethod
    async def load(cls, tools: Mapping[str, BaseTool]) -> Self | None:
        """Read the names from TMA and BambooHR. None when they cannot be read completely."""
        try:
            work = await _call(tools["tma_list_projects"])
            staff = await _call(tools["bamboohr_search_employees"])
            return cls(
                clients=[client["name"] for client in work["clients"]],
                projects=[row["name"] for row in work["projects"] if row["client"]],
                people=[employee["name"] for employee in staff["employees"]],
            )
        except Exception as error:
            logger.warning("Internal names are not available: %s", type(error).__name__)
            return None

    def find(self, text: str) -> list[str]:
        """The internal names that occur in the text, each once."""
        folded = f" {fold(text)} "
        found = (name for pattern, name in self._patterns.items() if f" {pattern} " in folded)
        return list(dict.fromkeys(found))


async def _call(tool: BaseTool) -> dict[str, Any]:
    message = await tool.ainvoke(
        {"type": "tool_call", "id": "names", "name": tool.name, "args": {}}
    )
    if message.status == "error":
        raise RuntimeError(f"{tool.name} failed")
    content: dict[str, Any] = message.artifact["structured_content"]
    return content
