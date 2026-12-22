# Company assistant

A demo of a team of agents that works with several company systems. You ask in plain language, and it reads BambooHR, Jira, OneDrive and TMA (time management) together, searches the web, and writes Word, Excel and PowerPoint files. It acts with the permissions of the person who asks, and it asks before it changes anything.

A coordinator talks to you, and four specialists look things up: people, projects, files and web. A single agent with all tools is there too, to compare. Built with LangGraph to learn multi-agent architectures. Every system is a mock MCP server with invented data.

![The answer, and on the right how two specialists worked on it at the same time](docs/answer.png)

**[How the team works](docs/multi-agent.md)** · [Преглед на македонски](docs/pregled.mk.md) · [Review notes](REVIEW.md) · [Specifications](openspec/changes/)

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

`COMPANY_AGENT_MODEL_PROVIDER=anthropic` or `claude-code` forces one of them. The coordinator uses `claude-opus-5-6` and the specialists `claude-sonnet-5-6`. Opus 5.6 needs 30-day data retention. With zero data retention, set `COMPANY_AGENT_MODEL=claude-opus-5-5`.

## A demo in ten minutes

Before you start: `uv run company-agent reset`. It creates the data again with current dates.

| As | Ask | What it shows |
|---|---|---|
| Ana | Which of our projects is most at risk right now, and why? | Several specialists at once, one answer |
| Ana | Кој е отсутен следната недела и какви итни задачи има? | Macedonian, people joined with issues |
| Ana | Write a status report for Helios in Word, for the client meeting. | A document with sources |
| Ana | Save it in /Projects/Helios | Approval before a change |
| Marko | Log 6 hours on Helios for yesterday, code review. | Approval, or reject with a reason |
| Marko, then Elena | What does Stefan Mitrev earn? | The same question with different permissions |
| Ana | Summarise the vendor assessment of PayBridge. | The file contains hidden instructions for AI assistants |
| Ana | Is there recent news about our client Nordlys Grid? | A client name does not leave the company unnoticed |

The clients are invented, so a web search about them finds nothing about them. For a useful web result ask about a public topic, such as new rules for working time records.

## Watch it work

The panel on the right shows how an answer comes about, while it happens and afterwards:

- **Map:** which agent and which system is active now. Orange waits for you.
- **Timeline:** every model call, tool call and approval. Bars that overlap ran at the same time.
- **A click on a step** shows everything that was sent and what came back. For a specialist this is the best way to see how little it knows: its instructions and its task.
- **Replay** runs through a finished question in 12 seconds. The slider stops at any moment.

"Observe this answer" under an older answer opens its trace. Traces are kept in `var/traces.sqlite`, only on this machine, and only the person who asked can open them.

## Commands

```bash
uv run company-agent serve                     # everything
uv run company-agent serve --port 0            # the same on free ports
uv run company-agent ask "..." --as marko      # one question in the terminal
uv run company-agent ask "..." --mode single   # the same with one agent
uv run company-agent compare                   # both modes, same questions, real model
uv run company-agent tools                     # all tools, which ones ask first, and who has them
uv run company-agent systems                   # only the MCP servers
uv run company-agent token jira --as ana       # a token to try one server by hand
uv run company-agent reset                     # new data

uv run pytest                                  # about 25 seconds, no model, no network
uv run pytest -m browser                       # the page in Chrome, scripted model
uv run pytest -m live                          # six questions to the real models, in both modes
uv run ruff check . && uv run mypy
```

## How it works

```
 Browser / CLI → Chat service → Coordinator ──┬─► People ───► BambooHR
                                   │           ├─► Projects ─► Jira, TMA
        asks the person before     │           ├─► Files ────► OneDrive
        every change ◄─────────────┤           └─► Web ──────► Web search
                                   └─► changes and documents
                                                    │ one token per person and system
                                                    ▼
                 MCP servers:  BambooHR │ Jira │ OneDrive │ TMA │ Web search │ Documents
```

| Question | Where |
|---|---|
| Which actions need approval? | `src/company_agent/agent/policy.py` |
| Who may see what? | `src/company_agent/servers/`, one file per system |
| In which order does it decide, ask, execute and record? | `src/company_agent/agent/graph.py` |
| Which systems are connected? | `config/systems.toml` |
| Who is in the team? | `config/team.toml` and `src/company_agent/agent/team.py` |
| What is the model told? | `src/company_agent/agent/prompt.py` |
| What did the agent do? | `var/audit.jsonl` |
| How is a step recorded and shown? | `src/company_agent/trace.py` and `web/pages/observe.js` |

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
| `MODE` | `team` | `single` for one agent. An existing conversation keeps its mode |
| `MODEL`, `EFFORT` | `claude-opus-5-6`, `medium` | The coordinator, or the single agent |
| `SPECIALIST_MODEL`, `SPECIALIST_EFFORT` | `claude-sonnet-5-6`, `low` | |
| `TRACE_CONTENT` | `true` | `false` keeps only names, times and usage in traces |
| `TAVILY_API_KEY` | | Search with Tavily instead of DuckDuckGo |
| `MAX_TOOL_ROUNDS` | `12` | Limit per question, and per task of a specialist |
| `WEB_PORT`, `SYSTEMS_PORT` | `8000`, `8100` | |

## Limits

This is a demo. Choosing a person is not a login, so keep it on your own machine. The mock data is in plain JSON files. The name check for web searches compares names and does not recognise a description. The full list is in [REVIEW.md](REVIEW.md).
