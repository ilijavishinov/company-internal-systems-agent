"""chat-interface: the page's API, with a real server and a scripted model."""

from __future__ import annotations

import json
from collections.abc import Iterator

import httpx2
import pytest
from langchain_core.messages import AIMessage

from company_agent.servers.host import running_in_background
from company_agent.web.app import build_web_app
from conftest import ANA, MARKO, ScriptedModel, Systems, calls, free_port

REPORT = (
    "documents_create_word",
    {"title": "Status", "body": "Fine", "sources": ["Jira"]},
)
NEW_ISSUE = ("jira_create_issue", {"project": "HEL", "title": "Cover for Marko"})


class Page:
    def __init__(self, base: str, model: ScriptedModel) -> None:
        self.base = base
        self.model = model

    def as_person(self, email: str) -> httpx2.Client:
        client = httpx2.Client(base_url=self.base, timeout=20)
        assert client.post("/api/person", json={"email": email}).status_code == 200
        return client


@pytest.fixture
def page(systems: Systems) -> Iterator[Page]:
    model = ScriptedModel(replies=[])
    port = free_port()
    app = build_web_app(systems.settings, model, systems.store, "scripted")
    with running_in_background(app, "127.0.0.1", port):
        yield Page(f"http://127.0.0.1:{port}", model)


def events(response: httpx2.Response) -> list[dict]:
    assert response.status_code == 200, response.text
    return [json.loads(line) for line in response.text.splitlines()]


def test_a_person_is_needed(page: Page) -> None:
    with httpx2.Client(base_url=page.base) as nobody:
        assert nobody.get("/").status_code == 200
        assert nobody.get("/api/people").json()["current"] is None
        assert nobody.get("/api/threads").status_code == 401
        assert nobody.post("/api/ask", json={"text": "x"}).status_code == 401
        assert nobody.post("/api/person", json={"email": "x@y"}).status_code == 400
        nobody.cookies.set("company_agent_session", "forged")
        assert nobody.get("/api/threads").status_code == 401


def test_status(page: Page) -> None:
    status = page.as_person(ANA).get("/api/status").json()
    assert len(status["systems"]) == 6 and all(s["available"] for s in status["systems"])


def test_mode_of_a_new_conversation(page: Page) -> None:
    ana = page.as_person(ANA)
    assert ana.get("/api/status").json()["mode"] == "single"
    assert ana.post("/api/ask", json={"text": "x", "mode": "swarm"}).status_code == 400
    assert ana.get("/api/threads").json()["threads"] == []
    page.model.replies = [AIMessage("Hello.")]
    [started, *_, answer] = events(ana.post("/api/ask", json={"text": "x", "mode": "team"}))
    assert ana.get(f"/api/threads/{started['id']}").json()["mode"] == "team"
    assert answer["usage"]["model_calls"] == 1


def test_document_and_privacy(page: Page) -> None:
    ana, marko = page.as_person(ANA), page.as_person(MARKO)
    page.model.replies = [calls(REPORT), AIMessage("The report is ready.")]
    received = events(ana.post("/api/ask", json={"text": "Report, please"}))
    assert received[0]["type"] == "thread"
    thread = received[0]["id"]
    document = received[-1]["steps"][0]["document"]

    download = ana.get(f"/api/documents/{document['id']}")
    assert download.content[:2] == b"PK"
    assert "Status.docx" in download.headers["content-disposition"]
    assert ana.get("/api/threads").json()["threads"][0]["title"] == "Report, please"

    # For someone else, both look exactly like something that does not exist.
    assert marko.get("/api/threads").json()["threads"] == []
    for path in (f"/api/threads/{thread}", f"/api/documents/{document['id']}"):
        foreign, missing = marko.get(path), marko.get(path[:-4] + "0000")
        assert (foreign.status_code, foreign.text) == (missing.status_code, missing.text)
        assert foreign.status_code == 404
    page.model.replies = [AIMessage("no")]
    assert marko.post("/api/ask", json={"text": "x", "thread_id": thread}).status_code == 404


def test_approval(page: Page) -> None:
    ana = page.as_person(ANA)
    page.model.replies = [calls(NEW_ISSUE), AIMessage("Created.")]
    received = events(ana.post("/api/ask", json={"text": "Create it"}))
    thread, action = received[0]["id"], received[-1]["actions"][0]
    url = f"/api/threads/{thread}/decisions"

    assert ana.post(url, json={"decisions": {}}).status_code == 409
    assert ana.post(url, json={"decisions": "all"}).status_code == 400
    assert ana.post("/api/ask", json={"text": "x", "thread_id": thread}).status_code == 409
    assert ana.get(f"/api/threads/{thread}").json()["waiting"][0]["id"] == action["id"]
    # Only a real true approves.
    received = events(ana.post(url, json={"decisions": {action["id"]: {"approved": "true"}}}))
    assert received[-1]["steps"][0]["ok"] is False


def test_requests_from_other_pages_are_refused(page: Page) -> None:
    ana = page.as_person(ANA)
    form = ana.post("/api/ask", content='{"text": "x"}', headers={"Content-Type": "text/plain"})
    assert form.status_code == 415
    assert ana.get("/", headers={"Host": "attacker.example"}).status_code == 400
    assert "default-src 'self'" in ana.get("/").headers["content-security-policy"]


def test_wrong_questions(page: Page) -> None:
    ana = page.as_person(ANA)
    assert ana.post("/api/ask", json={"text": "  "}).status_code == 400
    assert ana.post("/api/ask", json={"text": "x" * 8001}).status_code == 400
    assert ana.post("/api/ask", json=["x"]).status_code == 400
    assert ana.get("/api/threads").json()["threads"] == []
