"""The tools of all systems, for one person. The only file that talks to `langchain.mcp`."""

from __future__ import annotations

import asyncio
import logging
import warnings
from collections.abc import Generator
from dataclasses import dataclass, field
from typing import Any

import httpx2
from fastmcp import Client
from fastmcp.client.transports import StreamableHttpTransport
from langchain_core.tools import BaseTool

from company_agent.agent.names import InternalNames
from company_agent.identity import TokenIssuer
from company_agent.settings import SystemConfig

with warnings.catch_warnings():
    warnings.simplefilter("ignore")
    from langchain.mcp import MCPAdapter

logger = logging.getLogger(__name__)


@dataclass(frozen=True, slots=True)
class SystemTool:
    """One tool, with what the approval policy needs to know about it."""

    tool: BaseTool
    system: SystemConfig
    read_only: bool

    @property
    def name(self) -> str:
        return self.tool.name

    def definition(self) -> dict[str, Any]:
        """What the model sees."""
        return {
            "name": self.tool.name,
            "description": self.tool.description,
            "input_schema": self.tool.args_schema,
        }


@dataclass(frozen=True, slots=True)
class Toolbox:
    """Everything one person can use. Calls made with it carry this person's token."""

    tools: dict[str, SystemTool]
    unavailable: list[str] = field(default_factory=list)
    names: InternalNames | None = None


class ToolboxFactory:
    def __init__(
        self, systems: list[SystemConfig], tokens: TokenIssuer, timeout_seconds: float
    ) -> None:
        self._systems = systems
        self._tokens = tokens
        self._timeout = timeout_seconds

    async def open(self, email: str) -> Toolbox:
        """Ask every system for its tools. A system that does not answer is left out."""
        loaded = await asyncio.gather(*(self._load(system, email) for system in self._systems))
        tools: dict[str, SystemTool] = {}
        for system_tools in loaded:
            for tool in system_tools or []:
                if tool.name in tools:
                    raise ValueError(
                        f"Two systems offer the tool '{tool.name}': "
                        f"{tools[tool.name].system.label} and {tool.system.label}."
                    )
                tools[tool.name] = tool
        return Toolbox(
            tools=tools,
            unavailable=[
                system.label
                for system, found in zip(self._systems, loaded, strict=True)
                if found is None
            ],
            names=await InternalNames.load({name: tool.tool for name, tool in tools.items()}),
        )

    async def _load(self, system: SystemConfig, email: str) -> list[SystemTool] | None:
        transport = StreamableHttpTransport(
            system.url, auth=_PersonAuth(self._tokens, email, system.name)
        )
        try:
            found = await MCPAdapter(Client(transport, timeout=self._timeout)).list_tools()
        except Exception as error:
            logger.warning("%s is not available: %s", system.label, type(error).__name__)
            return None
        return [SystemTool(tool, system, read_only=_is_read_only(tool)) for tool in found]


def _is_read_only(tool: BaseTool) -> bool:
    """Only an explicit mark counts. A tool that says nothing is treated as a change."""
    mcp = (tool.metadata or {}).get("mcp", {})
    annotations = mcp.get("tool", {}).get("annotations", {})
    return annotations.get("read_only_hint") is True


class _PersonAuth(httpx2.Auth):
    """Signs a new token for each request, so a long turn never runs into an expired one."""

    def __init__(self, tokens: TokenIssuer, email: str, system: str) -> None:
        self._tokens = tokens
        self._email = email
        self._system = system

    def auth_flow(self, request: httpx2.Request) -> Generator[httpx2.Request, httpx2.Response]:
        token = self._tokens.for_system(self._email, self._system)
        request.headers["Authorization"] = f"Bearer {token}"
        yield request
