"""The web page and its small API."""

from __future__ import annotations

import json
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any, get_args

from langchain_core.language_models import BaseChatModel
from starlette.applications import Starlette
from starlette.datastructures import MutableHeaders
from starlette.exceptions import HTTPException
from starlette.middleware import Middleware
from starlette.middleware.trustedhost import TrustedHostMiddleware
from starlette.requests import Request
from starlette.responses import FileResponse, JSONResponse, Response, StreamingResponse
from starlette.routing import Mount, Route
from starlette.staticfiles import StaticFiles
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from company_agent.agent.team import Team
from company_agent.agent.toolbox import Toolbox
from company_agent.identity import SESSION_SECONDS, TokenIssuer
from company_agent.mock.people import COMPANY, DEMO_USERS, PEOPLE
from company_agent.mock.store import MockStore
from company_agent.service import ChatService, Conflict, Event, NotFound
from company_agent.settings import Mode, Settings

PAGES = Path(__file__).parent / "pages"
SESSION_COOKIE = "company_agent_session"
MAX_QUESTION = 8_000
SECURITY_HEADERS = {
    # No inline scripts and no outside images, so text from a model or a file cannot load anything.
    "Content-Security-Policy": "default-src 'self'; frame-ancestors 'none'; base-uri 'none'",
    "X-Content-Type-Options": "nosniff",
    "Referrer-Policy": "no-referrer",
}


def build_web_app(
    settings: Settings,
    model: BaseChatModel,
    store: MockStore,
    model_label: str,
    specialist_model: BaseChatModel | None = None,
) -> Starlette:
    tokens = TokenIssuer(settings.signing_secret())
    team = Team.load(settings.team_file)

    def service(request: Request) -> ChatService:
        chat: ChatService = request.app.state.service
        return chat

    def person(request: Request) -> str:
        email = tokens.read_session(request.cookies.get(SESSION_COOKIE, ""))
        if email not in DEMO_USERS:
            raise HTTPException(401, "Choose a person first.")
        return email

    async def page(_: Request) -> Response:
        return FileResponse(PAGES / "index.html")

    async def people(request: Request) -> Response:
        current = tokens.read_session(request.cookies.get(SESSION_COOKIE, ""))
        rows = [
            {
                "email": email,
                "name": PEOPLE[email].name,
                "title": PEOPLE[email].title,
                "about": about,
            }
            for email, about in DEMO_USERS.items()
        ]
        return JSONResponse(
            {
                "company": COMPANY,
                "people": rows,
                "current": current if current in DEMO_USERS else None,
            }
        )

    async def choose_person(request: Request) -> Response:
        email = (await _body(request)).get("email")
        if email not in DEMO_USERS:
            raise HTTPException(400, "This person is not part of the demo.")
        response = JSONResponse({"email": email})
        response.set_cookie(
            SESSION_COOKIE,
            tokens.for_session(email),
            max_age=SESSION_SECONDS,
            httponly=True,
            samesite="strict",
        )
        return response

    async def status(request: Request) -> Response:
        toolbox = await service(request).toolbox(person(request))
        found = {tool.system.name for tool in toolbox.tools.values()}
        return JSONResponse(
            {
                "model": model_label,
                "mode": settings.mode,
                "systems": [
                    {"label": system.label, "available": system.name in found}
                    for system in settings.systems()
                ],
                "agents": _who_uses_what(team, toolbox),
                "data_age_days": store.age_in_days(),
            }
        )

    async def list_threads(request: Request) -> Response:
        threads = await service(request).threads(person(request))
        return JSONResponse({"threads": [{"id": t.id, "title": t.title} for t in threads]})

    async def show_thread(request: Request) -> Response:
        history = await service(request).history(person(request), request.path_params["thread_id"])
        return JSONResponse(history)

    async def show_trace(request: Request) -> Response:
        steps = await service(request).trace(person(request), request.path_params["thread_id"])
        return JSONResponse({"steps": steps})

    async def show_step(request: Request) -> Response:
        turn = request.path_params["turn"]
        step_id = request.query_params.get("id", "")
        content = await service(request).step(
            person(request), request.path_params["thread_id"], turn, step_id
        )
        return JSONResponse(content)

    async def ask(request: Request) -> Response:
        email = person(request)
        body = await _body(request)
        text = str(body.get("text", "")).strip()
        if not text or len(text) > MAX_QUESTION:
            raise HTTPException(400, f"A question needs 1 to {MAX_QUESTION} characters.")
        chat = service(request)
        thread_id = body.get("thread_id")
        first: list[Event] = []
        if thread_id is None:
            mode = body.get("mode", settings.mode)
            if mode not in get_args(Mode):
                raise HTTPException(400, "The mode is 'team' or 'single'.")
            thread = await chat.create_thread(email, text, mode)
            thread_id = thread.id
            first.append({"type": "thread", "id": thread.id, "title": thread.title})
        return _event_stream(first, await chat.ask(email, str(thread_id), text))

    async def decide(request: Request) -> Response:
        email = person(request)
        given = (await _body(request)).get("decisions")
        if not isinstance(given, dict) or not all(isinstance(v, dict) for v in given.values()):
            raise HTTPException(400, "decisions must be an object.")
        decisions = {
            call_id: {
                "approved": decision.get("approved") is True,
                "reason": str(decision.get("reason", ""))[:500],
            }
            for call_id, decision in given.items()
        }
        events = await service(request).decide(email, request.path_params["thread_id"], decisions)
        return _event_stream([], events)

    async def download(request: Request) -> Response:
        email = person(request)
        document_id = request.path_params["document_id"]
        document = store.read("documents")["documents"].get(document_id)
        if document is None or document["owner"] != email:
            raise NotFound
        return FileResponse(
            store.files_folder / document_id,
            filename=document["filename"],
            media_type="application/octet-stream",
        )

    @asynccontextmanager
    async def lifespan(app: Starlette) -> AsyncIterator[None]:
        async with ChatService.open(settings, model, store, specialist_model) as chat:
            app.state.service = chat
            yield

    return Starlette(
        routes=[
            Route("/", page),
            Route("/api/people", people),
            Route("/api/person", choose_person, methods=["POST"]),
            Route("/api/status", status),
            Route("/api/threads", list_threads),
            Route("/api/threads/{thread_id}", show_thread),
            Route("/api/threads/{thread_id}/trace", show_trace),
            Route("/api/threads/{thread_id}/trace/{turn:int}", show_step),
            Route("/api/ask", ask, methods=["POST"]),
            Route("/api/threads/{thread_id}/decisions", decide, methods=["POST"]),
            Route("/api/documents/{document_id}", download),
            Mount("/static", StaticFiles(directory=PAGES)),
        ],
        # A page from another site cannot reach the demo through a name that points to this machine.
        middleware=[
            Middleware(
                TrustedHostMiddleware, allowed_hosts=["127.0.0.1", "localhost", settings.host]
            ),
            Middleware(SecurityHeaders),
        ],
        exception_handlers={
            NotFound: _problem(404, "This does not exist."),
            Conflict: _problem(409, None),
            HTTPException: _http_problem,
        },
        lifespan=lifespan,
    )


