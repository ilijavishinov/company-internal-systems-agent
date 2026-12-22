"""The page in a real browser, with a scripted model. Run with `uv run pytest -m browser`."""

from __future__ import annotations

import asyncio
import os
from collections.abc import Awaitable, Callable, Iterator
from pathlib import Path

import pytest
from langchain_core.messages import AIMessage
from playwright.sync_api import Browser, Page, expect, sync_playwright

from company_agent.servers.host import running_in_background
from company_agent.web.app import build_web_app
from conftest import ScriptedModel, ScriptedTeam, Systems, calls, free_port

pytestmark = pytest.mark.browser

ANSWER = """**Helios** is most at risk. See [Jira](https://jira.example/HEL-8).

| Project | Done | Hours used |
|---|---|---|
| Helios | 55% | 93% |
| Orion | 64% | 58% |

1. Send the notice today
   - by email
2. Name a cover for Marko

<img src=x onerror="document.title='attacked'"> ![x](https://evil.example/x.png)
[click](javascript:alert(1))
"""
REPORT = ("documents_create_word", {"title": "Helios status", "body": "Fine", "sources": ["Jira"]})
SCREENSHOTS = os.environ.get("SCREENSHOTS")


@pytest.fixture(scope="module")
def browser() -> Iterator[Browser]:
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(channel="chrome")
        yield browser
        browser.close()


@pytest.fixture(params=["light", "dark"])
def opened(systems: Systems, browser: Browser, request: pytest.FixtureRequest) -> Iterator:
    model = ScriptedModel(replies=[])
    port = free_port()
    app = build_web_app(systems.settings, model, systems.store, "scripted")
    with running_in_background(app, "127.0.0.1", port):
        page = browser.new_page(color_scheme=request.param, viewport={"width": 1200, "height": 850})
        problems: list[str] = []
        outside: list[str] = []
        page.on("pageerror", lambda error: problems.append(str(error)))
        page.on("console", lambda m: problems.append(m.text) if m.type == "error" else None)
        page.on(
            "request",
            lambda r: None if f"127.0.0.1:{port}" in r.url else outside.append(r.url),
        )
        page.goto(f"http://127.0.0.1:{port}")
        expect(page.locator("#systems li")).to_have_count(6)
        yield page, model, request.param
        assert problems == []
        assert outside == []
        page.close()


def picture(page: Page, name: str) -> None:
    if SCREENSHOTS:
        page.screenshot(path=Path(SCREENSHOTS) / f"{name}.png")


def test_a_demo_from_question_to_approval(opened: tuple, systems: Systems) -> None:
    page, model, scheme = opened
    picture(page, f"start-{scheme}")
    budget = ("tma_get_budget", {"project": "HEL"})
    salary = ("bamboohr_get_compensation", {"employee": "Marko Nikolov"})
    model.replies = [calls(budget, salary), calls(REPORT, ids="second"), AIMessage(ANSWER)]
    page.get_by_text("Which of our projects is most at risk").click()

    expect(page.locator(".sources")).to_have_text("Sources: TMA")
    expect(page.locator(".steps li")).to_have_count(3)
    expect(page.locator(".steps li.failed")).to_contain_text("do not have permission")
    expect(page.locator(".answer table tbody tr")).to_have_count(2)
    expect(page.locator(".answer ol > li")).to_have_count(2)
    # Unsafe content stays text.
    expect(page.locator(".answer")).to_contain_text("<img src=x")
    assert page.locator(".answer img").count() == 0
    assert page.locator(".answer a").evaluate_all("links => links.map(a => a.href)") == [
        "https://jira.example/HEL-8",
        "https://evil.example/x.png",  # the image became a link, so nothing was loaded
    ]
    assert page.title() == "Company assistant"
    with page.expect_download() as download:
        page.locator(".document").click()
    assert download.value.suggested_filename == "Helios status.docx"
    picture(page, f"answer-{scheme}")

    issue = ("jira_create_issue", {"project": "HEL", "title": "Cover for Marko"})
    hours = ("tma_log_hours", {"project": "HEL", "date": "2026-05-12", "hours": 2})
    model.replies = [
        calls(issue, hours, ids="third"),
        AIMessage("Created HEL-14. No hours were logged."),
    ]
    page.locator("#text").fill("Create an issue for the cover and log 2 hours")
    page.keyboard.press("Enter")
    expect(page.locator("#conversation .approval")).to_have_count(2)
    expect(page.locator("#send")).to_be_disabled()
    picture(page, f"approval-{scheme}")

    # A reload in the middle keeps the waiting actions.
    page.reload()
    page.locator("#threads button").first.click()
    expect(page.locator("#conversation .approval")).to_have_count(2)
    page.locator("#conversation .approval").nth(0).get_by_role("button", name="Approve").click()
    page.locator("#conversation .approval").nth(1).get_by_role("textbox").fill("already logged")
    page.locator("#conversation .approval").nth(1).get_by_role("button", name="Reject").click()
    expect(page.locator(".answer").last).to_contain_text("Created HEL-14")
    expect(page.locator(".steps").last).to_contain_text("already logged")
    assert systems.store.read("jira")["issues"][-1]["title"] == "Cover for Marko"

    # Another person starts with an empty list.
    page.locator("#person").select_option(label="Marko Nikolov")
    expect(page.locator("#threads button")).to_have_count(0)


