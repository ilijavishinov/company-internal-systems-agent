"""The command line."""

from __future__ import annotations

import asyncio
import json
import logging
from collections.abc import AsyncIterator, Callable
from pathlib import Path
from typing import Annotated, Any

import typer
import uvicorn
from rich.console import Console
from rich.markdown import Markdown
from rich.table import Table

from company_agent.agent.models import create_model, create_specialist_model, model_label
from company_agent.agent.policy import WEB_SEARCH, reason_to_ask
from company_agent.agent.team import Team
from company_agent.agent.toolbox import Toolbox, ToolboxFactory
from company_agent.application import mock_systems, open_store
from company_agent.compare import MODES, QUESTIONS, Result, separate_systems
from company_agent.compare import compare as compare_modes
from company_agent.identity import TokenIssuer
from company_agent.mock.people import DEMO_USERS, PEOPLE
from company_agent.servers import host
from company_agent.service import ChatService, Event
from company_agent.settings import Mode, Settings
from company_agent.web.app import build_web_app

app = typer.Typer(no_args_is_help=True, add_completion=False, help=__doc__)
console = Console()

As = Annotated[str, typer.Option("--as", help="Who asks: ana, marko, elena or viktor")]
InMode = Annotated[
    Mode | None, typer.Option("--mode", help="team or single. Default: COMPANY_AGENT_MODE")
]


@app.callback()
def setup() -> None:
    # Refusals are normal here, and the page and the record show them.
    logging.getLogger("fastmcp").setLevel(logging.WARNING)
    logging.basicConfig(level=logging.WARNING, format="%(levelname)s %(name)s: %(message)s")


@app.command()
def serve(
    port: Annotated[
        int | None, typer.Option(help="Port of the page. 0 takes free ports for everything")
    ] = None,
) -> None:
    """Start the mock systems and the web page."""
    settings = Settings()
    if port == 0:
        settings.web_port = host.free_port(settings.host)
        settings.systems_port = host.free_port(settings.host)
    elif port is not None:
        settings.web_port = port
    store = open_store(settings)
    label = model_label(settings)
    web = build_web_app(
        settings, create_model(settings), store, label, create_specialist_model(settings)
    )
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
def ask(question: str, person: As = "ana", mode: InMode = None) -> None:
    """Ask one question. Actions are approved here in the terminal."""
    settings = Settings()
    store = open_store(settings)
    email = _email(person)

    async def run() -> None:
        async with ChatService.open(
            settings, create_model(settings), store, create_specialist_model(settings)
        ) as chat:
            thread = await chat.create_thread(email, question, mode)
            actions = await _show(await chat.ask(email, thread.id, question))
            while actions:
                decisions = {action["id"]: _decide(action) for action in actions}
                actions = await _show(await chat.decide(email, thread.id, decisions))

    with mock_systems(settings, store):
        asyncio.run(run())


@app.command()
def compare(
    runs: Annotated[int, typer.Option(min=1, help="How often to ask each question")] = 1,
    save: Annotated[Path | None, typer.Option(help="Write all answers to this file")] = None,
    yes: Annotated[bool, typer.Option("--yes", help="Start without asking")] = False,
) -> None:
    """Ask one agent and the team the same questions. Uses the real model."""
    settings = Settings()
    count = runs * len(QUESTIONS) * len(MODES)
    console.print(f"{count} answers: {len(QUESTIONS)} questions, {len(MODES)} modes, runs: {runs}.")
    console.print(f"Model: {model_label(settings)}")
    if not yes:
        typer.confirm("This uses your plan or your API credits. Start?", abort=True)
    results: list[Result] = []

    async def run() -> None:
        with separate_systems(settings) as (own, store):
            models = create_model(own), create_specialist_model(own)
            async for result in compare_modes(own, *models, store, runs):
                results.append(result)
                missing = ", ".join(result.missing) or "nothing"
                console.print(
                    f"  {result.mode:<6} {result.seconds:4.0f} s  missing: {missing}  "
                    f"({result.question.text[:40]}...)",
                    highlight=False,
                )

    asyncio.run(run())
    table = Table("", *MODES)
    grouped = [[r for r in results if r.mode == mode] for mode in MODES]

    def row(name: str, value: Callable[[list[Result]], str]) -> None:
        table.add_row(name, *(value(group) for group in grouped))

    def mean(group: list[Result], key: Callable[[Result], float]) -> float:
        return sum(map(key, group)) / len(group)

    expected = runs * sum(len(question.facts) for question in QUESTIONS)
    row("Facts found", lambda g: f"{expected - sum(len(r.missing) for r in g)} of {expected}")
    row("Seconds per answer", lambda g: f"{mean(g, lambda r: r.seconds):.0f}")
    row("Model calls", lambda g: f"{mean(g, lambda r: r.usage['model_calls']):.1f}")
    row("Failed lookups", lambda g: f"{mean(g, lambda r: r.failed_calls):.1f}")
    row("Tokens read", lambda g: f"{mean(g, lambda r: r.usage['input_tokens']):,.0f}")
    row("Tokens written", lambda g: f"{mean(g, lambda r: r.usage['output_tokens']):,.0f}")
    if any(result.usage["cost_usd"] for result in results):
        row("At API prices, USD", lambda g: f"{mean(g, lambda r: r.usage['cost_usd']):.3f}")
    console.print(table)
    console.print(f"Averages per answer. Each question was asked {runs}x per mode.", style="dim")
    if save:
        parts = [f"## {r.question.text}\n\n**{r.mode}**\n\n{r.text}\n" for r in results]
        save.write_text("\n".join(parts))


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
    owners = {
        name: member.label
        for member in Team.load(settings.team_file).specialists
        for name in member.toolbox(toolbox).tools
    }
    table = Table("System", "Tool", "Reads only", "Asks first", "Team member")
    for name, tool in toolbox.tools.items():
        asks = "yes" if reason_to_ask(toolbox, name, {}) else "no"
        if name == WEB_SEARCH and asks == "no":
            asks = "for internal names"
        reads = "yes" if tool.read_only else "no"
        table.add_row(tool.system.label, name, reads, asks, owners.get(name, "Coordinator"))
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
            case "tool_start" if event.get("specialist"):
                task = event["arguments"].get("task", "")
                console.print(
                    f"  {event['system']} gets a task: {task}", style="cyan", markup=False
                )
            case "tool_end":
                mark = "[green]ok[/]" if event["ok"] else "[red]not completed[/]"
                done = "report" if event.get("specialist") else event["tool"]
                who = f"{event['agent']} > " if event["agent"] else ""
                console.print(f"  {who}{event['system']} {done} {mark}", highlight=False)
            case "approval":
                actions: list[dict[str, Any]] = event["actions"]
                return actions
            case "answer":
                console.print()
                console.print(Markdown(event["text"]))
                if event["sources"]:
                    console.print(f"\nSources: {', '.join(event['sources'])}", style="dim")
                usage = event["usage"]
                console.print(
                    f"{usage['model_calls']} model calls, {usage['input_tokens']:,} tokens read, "
                    f"{usage['output_tokens']:,} written",
                    style="dim",
                )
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