class SecurityHeaders:
    """Adds the headers without touching the body, so that streamed answers stay streamed."""

    def __init__(self, app: ASGIApp) -> None:
        self._app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        async def send_with_headers(message: Message) -> None:
            if message["type"] == "http.response.start":
                MutableHeaders(scope=message).update(SECURITY_HEADERS)
            await send(message)

        await self._app(scope, receive, send_with_headers)


def _who_uses_what(team: Team, toolbox: Toolbox) -> dict[str, list[dict[str, Any]]]:
    """For the map: the agents of each mode with their systems. The first talks to the person."""

    def entry(name: str, box: Toolbox) -> dict[str, Any]:
        systems = dict.fromkeys(tool.system.label for tool in box.tools.values())
        return {"name": name, "systems": list(systems)}

    return {
        "single": [entry("Assistant", toolbox)],
        "team": [
            entry("Coordinator", team.coordinator_toolbox(toolbox)),
            *(entry(member.label, member.toolbox(toolbox)) for member in team.specialists),
        ],
    }


async def _body(request: Request) -> dict[str, Any]:
    if not request.headers.get("content-type", "").startswith("application/json"):
        raise HTTPException(415, "Send JSON.")
    try:
        body = await request.json()
    except json.JSONDecodeError:
        body = None
    if not isinstance(body, dict):
        raise HTTPException(400, "Send a JSON object.")
    return body


def _event_stream(first: list[Event], events: AsyncIterator[Event]) -> Response:
    async def lines() -> AsyncIterator[str]:
        for event in first:
            yield json.dumps(event, ensure_ascii=False) + "\n"
        async for event in events:
            yield json.dumps(event, ensure_ascii=False) + "\n"

    return StreamingResponse(lines(), media_type="application/x-ndjson")


def _problem(status: int, message: str | None) -> Any:
    async def respond(_: Request, error: Exception) -> Response:
        return JSONResponse({"error": message or str(error)}, status_code=status)

    return respond


async def _http_problem(_: Request, error: Exception) -> Response:
    assert isinstance(error, HTTPException)
    return JSONResponse({"error": error.detail}, status_code=error.status_code)
