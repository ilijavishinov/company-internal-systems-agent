"""Settings from the environment and the list of systems from `config/systems.toml`."""

from __future__ import annotations

import os
import secrets
import tomllib
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, Field
from pydantic_settings import BaseSettings, SettingsConfigDict

PROJECT_ROOT = Path(__file__).resolve().parents[2]

ApprovalRule = Literal["writes", "never", "always"]
Effort = Literal["low", "medium", "high", "xhigh", "max"]
Mode = Literal["team", "single"]


class SystemConfig(BaseModel):
    """One system the assistant can use."""

    name: str
    label: str
    url: str
    approval: ApprovalRule = "writes"


class Settings(BaseSettings):
    """Every value can be set as COMPANY_AGENT_<NAME>, also in a file named .env."""

    model_config = SettingsConfigDict(
        env_prefix="COMPANY_AGENT_", env_file=PROJECT_ROOT / ".env", extra="ignore"
    )

    # Traces keep instructions, questions and results. False keeps only names, times and usage.
    trace_content: bool = True
    data_dir: Path = PROJECT_ROOT / "var"
    systems_file: Path = PROJECT_ROOT / "config" / "systems.toml"
    team_file: Path = PROJECT_ROOT / "config" / "team.toml"

    host: str = "127.0.0.1"
    web_port: int = 8000
    systems_port: int = 8100

    model_provider: Literal["auto", "anthropic", "claude-code"] = "auto"
    model: str = "claude-opus-5-6"
    effort: Effort = "medium"
    # How new conversations are answered: by a coordinator with specialists, or by one agent.
    mode: Mode = "team"
    # Specialists have small, clear tasks, so a simpler model does them. Empty: the same as above.
    specialist_model: str = "claude-sonnet-5-6"
    specialist_effort: Effort | Literal[""] = "low"

    max_tool_rounds: int = Field(default=12, ge=1)
    tool_timeout_seconds: float = 30.0
    tavily_api_key: str = ""

    def systems(self) -> list[SystemConfig]:
        """The configured systems. `{base}` in an address is where the mock servers run."""
        entries = tomllib.loads(self.systems_file.read_text())["systems"]
        base = f"http://{self.host}:{self.systems_port}"
        return [
            SystemConfig(name=name, **{**entry, "url": entry["url"].replace("{base}", base)})
            for name, entry in entries.items()
        ]

    def signing_secret(self) -> str:
        """The key that signs tokens. Created on first use, so there is no default to forget."""
        path = self.data_dir / "signing.key"
        if not path.exists():
            self.data_dir.mkdir(parents=True, exist_ok=True)
            try:
                descriptor = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
            except FileExistsError:
                return path.read_text()
            with os.fdopen(descriptor, "w") as file:
                file.write(secrets.token_hex(32))
        return path.read_text()
