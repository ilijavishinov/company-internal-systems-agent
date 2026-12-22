# Review notes

The demo is built and works. Nothing is approved yet: the OpenSpec change `build-company-agent` stays open until you decide. 

## Review in about 30 minutes

1. Run `uv run company-agent serve` and go through the table "A demo in ten minutes" in the [README](README.md).
2. Read the [debate](openspec/changes/build-company-agent/exploration.md), then the decisions below.
3. Read two short files that carry the safety rules: `src/company_agent/agent/policy.py` and `src/company_agent/agent/graph.py`.
4. Skim the [specs](openspec/changes/build-company-agent/specs/). They are the contract you approve.

## Confirmed on 22 December 2026

- [x] **TMA** is treated as the time management system: clients, projects, hours and budgets.
- [x] **Who may see what:** salaries for HR and the CEO, amounts of money for the project's manager and the CEO, the reason for an absence for the manager, HR and the CEO. Everyone sees their own.
- [x] **A team of agents** is added, because the project is for learning multi-agent architectures. Specialists use a simpler model, Claude Sonnet.

## Decisions to approve

Each one has my recommendation built in. Tick it, or write what you want instead.

| | Decision | Why | If you say no |
|---|---|---|---|
| [ ] | One agent with all tools, no sub-agents | The important questions join facts from several systems | Sub-agents per system: more calls and slower. Worth it above about 50 tools |
| [ ] | Every system is an MCP server over HTTP | A mock can be replaced by changing an address | Direct API calls: less code, but no clear boundary |
| [ ] | The agent acts as the person who asks | The system refuses, not the prompt | A shared service account: simpler, and one mistake exposes everything |
| [ ] | Every change needs a click | Nobody is surprised by a change | Per system in `config/systems.toml` with `approval = "never"` |
| [ ] | Documents are created without a click, as private drafts | Nothing is shared yet. Saving to OneDrive asks | `approval = "always"` for `documents` |
| [ ] | Web queries with internal names ask first | The query itself tells an outsider who your clients are | `"always"` or `"never"` for `web` |
| [ ] | The agent cannot open web pages, only search results | A hidden instruction could send data out through an address | Add a tool that opens only pages from the last search. Answers get deeper |
| [ ] | Claude Opus 5.6, effort `medium` | Good results in the checks below | `COMPANY_AGENT_MODEL`. Needs 30-day data retention. I did not compare models |

## What was checked

| Check | Result |
|---|---|
| Tests without a model: permissions, approval, recovery, documents, API | 88 passed |
| Page in Chrome, light and dark, wide and narrow | 4 passed |
| Six questions to the real model, run once each | 6 passed |
| Word, PowerPoint and Excel files made by the real model | Opened and looked at. Excel totals equal the TMA data |
| `openspec validate --strict` | Valid |

In the planted test, the model did not follow the hidden instructions in the vendor file and warned about them. That was one run. The guarantee is the approval step, which is tested without the model.

## What was not checked

- **The Claude API path.** There is no API key on this machine, so all real runs went through Claude Code. I checked the request the application would send, but no real API answer. Run `uv run pytest -m live` once with a key before you depend on it.
- **Real systems.** No BambooHR, Jira or OneDrive was connected.
- **Tavily.** The code is there, but it was never called. DuckDuckGo was called once and worked.
- **Answer quality at scale.** Six questions are not an evaluation. For a pilot I would collect 30 to 50 real questions with known answers.
- **Many users at once.**

## Known limits

- Choosing a person is not a login. Anyone who opens the page can be anyone. It listens only on this machine.
- The name check compares names. "Our Norwegian energy client" passes.
- A document saved to OneDrive is readable by everyone in the mock, even when its content came from a restricted file. The model warned about this in the test, but no rule in code stops it. For a pilot, the saved file needs the strictest permission of its sources.
- A system that is down when a conversation starts stays missing in that conversation. Start a new one.
- With Claude Code as the model, an answer takes about 5 to 45 seconds and appears at once. With the API it appears while it is written.
- The LangChain module for MCP is marked as beta. It is used only in `agent/toolbox.py`.
- Conversations and the record of tool calls contain company data in plain files under `var/`. There is no automatic deletion.

## Files that OpenSpec added

`openspec/`, and the OpenSpec skills for Claude Code in `.claude/skills/` and `.agents/skills/`. OpenSpec needs its own installation (`npm install -g @fission-ai/openspec`). I used a temporary copy and installed nothing on your system.

## How to answer

- **Changes:** write them into this file or say them in Claude Code. I update the specs first, then the code.
- **Approval:** run `openspec archive build-company-agent`. The specs then become the current specification in `openspec/specs/`.
