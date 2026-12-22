"""web-search: which queries may leave the company without asking."""

from __future__ import annotations

import pytest
from langchain_core.messages import AIMessage

from company_agent.agent.names import InternalNames
from company_agent.agent.policy import reason_to_ask
from company_agent.agent.toolbox import Toolbox
from conftest import ANA, MARKO, Refused, ScriptedModel, Systems, calls, collect

NAMES = InternalNames(
    clients=["Nordlys Grid", "Tesserix Bank"],
    projects=["Helios"],
    people=["Marko Nikolov", "Jana Ristova"],
)


@pytest.mark.parametrize(
    ("query", "found"),
    [
        ("latest news Nordlys Grid", ["Nordlys Grid"]),
        ("NORDLYS energy company", ["Nordlys Grid"]),
        ("nordlys-grid revenue", ["Nordlys Grid"]),
        ("вести за Нордлис Грид", ["Nordlys Grid"]),
        ("Тесерикс банка", ["Tesserix Bank"]),
        ("helios payment portal", ["Helios"]),
        ("проект Хелиос", ["Helios"]),
        ("Nikolov Marko linkedin", ["Marko Nikolov"]),
        ("Јана Ристова и Марко Николов", ["Marko Nikolov", "Jana Ristova"]),
        ("GDPR rules for energy companies", []),
        ("grid operators in Norway", []),
        ("Marko Polo", []),
        ("heliosphere", []),
        ("", []),
    ],
)
def test_names_are_found_in_both_scripts(query: str, found: list[str]) -> None:
    assert NAMES.find(query) == found


async def test_a_public_query_runs_at_once(systems: Systems) -> None:
    model = ScriptedModel(
        replies=[calls(("web_search", {"query": "GDPR retention rules"})), AIMessage("See ...")]
    )
    async with systems.chat(model) as chat:
        thread = await chat.create_thread(ANA, "x")
        events = await collect(await chat.ask(ANA, thread.id, "x"))
    assert events[-1]["sources"] == ["Web search"]
    assert systems.search.queries == ["GDPR retention rules"]


async def test_a_query_with_a_client_waits(systems: Systems) -> None:
    query = "Nordlys Grid news"
    model = ScriptedModel(replies=[calls(("web_search", {"query": query})), AIMessage("None.")])
    async with systems.chat(model) as chat:
        thread = await chat.create_thread(MARKO, "x")
        events = await collect(await chat.ask(MARKO, thread.id, "x"))
        [action] = events[-1]["actions"]
        assert "Nordlys Grid" in action["reason"] and action["arguments"]["query"] == query
        assert systems.search.queries == []
        await collect(await chat.decide(MARKO, thread.id, {action["id"]: {"approved": True}}))
    assert systems.search.queries == [query]


async def test_without_the_names_every_query_asks(systems: Systems) -> None:
    toolbox = await systems.toolbox(ANA)
    blind = Toolbox(toolbox.tools, names=None)
    assert reason_to_ask(toolbox, "web_search", {"query": "weather"}) is None
    assert "could not be checked" in str(reason_to_ask(blind, "web_search", {"query": "weather"}))


async def test_a_failed_search_says_so(systems: Systems) -> None:
    systems.search.fails = True
    with pytest.raises(Refused, match="failed"):
        await systems.call(ANA, "web_search", query="weather")


async def test_no_tool_opens_an_address(systems: Systems) -> None:
    toolbox = await systems.toolbox(ANA)
    parameters = {
        parameter
        for tool in toolbox.tools.values()
        for parameter in tool.definition()["input_schema"]["properties"]
    }
    assert not {parameter for parameter in parameters if "url" in parameter or "link" in parameter}
