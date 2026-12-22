"""Runs all mock servers in one process, each under its own address."""

from __future__ import annotations

import contextlib
import socket
import threading
import time
from collections.abc import AsyncIterator, Iterator

import uvicorn
from starlette.applications import Starlette
from starlette.routing import Mount

from company_agent.mock.store import MockStore
from company_agent.servers import bamboohr, documents, jira, onedrive, tma, web
from company_agent.servers.common import ServerContext
from company_agent.settings import Settings


def build_app(
    settings: Settings, store: MockStore, search: web.SearchProvider | None = None
) -> Starlette:
    """One web application with a path per system, for example /jira/mcp."""
    context = ServerContext(store=store, secret=settings.signing_secret())
    if search is None:
        search = web.tavily(settings.tavily_api_key) if settings.tavily_api_key else web.duckduckgo
    servers = {
        "bamboohr": bamboohr.create(context),
        "jira": jira.create(context),
        "onedrive": onedrive.create(context),
        "tma": tma.create(context),
        "web": web.create(context, search),
        "documents": documents.create(context),
    }
    apps = {name: server.http_app(stateless_http=True) for name, server in servers.items()}

    @contextlib.asynccontextmanager
    async def lifespan(_: Starlette) -> AsyncIterator[None]:
        async with contextlib.AsyncExitStack() as stack:
            for app in apps.values():
                await stack.enter_async_context(app.router.lifespan_context(app))
            yield

    return Starlette(
        routes=[Mount(f"/{name}", app=app) for name, app in apps.items()], lifespan=lifespan
    )


def free_port(host: str) -> int:
    with socket.socket() as probe:
        probe.bind((host, 0))
        port: int = probe.getsockname()[1]
        return port


def is_running(host: str, port: int) -> bool:
    with contextlib.suppress(OSError), socket.create_connection((host, port), timeout=0.5):
        return True
    return False


@contextlib.contextmanager
def running_in_background(app: Starlette, host: str, port: int) -> Iterator[None]:
    """Serve the app from another thread until the block ends."""
    server = uvicorn.Server(uvicorn.Config(app, host=host, port=port, log_level="warning"))
    thread = threading.Thread(target=server.run, name="mock-systems", daemon=True)
    thread.start()
    try:
        deadline = time.monotonic() + 20
        while not server.started:
            if not thread.is_alive() or time.monotonic() > deadline:
                raise RuntimeError(f"The mock systems did not start on {host}:{port}.")
            time.sleep(0.05)
        yield
    finally:
        server.should_exit = True
        thread.join(timeout=5)
