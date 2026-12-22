"""Real MCP servers over HTTP with fresh mock data, and a scripted stand-in for the model."""

from __future__ import annotations

import re
import socket
from collections.abc import AsyncIterator, Iterator
from contextlib import AbstractAsyncContextManager
from dataclasses import dataclass
from datetime import date
from typing import Any

import pytest
from langchain_core.language_models import BaseChatModel
from langchain_core.messages import AIMessage, BaseMessage
from langchain_core.outputs import ChatGeneration, ChatResult
from pydantic import Field

from company_agent.agent.toolbox import Toolbox, ToolboxFactory
from company_agent.application import mock_systems
from company_agent.audit import AuditLog
from company_agent.identity import TokenIssuer
from company_agent.mock.people import email_of
from company_agent.mock.store import MockStore
from company_agent.service import ChatService, Event
from company_agent.settings import Settings

TODAY = date(2026, 5, 13)  # a Wednesday; the next Monday is 2026-05-18

ANA = email_of("ana.petrova")
MARKO = email_of("marko.nikolov")
ELENA = email_of("elena.dimova")
VIKTOR = email_of("viktor.stojanov")


class FakeSearch:
    """Stands in for the search provider and remembers what would have left the company."""

    def __init__(self) -> None:
        self.queries: list[str] = []
        self.fails = False

    def __call__(self, query: str, limit: int) -> list[dict[str, str]]:
        self.queries.append(query)
        if self.fails:
            raise TimeoutError
        return [{"title": "Example", "url": "https://example.com/a", "excerpt": "An excerpt"}]


class ScriptedModel(BaseChatModel):
    """Gives the prepared replies in order and remembers what it was sent."""

    replies: list[Any]
    seen: list[list[BaseMessage]] = Field(default_factory=list)
    tools_seen: list[Any] = Field(default_factory=list)

    @property
    def _llm_type(self) -> str:
        return "scripted"

    def bind_tools(self, tools: Any, **kwargs: Any) -> Any:
        self.tools_seen.append(tools)
        return self

    def _generate(self, messages: list[BaseMessage], *args: Any, **kwargs: Any) -> ChatResult:
        self.seen.append(messages)
        reply = self.replies.pop(0)
        if isinstance(reply, Exception):
            raise reply
        return ChatResult(generations=[ChatGeneration(message=reply)])


def calls(*requests: tuple[str, dict[str, Any]], ids: str = "call") -> AIMessage:
    """A reply that asks for tools. The ids are call-0, call-1, ... within the reply."""
    return AIMessage(
        "",
        tool_calls=[
            {"name": name, "args": arguments, "id": f"{ids}-{number}"}
            for number, (name, arguments) in enumerate(requests)
        ],
    )


@dataclass
class Systems:
    settings: Settings
    store: MockStore
    search: FakeSearch

    async def toolbox(self, email: str) -> Toolbox:
        tokens = TokenIssuer(self.settings.signing_secret())
        return await ToolboxFactory(self.settings.systems(), tokens, 10).open(email)

    async def call(self, email: str, tool: str, **arguments: Any) -> Any:
        """Call a tool as a person. Returns its data, or raises Refused."""
        toolbox = await self.toolbox(email)
        message = await toolbox.tools[tool].tool.ainvoke(
            {"type": "tool_call", "id": "1", "name": tool, "args": arguments}
        )
        if message.status == "error":
            raise Refused(str(message.text))
        return message.artifact["structured_content"]

    def chat(
        self, model: BaseChatModel, specialist_model: BaseChatModel | None = None
    ) -> AbstractAsyncContextManager[ChatService]:
        return ChatService.open(self.settings, model, self.store, specialist_model)

    @property
    def audit(self) -> list[dict[str, Any]]:
        return AuditLog(self.settings.data_dir / "audit.jsonl").entries()


class Refused(Exception):
    pass


async def collect(events: AsyncIterator[Event]) -> list[Event]:
    return [event async for event in events]


def free_port() -> int:
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        port: int = probe.getsockname()[1]
        return port


@pytest.fixture(scope="session")
def running_systems(tmp_path_factory: pytest.TempPathFactory) -> Iterator[Systems]:
    folder = tmp_path_factory.mktemp("systems")
    # Most tests are about rules that both modes share, so they use the simpler one.
    settings = Settings(data_dir=folder, systems_port=free_port(), mode="single", _env_file=None)
    store = MockStore(folder / "mock", today=lambda: TODAY)
    store.reset()
    search = FakeSearch()
    with mock_systems(settings, store, search):
        yield Systems(settings, store, search)


@pytest.fixture
def systems(running_systems: Systems) -> Systems:
    """The running servers with new data, no conversations and an empty record."""
    running_systems.store.reset()
    running_systems.search.queries.clear()
    running_systems.search.fails = False
    for name in (
        "audit.jsonl",
        "conversations.sqlite",
        "checkpoints.sqlite",
        "traces.sqlite",
        "traces.sqlite-wal",
        "traces.sqlite-shm",
    ):
        (running_systems.settings.data_dir / name).unlink(missing_ok=True)
    return running_systems


class ScriptedTeam(BaseChatModel):
    """Gives each member of the team its own prepared replies, because they work at once.

    `log` keeps who was asked, in order. A reply can be a function, for example to wait."""

    replies: dict[str, list[Any]]
    log: list[tuple[str, list[BaseMessage]]] = Field(default_factory=list)
    tools_seen: dict[str, list[str]] = Field(default_factory=dict)

    @property
    def _llm_type(self) -> str:
        return "scripted-team"

    def bind_tools(self, tools: Any, **kwargs: Any) -> Any:
        return self.bind(tool_names=[tool["name"] for tool in tools])

    def _generate(self, *args: Any, **kwargs: Any) -> ChatResult:
        raise NotImplementedError

    async def _agenerate(
        self, messages: list[BaseMessage], *args: Any, tool_names: Any = (), **kwargs: Any
    ) -> ChatResult:
        found = re.match(r"You are the (\w+) specialist", str(messages[0].content))
        role = found[1].lower() if found else "coordinator"
        self.log.append((role, messages))
        self.tools_seen[role] = list(tool_names)
        reply = self.replies[role].pop(0)
        if callable(reply):
            reply = await reply()
        if isinstance(reply, Exception):
            raise reply
        return ChatResult(generations=[ChatGeneration(message=reply)])

    def seen_by(self, role: str) -> list[list[BaseMessage]]:
        return [messages for name, messages in self.log if name == role]
