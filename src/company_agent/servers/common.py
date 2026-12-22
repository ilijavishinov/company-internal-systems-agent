"""What all mock servers share: who is asking, and how tools describe themselves."""

from __future__ import annotations

import logging
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date

from fastmcp import FastMCP
from fastmcp.exceptions import ToolError
from fastmcp.server.auth.providers.jwt import JWTVerifier
from fastmcp.server.dependencies import get_access_token
from mcp.types import ToolAnnotations

from company_agent.identity import ALGORITHM, ISSUER
from company_agent.mock.people import PEOPLE, Person
from company_agent.mock.store import MockStore

READ = ToolAnnotations(read_only_hint=True)
WRITE = ToolAnnotations(read_only_hint=False, destructive_hint=False, idempotent_hint=False)

MAX_RESULTS = 50


class Refusal(ToolError):
    """A normal "no", such as missing permission or a wrong date. The caller sees the message."""

    def __init__(self, message: str) -> None:
        super().__init__(message, log_level=logging.INFO)


@dataclass(frozen=True, slots=True)
class ServerContext:
    """What a mock server needs from outside."""

    store: MockStore
    secret: str

    def today(self) -> date:
        return self.store.today()


def new_server(name: str, label: str, context: ServerContext) -> FastMCP:
    """A server that only accepts tokens issued for itself."""
    verifier = JWTVerifier(
        public_key=context.secret, algorithm=ALGORITHM, issuer=ISSUER, audience=name
    )
    return FastMCP(label, auth=verifier, mask_error_details=True)


def current_person() -> Person:
    """The person who asks. Comes from the token and never from a tool argument."""
    token = get_access_token()
    person = PEOPLE.get(str(token.claims.get("sub"))) if token else None
    if person is None:
        raise Refusal("This account does not exist in the company.")
    return person


def may_read(person: Person, readers: Iterable[str]) -> bool:
    """Readers are email addresses, roles such as `role:hr`, or `all`."""
    return bool({"all", person.email, f"role:{person.role}"} & set(readers))


def find_person(text: str) -> Person:
    """A person by email address or by full name."""
    wanted = text.strip().casefold()
    for person in PEOPLE.values():
        if wanted in (person.email, person.name.casefold()):
            return person
    raise Refusal(f"There is no employee '{text}'. Use the search to find the email address.")


def parse_day(text: str, field: str) -> date:
    try:
        return date.fromisoformat(text)
    except ValueError:
        raise Refusal(f"{field} must be a date like 2026-05-31, not '{text}'.") from None


def parse_period(start: str, end: str) -> tuple[date, date]:
    first, last = parse_day(start, "start_date"), parse_day(end, "end_date")
    if last < first:
        raise Refusal("end_date is before start_date.")
    return first, last


def one_of(value: str, allowed: list[str], field: str) -> str:
    """The allowed value that matches, ignoring upper and lower case."""
    for option in allowed:
        if option.casefold() == value.strip().casefold():
            return option
    raise Refusal(f"{field} must be one of: {', '.join(allowed)}.")