def test_narrow_screen(opened: tuple) -> None:
    page, model, scheme = opened
    page.set_viewport_size({"width": 390, "height": 780})
    model.replies = [AIMessage(ANSWER)]
    page.locator("#text").fill("x")
    page.locator("#send").click()
    expect(page.locator(".answer table")).to_be_visible()
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    picture(page, f"narrow-{scheme}")


def test_a_team_at_work(systems: Systems, browser: Browser) -> None:
    def search(query: str, ids: str) -> AIMessage:
        return calls(("web_search", {"query": query}), ids=ids)

    away = ("bamboohr_whos_out", {"start_date": "2026-05-18", "end_date": "2026-05-22"})
    urgent = ("jira_search_issues", {"project": "HEL", "overdue_only": True})
    model = ScriptedTeam(
        replies={
            "coordinator": [
                calls(
                    ("ask_people", {"task": "Who is away from 18 to 22 May 2026?"}),
                    ("ask_projects", {"task": "Which issues of Helios (HEL) are overdue?"}),
                    ("ask_web", {"task": "Recent news about Nordlys Grid."}),
                ),
                AIMessage(ANSWER),
            ],
            "people": [calls(away, ids="a"), AIMessage("**Marko** is away all week.")],
            "projects": [calls(urgent, ids="b"), AIMessage("HEL-8 is overdue.")],
            "web": [search("Nordlys Grid news", "c"), AIMessage("Nothing recent.")],
        }
    )
    settings = systems.settings.model_copy(update={"mode": "team"})
    port = free_port()
    app = build_web_app(settings, model, systems.store, "scripted")
    with running_in_background(app, "127.0.0.1", port):
        page = browser.new_page(viewport={"width": 1200, "height": 1000})
        problems: list[str] = []
        page.on("pageerror", lambda error: problems.append(str(error)))
        page.goto(f"http://127.0.0.1:{port}")
        expect(page.locator("#mode")).to_have_value("team")
        page.locator("#text").fill("Who is away, what is urgent, any news?")
        page.keyboard.press("Enter")
        expect(page.locator("#conversation .approval")).to_contain_text("For the Web specialist")
        expect(page.locator(".task")).to_have_count(3)
        expect(page.locator(".task").last).to_contain_text("waits for your decision")
        expect(page.locator("#mode")).to_be_disabled()
        picture(page, "team-approval")

        # The panel shows that the web specialist waits, and the others are finished.
        observe = page.locator("#observe")
        expect(observe.locator(".node.waiting")).to_have_text(["You", "Web1 call"])
        expect(observe.locator(".node.used", has_text="People")).to_contain_text("2 calls")
        page.wait_for_timeout(2500)
        page.get_by_role("button", name="Approve", exact=True).click()
        expect(page.locator("#conversation .answer table")).to_be_visible()

        def check() -> None:
            page.locator(".step-box").evaluate("box => box.open = true")
            for name, inner in (("People", "whos out"), ("Projects", "search issues")):
                task = page.locator(".task", has_text=f"{name} specialist")
                expect(task.locator(".steps > li")).to_have_count(1)
                expect(task.locator(".steps > li.ok")).to_contain_text(inner)
            expect(page.locator(".turn")).to_contain_text("8 model calls")

        check()
        page.locator(".task").first.get_by_text("Report", exact=True).click()
        expect(page.locator(".report strong").first).to_have_text("Marko")
        picture(page, "team-answer")
        # The same after opening it again. A new conversation can use the other mode.
        page.locator("#new").click()
        page.locator("#mode").select_option("single")
        page.locator("#threads button").first.click()
        expect(page.locator("#mode")).to_have_value("team")
        check()
        page.locator("#new").click()
        expect(page.locator("#mode")).to_have_value("single")
        assert problems == []
        page.close()


