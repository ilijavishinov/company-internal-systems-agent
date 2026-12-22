"""The command line."""

from __future__ import annotations

import asyncio
import json
import logging
from collections.abc import AsyncIterator
from typing import Annotated, Any

import typer
import uvicorn
from rich.console import Console
from rich.markdown import Markdown
from rich.table import Table

from company_agent.agent.models import choose_provider, create_model
from company_agent.agent.policy import WEB_SEARCH, reason_to_ask
from company_agent.agent.toolbox import Toolbox, ToolboxFactory
from company_agent.application import mock_systems, open_store
from company_agent.identity import TokenIssuer
from company_agent.mock.people import DEMO_USERS, PEOPLE
from company_agent.servers import host
from company_agent.service import ChatService, Event
from company_agent.settings import Settings
from company_agent.web.app import build_web_app

app = typer.Typer(no_args_is_help=True, add_completion=False, help=__doc__)
console = Console()

As = Annotated[str, typer.Option("--as", help="Who asks: ana, marko, elena or viktor")]


@app.callback()
def setup() -> None:
    logging.basicConfig(level=logging.WARNING, format="%(levelname)s %(name)s: %(message)s")


@app.command()
def serve() -> None:
    """Start the mock systems and the web page."""
    settings = Settings()
    store = open_store(settings)
    label = f"{settings.model} through {choose_provider(settings)}"
    web = build_web_app(settings, create_model(settings), store, label)
    with mock_systems(settings, store) as started:
        base = f"http://{settings.host}:{settings.systems_port}"
        console.print(f"Systems: {base} ({'started' if started else 'already running'})")
        console.print(f"Model:   {label}")
        console.print(f"Open     http://{settings.host}:{settings.web_port}")
        uvicorn.run(web, host=settings.host, port=settings.web_port, log_level="warning")


@app.command()
def systems() -> None:
    """Start only the mock MCP servers, for example to connect another MCP client."""
    settings = Settings()
    for system in settings.systems():
        console.print(f"{system.label:<11} {system.url}")
    uvicorn.run(
        host.build_app(settings, open_store(settings)),
        host=settings.host,
        port=settings.systems_port,
        log_level="info",
    )


@app.command()
def ask(question: str, person: As = "ana") -> None:
    """Ask one question. Actions are approved here in the terminal."""
    settings = Settings()
    store = open_store(settings)
    email = _email(person)

    async def run() -> None:
        async with ChatService.open(settings, create_model(settings), store) as chat:
            thread = await chat.create_thread(email, question)
            actions = await _show(await chat.ask(email, thread.id, question))
            while actions:
                decisions = {action["id"]: _decide(action) for action in actions}
                actions = await _show(await chat.decide(email, thread.id, decisions))

    with mock_systems(settings, store):
        asyncio.run(run())


@app.command()
def tools(person: As = "ana") -> None:
    """List all tools and whether they need approval."""
    settings = Settings()

    async def load() -> Toolbox:
        factory = ToolboxFactory(
            settings.systems(),
            TokenIssuer(settings.signing_secret()),
            settings.tool_timeout_seconds,
        )
        return await factory.open(_email(person))

    with mock_systems(settings, open_store(settings)):
        toolbox = asyncio.run(load())
    table = Table("System", "Tool", "Reads only", "Asks first")
    for name, tool in toolbox.tools.items():
        asks = "yes" if reason_to_ask(toolbox, name, {}) else "no"
        if name == WEB_SEARCH and asks == "no":
            asks = "for internal names"
        table.add_row(tool.system.label, name, "yes" if tool.read_only else "no", asks)
    console.print(table)


@app.command()
def token(system: str, person: As = "ana") -> None:
    """Print a token for one system, valid for five minutes, to try a server by hand."""
    settings = Settings()
    typer.echo(TokenIssuer(settings.signing_secret()).for_system(_email(person), system))


@app.command()
def reset() -> None:
    """Create the mock data again with current dates. Demo changes in the systems are lost."""
    open_store(Settings()).reset()
    console.print("The mock data is new.")


def _email(text: str) -> str:
    for email in DEMO_USERS:
        if text.casefold() in (email, PEOPLE[email].first.casefold()):
            return email
    raise typer.BadParameter(f"Choose one of: {', '.join(PEOPLE[e].first for e in DEMO_USERS)}")


async def _show(events: AsyncIterator[Event]) -> list[dict[str, Any]]:
    """Print the events of a turn. Returns the actions that wait for a decision."""
    async for event in events:
        match event["type"]:
            case "tool_end":
                mark = "[green]ok[/]" if event["ok"] else "[red]not completed[/]"
                console.print(f"  {event['system']} {event['tool']} {mark}", highlight=False)
            case "approval":
                actions: list[dict[str, Any]] = event["actions"]
                return actions
            case "answer":
                console.print()
                console.print(Markdown(event["text"]))
                if event["sources"]:
                    console.print(f"\nSources: {', '.join(event['sources'])}", style="dim")
                for step in event["steps"]:
                    if document := step.get("document"):
                        path = Settings().data_dir / "mock" / "files" / document["id"]
                        console.print(
                            f"File: {document['filename']} (stored as {path})", style="dim"
                        )
            case "error":
                console.print(event["message"], style="red")
                raise typer.Exit(1)
    return []


def _decide(action: dict[str, Any]) -> dict[str, Any]:
    console.print(f"\n{action['system']}: {action['tool']}", style="bold yellow")
    console.print(action["reason"])
    console.print_json(json.dumps(action["arguments"], ensure_ascii=False))
    if typer.confirm("Approve?"):
        return {"approved": True, "reason": ""}
    return {"approved": False, "reason": typer.prompt("Reason", default="", show_default=False)}


if __name__ == "__main__":
    app()
