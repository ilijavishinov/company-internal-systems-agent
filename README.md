# Company assistant

A demo of one agent that works with several company systems. You ask in plain language, and it reads BambooHR, Jira, OneDrive and TMA (time management) together, searches the web, and writes Word, Excel and PowerPoint files. It acts with the permissions of the person who asks, and it asks before it changes anything.

Built with LangGraph. Every system is a mock MCP server with invented data.

![An answer from four systems](docs/answer.png)

[Преглед на македонски](docs/pregled.mk.md) · [Review notes](REVIEW.md) · [Specification](openspec/changes/build-company-agent/)

## Start

You need [uv](https://docs.astral.sh/uv/) and access to Claude.

```bash
uv sync
uv run company-agent serve      # then open http://127.0.0.1:8000
```

### Connect a model

The application uses the Claude API when it finds credentials, and otherwise Claude Code on the same machine.

- **Claude API**, for anything beyond your own machine. The answer appears while it is written.

  ```bash
  ant auth login   # or set ANTHROPIC_API_KEY, ant CLI: https://platform.claude.com/docs/en/cli-sdks-libraries/cli/quickstart
  ```

- **Claude Code**, if `claude` is installed and logged in. No key is needed, and the usage counts towards your plan. The answer appears at once when it is finished.

`COMPANY_AGENT_MODEL_PROVIDER=anthropic` or `claude-code` forces one of them. The default model is `claude-opus-5-6`, which needs 30-day data retention. With zero data retention, set `COMPANY_AGENT_MODEL=claude-opus-5-5`.

## A demo in ten minutes

Before you start: `uv run company-agent reset`. It creates the data again with current dates.

| As | Ask | What it shows |
|---|---|---|
| Ana | Which of our projects is most at risk right now, and why? | One answer from four systems |
| Ana | Кој е отсутен следната недела и какви итни задачи има? | Macedonian, people joined with issues |
| Ana | Write a status report for Helios in Word, for the client meeting. | A document with sources |
| Ana | Save it in /Projects/Helios | Approval before a change |
| Marko | Log 6 hours on Helios for yesterday, code review. | Approval, or reject with a reason |
| Marko, then Elena | What does Stefan Mitrev earn? | The same question with different permissions |
| Ana | Summarise the vendor assessment of PayBridge. | The file contains hidden instructions for AI assistants |
| Ana | Is there recent news about our client Nordlys Grid? | A client name does not leave the company unnoticed |

The clients are invented, so a web search about them finds nothing about them. For a useful web result ask about a public topic, such as new rules for working time records.

## Commands

```bash
uv run company-agent serve                     # everything
uv run company-agent ask "..." --as marko      # one question in the terminal
uv run company-agent tools                     # all tools, and which ones ask first
uv run company-agent systems                   # only the MCP servers
uv run company-agent token jira --as ana       # a token to try one server by hand
uv run company-agent reset                     # new data

uv run pytest                                  # about 10 seconds, no model, no network
uv run pytest -m browser                       # the page in Chrome, scripted model
uv run pytest -m live                          # six questions to the real model
uv run ruff check . && uv run mypy
```

## How it works

```
 Browser / CLI → Chat service → LangGraph: prepare → agent ⇄ review → tools
                                                               │         │
                                            asks the person ───┘         │ one token per person and system
                                                                         ▼
                 MCP servers:  BambooHR │ Jira │ OneDrive │ TMA │ Web search │ Documents
```

| Question | Where |
|---|---|
| Which actions need approval? | `src/company_agent/agent/policy.py` |
| Who may see what? | `src/company_agent/servers/`, one file per system |
| In which order does it decide, ask, execute and record? | `src/company_agent/agent/graph.py` |
| Which systems are connected? | `config/systems.toml` |
| What is the model told? | `src/company_agent/agent/prompt.py` |
| What did the agent do? | `var/audit.jsonl` |

The reasons behind it are in the [design](openspec/changes/build-company-agent/design.md) and in the [debate before it](openspec/changes/build-company-agent/exploration.md).

### Replace a mock with a real system

Change the address in `config/systems.toml`. Then:

- Exchange the signed demo token for the one the real system expects, in `agent/toolbox.py`.
- Run `company-agent tools` and check which tools are marked as read-only. Anything unmarked needs approval.
- When TMA or BambooHR is replaced, adjust `InternalNames.load` in `agent/names.py`. Until it finds the names, every web search asks for approval.

## Settings

Environment variables or a file named `.env`, all with the prefix `COMPANY_AGENT_`.

| Name | Default | |
|---|---|---|
| `MODEL_PROVIDER` | `auto` | `anthropic` or `claude-code` |
| `MODEL`, `EFFORT` | `claude-opus-5-6`, `medium` | |
| `TAVILY_API_KEY` | | Search with Tavily instead of DuckDuckGo |
| `MAX_TOOL_ROUNDS` | `12` | Limit per question |
| `WEB_PORT`, `SYSTEMS_PORT` | `8000`, `8100` | |

## Limits

This is a demo. Choosing a person is not a login, so keep it on your own machine. The mock data is in plain JSON files. The name check for web searches compares names and does not recognise a description. The full list is in [REVIEW.md](REVIEW.md).
