"""Puts the parts together."""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager

from company_agent.mock.store import MockStore
from company_agent.servers import host
from company_agent.servers.web import SearchProvider
from company_agent.settings import Settings


def open_store(settings: Settings) -> MockStore:
    store = MockStore(settings.data_dir / "mock")
    store.ensure()
    return store


@contextmanager
def mock_systems(
    settings: Settings, store: MockStore, search: SearchProvider | None = None
) -> Iterator[bool]:
    """Make sure the mock servers run. Yields False when they already did."""
    if host.is_running(settings.host, settings.systems_port):
        yield False
        return
    app = host.build_app(settings, store, search)
    with host.running_in_background(app, settings.host, settings.systems_port):
        yield True
