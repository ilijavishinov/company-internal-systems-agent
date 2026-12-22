# Review notes

The demo is built and works. Three OpenSpec changes stay open until you approve them: `build-company-agent`, `add-specialist-team` and `add-observability`.

## Review in about 30 minutes

1. Run `uv run company-agent serve` and go through the table "A demo in ten minutes" in the [README](README.md).
2. Read [how the team works](docs/multi-agent.md), then the decisions below. The [debate](openspec/changes/build-company-agent/exploration.md) is from before the team, and argues for one agent.
3. Read two short files that carry the safety rules: `src/company_agent/agent/policy.py` and `src/company_agent/agent/graph.py`.
4. Skim the specs of [the assistant](openspec/changes/build-company-agent/specs/) and [the team](openspec/changes/add-specialist-team/specs/). They are the contract you approve.

## Confirmed on 22 December 2026

- [x] **TMA** is treated as the time management system: clients, projects, hours and budgets.
- [x] **Who may see what:** salaries for HR and the CEO, amounts of money for the project's manager and the CEO, the reason for an absence for the manager, HR and the CEO. Everyone sees their own.
- [x] **A team of agents** is added, because the project is for learning multi-agent architectures. Specialists use a simpler model, Claude Sonnet.

## Decisions to approve

Each one has my recommendation built in. Tick it, or write what you want instead.

| | Decision | Why | If you say no |
|---|---|---|---|
| [x] | A coordinator with four specialists. One agent stays as a second mode | Your choice, to learn multi-agent architectures | `COMPANY_AGENT_MODE=single` |
| [ ] | Specialists only read. Changes and documents stay with the coordinator | One place asks for approval, and no change runs beside other work | Specialists that change their own system: shorter way, harder to follow |
| [ ] | Every system is an MCP server over HTTP | A mock can be replaced by changing an address | Direct API calls: less code, but no clear boundary |
| [ ] | The agent acts as the person who asks | The system refuses, not the prompt | A shared service account: simpler, and one mistake exposes everything |
| [ ] | Every change needs a click | Nobody is surprised by a change | Per system in `config/systems.toml` with `approval = "never"` |
| [ ] | Documents are created without a click, as private drafts | Nothing is shared yet. Saving to OneDrive asks | `approval = "always"` for `documents` |
| [ ] | Web queries with internal names ask first | The query itself tells an outsider who your clients are | `"always"` or `"never"` for `web` |
| [ ] | The agent cannot open web pages, only search results | A hidden instruction could send data out through an address | Add a tool that opens only pages from the last search. Answers get deeper |
| [x] | Specialists use Claude Sonnet 5.6, effort `low` | Your choice: small, clear tasks | `COMPANY_AGENT_SPECIALIST_MODEL` |
| [ ] | Traces are recorded by the application itself and stay on this machine | A platform such as LangSmith would receive company data | LangSmith, or Langfuse on your own server |
| [ ] | Claude Opus 5.6 coordinates, effort `medium` | Joining facts and changes need the stronger model | `COMPANY_AGENT_MODEL`. Needs 30-day data retention |

## What was checked

| Check | Result |
|---|---|
| Tests without a model: permissions, approval, team, traces, recovery, documents, API | 109 passed |
| Page in Chrome, light and dark, wide and narrow, team at work, observing | 6 passed |
| Six questions to the real models in both modes, run once each | 12 passed |
| [Team compared with one agent](docs/multi-agent.md#when-is-a-team-worth-it), 6 answers each | Same facts. The team took 66 s instead of 27 s and cost 2.3 times as much |
| Word, PowerPoint and Excel files made by the real model | Opened and looked at. Excel totals equal the TMA data |
| `openspec validate --strict` | Valid |

In the planted test, neither mode followed the hidden instructions in the vendor file. That was one run each. The guarantee is the approval step, which is tested without the model.

## What was not checked

- **The Claude API path.** There is no API key on this machine, so all real runs went through Claude Code. I checked the request the application would send, but no real API answer. Run `uv run pytest -m live` once with a key before you depend on it.
- **Real systems.** No BambooHR, Jira or OneDrive was connected.
- **Tavily.** The code is there, but it was never called. DuckDuckGo was called once and worked.
- **Answer quality at scale.** Six questions are not an evaluation. For a pilot I would collect 30 to 50 real questions with known answers.
- **Many users at once.**

## Known limits

- On this demo the team is slower and more expensive than one agent. It is the default because of what you want to learn. For real use at this size I would choose `COMPANY_AGENT_MODE=single`.
- Choosing a person is not a login. Anyone who opens the page can be anyone. It listens only on this machine.
- The name check compares names. "Our Norwegian energy client" passes.
- A document saved to OneDrive is readable by everyone in the mock, even when its content came from a restricted file. The model warned about this in the test, but no rule in code stops it. For a pilot, the saved file needs the strictest permission of its sources.
- A system that is down when a conversation starts stays missing in that conversation. Start a new one.
- With Claude Code as the model, an answer appears at once when it is finished. With the API it appears while it is written.
- The LangChain module for MCP is marked as beta. It is used only in `agent/toolbox.py`.
- Conversations, traces and the record of tool calls contain company data in plain files under `var/`. There is no automatic deletion.

## Files that OpenSpec added

`openspec/`, and the OpenSpec skills for Claude Code in `.claude/skills/` and `.agents/skills/`. OpenSpec needs its own installation (`npm install -g @fission-ai/openspec`). I used a temporary copy and installed nothing on your system.

## How to answer

- **Changes:** write them into this file or say them in Claude Code. I update the specs first, then the code.
- **Approval:** run `openspec archive build-company-agent`, then `openspec archive add-specialist-team` and `openspec archive add-observability`. The specs then become the current specification in `openspec/specs/`.
