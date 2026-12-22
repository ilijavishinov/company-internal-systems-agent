"""The state of the mock systems: one readable JSON file per system."""

from __future__ import annotations

import json
import threading
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from datetime import date
from pathlib import Path
from typing import Any

type SystemState = dict[str, Any]


class MockStore:
    """Reads and changes the files. Each change is written before the call returns."""

    def __init__(self, folder: Path, today: Callable[[], date] = date.today) -> None:
        self._folder = folder
        self._lock = threading.RLock()
        self.today = today

    @property
    def files_folder(self) -> Path:
        """Where generated documents are kept."""
        return self._folder / "files"

    def reset(self) -> None:
        """Create all data again, relative to today."""
        from company_agent.mock.seed import build_company

        with self._lock:
            for old in self.files_folder.glob("*"):
                old.unlink()
            self.files_folder.mkdir(parents=True, exist_ok=True)
            for system, state in build_company(self.today()).items():
                self._write(system, state)

    def ensure(self) -> None:
        if not (self._folder / "meta.json").exists():
            self.reset()

    def age_in_days(self) -> int:
        """How old the data is. Old data makes "next week" questions empty."""
        created = date.fromisoformat(self.read("meta")["created"])
        return (self.today() - created).days

    def read(self, system: str) -> SystemState:
        with self._lock:
            state: SystemState = json.loads((self._folder / f"{system}.json").read_text())
            return state

    @contextmanager
    def change(self, system: str) -> Iterator[SystemState]:
        """Change the state of one system. An error inside the block leaves it as it was."""
        with self._lock:
            state = self.read(system)
            yield state
            self._write(system, state)

    def _write(self, system: str, state: SystemState) -> None:
        self._folder.mkdir(parents=True, exist_ok=True)
        target = self._folder / f"{system}.json"
        temporary = target.with_suffix(".tmp")
        temporary.write_text(json.dumps(state, indent=1, ensure_ascii=False))
        temporary.replace(target)