def test_observing_a_team(systems: Systems, browser: Browser) -> None:
    """Live, in a replay, and the content of single steps."""

    def after(seconds: float, reply: AIMessage) -> Callable[[], Awaitable[AIMessage]]:
        async def wait() -> AIMessage:
            await asyncio.sleep(seconds)
            return reply

        return wait

    away = ("bamboohr_whos_out", {"start_date": "2026-05-18", "end_date": "2026-05-22"})
    salary = ("bamboohr_get_compensation", {"employee": "Viktor Stojanov"})
    urgent = ("jira_search_issues", {"project": "HEL", "overdue_only": True})
    model = ScriptedTeam(
        replies={
            "coordinator": [
                after(
                    0.6,
                    calls(
                        ("ask_people", {"task": "Who is away from 18 to 22 May 2026?"}),
                        ("ask_projects", {"task": "Which issues of Helios are overdue?"}),
                    ),
                ),
                after(0.8, AIMessage(ANSWER)),
            ],
            "people": [
                after(1.0, calls(away, salary, away, away, away, ids="a")),
                after(0.5, AIMessage("**Marko** is away.")),
            ],
            "projects": [
                after(1.6, calls(urgent, ids="b")),
                after(0.7, AIMessage("HEL-8 is overdue.")),
            ],
        }
    )
    settings = systems.settings.model_copy(update={"mode": "team"})
    port = free_port()
    app = build_web_app(settings, model, systems.store, "scripted")
    with running_in_background(app, "127.0.0.1", port):
        for scheme in ("light", "dark"):
            page = browser.new_page(color_scheme=scheme, viewport={"width": 1440, "height": 900})
            problems: list[str] = []
            page.on("pageerror", lambda error, found=problems: found.append(str(error)))
            page.goto(f"http://127.0.0.1:{port}")
            observe = page.locator("#observe")
            expect(observe.locator(".node")).to_have_count(12)
            active = observe.locator(".node.agent.active > text:first-of-type")
            if scheme == "light":
                page.locator("#text").fill("Who is away, and what is urgent?")
                page.keyboard.press("Enter")
                expect(active).to_have_text(["Coordinator"])
                expect(active).to_have_text(["People", "Projects"])
                picture(page, "observe-live")
            else:
                page.locator("#threads button").first.click()
            expect(page.locator("#conversation .answer table")).to_be_visible()
            expect(active).to_have_count(0)
            # Root, two specialists, six model calls, one tool call, and five others in one line.
            expect(observe.locator(".row")).to_have_count(11)
            group = observe.get_by_role("button", name="5 tool calls 1 failed")
            group.click()
            expect(observe.locator(".row")).to_have_count(16)
            expect(observe.locator(".row", has_text="get compensation")).to_contain_text("failed")
            picture(page, f"observe-done-{scheme}")
            group.click()

            # The slider goes back in time: in the middle both specialists were at work.
            slider = observe.get_by_role("slider")
            slider.evaluate("s => { s.value = 330; s.dispatchEvent(new Event('input')); }")
            expect(active).to_have_text(["People", "Projects"])
            picture(page, f"observe-replay-{scheme}")
            observe.get_by_role("button", name="Replay").click()
            expect(active).to_have_text(["Coordinator"], timeout=12_000)
            observe.get_by_role("button", name="Stop").click()

            # What did the specialist know? Only its instructions and its task.
            observe.locator(".row.of-model").nth(1).locator(".row-open").click()
            expect(observe.locator(".detail .message summary")).to_contain_text(
                ["Instructions", "Request", "Tools it could use: ", "Reply of the model"]
            )
            expect(observe.locator(".detail")).to_contain_text("Who is away from 18 to 22 May")
            expect(observe.locator(".detail")).not_to_contain_text("what is urgent")
            picture(page, f"observe-detail-{scheme}")
            observe.get_by_role("button", name="Back to the timeline").click()
            observe.get_by_role("button", name="Hide the steps of People").click()
            expect(observe.locator(".row")).to_have_count(8)
            observe.get_by_role("button", name="Show the steps of People").click()

            observe.get_by_role("button", name="Close").click()
            expect(observe).to_be_hidden()
            page.reload()
            expect(page.locator("#observe-open")).to_be_visible()
            page.locator("#threads button").first.click()
            page.get_by_role("button", name="Observe this answer").click()
            expect(observe.locator(".row")).to_have_count(11)
            assert problems == []
            page.close()
