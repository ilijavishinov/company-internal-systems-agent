"""Chooses the model."""

from __future__ import annotations

import os
import shutil
from pathlib import Path
from typing import Any

from langchain_core.language_models import BaseChatModel

from company_agent.settings import Settings

MAX_TOKENS = 32_000


def choose_provider(settings: Settings) -> str:
    """`auto` takes the Claude API when it has credentials, otherwise a local Claude Code."""
    if settings.model_provider != "auto":
        return settings.model_provider
    if _has_api_credentials() or shutil.which("claude") is None:
        return "anthropic"
    return "claude-code"


def model_label(settings: Settings) -> str:
    """What the page and the command line show."""
    models = settings.model
    if settings.specialist_model and settings.specialist_model != settings.model:
        models += f", specialists {settings.specialist_model}"
    return f"{models} through {choose_provider(settings)}"


def create_specialist_model(settings: Settings) -> BaseChatModel:
    return create_model(
        settings.model_copy(
            update={
                "model": settings.specialist_model or settings.model,
                "effort": settings.specialist_effort or settings.effort,
            }
        )
    )


def create_model(settings: Settings) -> BaseChatModel:
    if choose_provider(settings) == "claude-code":
        from company_agent.agent.claude_code import ChatClaudeCode

        return ChatClaudeCode(model=settings.model, effort=settings.effort)

    from langchain_anthropic import ChatAnthropic

    extra: dict[str, Any] = {"cache_control": {"type": "ephemeral"}}
    betas = []
    if "haiku" not in settings.model:  # Haiku has no fallback on the server.
        # Another Claude model answers when a safety check declines a harmless request.
        extra["fallbacks"] = "default"
        betas = ["server-side-fallback-2026-07-01"]
    return ChatAnthropic(
        model_name=settings.model,
        max_tokens_to_sample=MAX_TOKENS,
        timeout=600,
        stop=None,
        thinking={"type": "adaptive"},
        effort=settings.effort,
        streaming=True,
        betas=betas,
        # The instructions and tools repeat in every round, so caching them saves most of the input.
        model_kwargs=extra,
    )


def _has_api_credentials() -> bool:
    if os.environ.get("ANTHROPIC_API_KEY") or os.environ.get("ANTHROPIC_AUTH_TOKEN"):
        return True
    # Written by `ant auth login`.
    return any((Path.home() / ".config" / "anthropic").glob("credentials/*"))
