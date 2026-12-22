"""Web search. Only searches: there is deliberately no tool that opens an address."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

import httpx2
from fastmcp import FastMCP
from fastmcp.exceptions import ToolError

from company_agent.servers.common import READ, Refusal, ServerContext, current_person, new_server

type SearchResult = dict[str, str]
type SearchProvider = Callable[[str, int], list[SearchResult]]

TIMEOUT_SECONDS = 15


def duckduckgo(query: str, limit: int) -> list[SearchResult]:
    """Needs no key. Reads public result pages, so it can be slow or blocked."""
    from ddgs import DDGS

    rows = DDGS(timeout=TIMEOUT_SECONDS).text(query, max_results=limit)
    return [{"title": r["title"], "url": r["href"], "excerpt": r["body"]} for r in rows]


def tavily(api_key: str) -> SearchProvider:
    """A paid search service with a stable API."""

    def search(query: str, limit: int) -> list[SearchResult]:
        response = httpx2.post(
            "https://api.tavily.com/search",
            headers={"Authorization": f"Bearer {api_key}"},
            json={"query": query, "max_results": limit},
            timeout=TIMEOUT_SECONDS,
        )
        response.raise_for_status()
        rows = response.json()["results"]
        return [{"title": r["title"], "url": r["url"], "excerpt": r["content"]} for r in rows]

    return search


def create(context: ServerContext, provider: SearchProvider) -> FastMCP:
    server = new_server("web", "Web search", context)

    @server.tool(annotations=READ)
    def web_search(query: str, max_results: int = 6) -> dict[str, Any]:
        """Search the public web. Returns titles, addresses and excerpts.

        The query is sent to an outside service. Do not put names of clients, projects or
        colleagues, or any internal facts, into it unless the question cannot be answered without.
        """
        current_person()
        if not query.strip():
            raise Refusal("query must not be empty.")
        try:
            results = provider(query, min(max(max_results, 1), 10))
        except Exception as error:
            raise ToolError(f"The web search failed ({type(error).__name__}).") from error
        return {"query": query, "results": results}

    return server
