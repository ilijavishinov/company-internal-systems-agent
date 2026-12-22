"""A chat model that sends each request through the `claude` command line.

For a demo on one's own machine without an API key: it uses the Claude Code login. Claude Code is
an agent, but here it acts as a plain model. Its own tools, settings and MCP servers are off, and
the reply is JSON with a text and the tool calls it wants. Our graph runs those, as usual.
"""

from __future__ import annotations

import asyncio
import json
import shutil
import tempfile
import uuid
from collections.abc import Callable, Sequence
from typing import Any

from langchain_core.callbacks import CallbackManagerForLLMRun
from langchain_core.language_models import BaseChatModel, LanguageModelInput
from langchain_core.messages import AIMessage, BaseMessage, SystemMessage, ToolMessage
from langchain_core.messages.ai import UsageMetadata
from langchain_core.outputs import ChatGeneration, ChatResult
from langchain_core.runnables import Runnable
from langchain_core.tools import BaseTool

_PROTOCOL = """

# How to reply
The message below is a transcript of the conversation so far. Write only the next assistant turn.
Reply with `text` and `tool_calls`. To use tools, list them in `tool_calls`, several at once when \
they do not depend on each other; the results appear in the next transcript. `arguments` is a JSON \
object written as a string. When you need no tool, leave `tool_calls` empty and put the full \
answer in `text`.

# Tools
{tools}"""


class ClaudeCodeError(RuntimeError):
    """The command line did not give a usable reply."""


class ChatClaudeCode(BaseChatModel):
    model: str
    effort: str = "medium"
    timeout_seconds: float = 300.0

    @property
    def _llm_type(self) -> str:
        return "claude-code"

    def bind_tools(
        self,
        tools: Sequence[dict[str, Any] | type | Callable[..., Any] | BaseTool],
        *,
        tool_choice: str | None = None,
        **kwargs: Any,
    ) -> Runnable[LanguageModelInput, AIMessage]:
        return self.bind(tools=list(tools), **kwargs)

    def _generate(
        self,
        messages: list[BaseMessage],
        stop: list[str] | None = None,
        run_manager: CallbackManagerForLLMRun | None = None,
        **kwargs: Any,
    ) -> ChatResult:
        return asyncio.run(self._agenerate(messages, stop, None, **kwargs))

    async def _agenerate(
        self,
        messages: list[BaseMessage],
        stop: list[str] | None = None,
        run_manager: Any = None,
        **kwargs: Any,
    ) -> ChatResult:
        tools: list[dict[str, Any]] = kwargs.get("tools", [])
        system = "\n".join(m.text for m in messages if isinstance(m, SystemMessage))
        system += _PROTOCOL.format(tools=json.dumps(tools, ensure_ascii=False))
        prompt = render_transcript([m for m in messages if not isinstance(m, SystemMessage)])
        result = await self._run(system, prompt, reply_schema([tool["name"] for tool in tools]))
        return ChatResult(generations=[ChatGeneration(message=parse_reply(result))])

    async def _run(self, system: str, prompt: str, schema: dict[str, Any]) -> dict[str, Any]:
        executable = shutil.which("claude")
        if executable is None:
            raise ClaudeCodeError("The command 'claude' was not found.")
        # An empty folder, so that no project instructions reach the prompt.
        with tempfile.TemporaryDirectory(prefix="company-agent-") as folder:
            process = await asyncio.create_subprocess_exec(
                executable,
                "--print",
                *("--output-format", "json"),
                *("--model", self.model),
                *("--effort", self.effort),
                *("--system-prompt", system),
                *("--json-schema", json.dumps(schema)),
                *("--tools", ""),
                *("--setting-sources", ""),
                "--strict-mcp-config",
                "--disable-slash-commands",
                "--no-session-persistence",
                stdin=asyncio.subprocess.PIPE,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
                cwd=folder,
            )
            try:
                output, errors = await asyncio.wait_for(
                    process.communicate(prompt.encode()), self.timeout_seconds
                )
            except TimeoutError:
                raise ClaudeCodeError("Claude Code did not answer in time.") from None
            finally:
                if process.returncode is None:
                    process.kill()
                    await process.wait()
        try:
            result: dict[str, Any] = json.loads(output)
        except json.JSONDecodeError:
            detail = errors.decode(errors="replace").strip()[-300:]
            raise ClaudeCodeError(f"Claude Code gave no result. {detail}") from None
        return result


def reply_schema(tool_names: list[str]) -> dict[str, Any]:
    name: dict[str, Any] = {"type": "string"}
    if tool_names:
        name["enum"] = tool_names
    call = {
        "type": "object",
        "properties": {"name": name, "arguments": {"type": "string"}},
        "required": ["name", "arguments"],
        "additionalProperties": False,
    }
    return {
        "type": "object",
        "properties": {"text": {"type": "string"}, "tool_calls": {"type": "array", "items": call}},
        "required": ["text", "tool_calls"],
        "additionalProperties": False,
    }


def render_transcript(messages: Sequence[BaseMessage]) -> str:
    """The conversation as JSON lines. JSON keeps text in a result from posing as another turn."""
    lines = []
    for message in messages:
        turn: dict[str, Any] = {"role": message.type, "text": message.text}
        if isinstance(message, AIMessage) and message.tool_calls:
            turn["tool_calls"] = [
                {"id": call["id"], "name": call["name"], "arguments": call["args"]}
                for call in message.tool_calls
            ]
        if isinstance(message, ToolMessage):
            turn |= {"tool_call_id": message.tool_call_id, "status": message.status}
        lines.append(json.dumps(turn, ensure_ascii=False))
    return "\n".join(lines)


def parse_reply(result: dict[str, Any]) -> AIMessage:
    if result.get("is_error"):
        raise ClaudeCodeError(str(result.get("result") or result.get("subtype") or "unknown error"))
    spent: dict[str, Any] = {"usage_metadata": _tokens(result.get("usage") or {})}
    metadata = {"cost_usd": float(result.get("total_cost_usd") or 0)}
    if result.get("stop_reason") == "refusal":
        return AIMessage("", response_metadata={**metadata, "stop_reason": "refusal"}, **spent)
    reply = result.get("structured_output")
    if not isinstance(reply, dict):
        raise ClaudeCodeError("Claude Code replied in an unexpected form.")
    calls = []
    for call in reply["tool_calls"]:
        try:
            arguments = json.loads(call["arguments"] or "{}")
        except json.JSONDecodeError as error:
            raise ClaudeCodeError(f"The arguments of {call['name']} are not valid JSON.") from error
        calls.append(
            {"name": call["name"], "args": arguments, "id": f"call_{uuid.uuid4().hex[:16]}"}
        )
    return AIMessage(reply["text"], tool_calls=calls, response_metadata=metadata, **spent)


def _tokens(usage: dict[str, Any]) -> UsageMetadata:
    """Input includes what came from the cache, as LangChain counts it for the Claude API."""
    fields = ("input_tokens", "cache_read_input_tokens", "cache_creation_input_tokens")
    read = sum(int(usage.get(field) or 0) for field in fields)
    written = int(usage.get("output_tokens") or 0)
    return {"input_tokens": read, "output_tokens": written, "total_tokens": read + written}
