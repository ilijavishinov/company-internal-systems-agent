# Design

## Context

New project, one developer machine, no real systems. See proposal.md for the motivation and exploration.md for the alternatives in full. Constraints that shape the design:

- The real systems will have their own permissions and their own MCP servers or APIs. The demo must keep the same boundaries, or it proves nothing.
- "TMA" is not a product I could identify. I treat it as the time management system: clients, projects, hours and budgets.
- Claude Opus 5.6 rejects a conversation whose system prompt, tool list or earlier messages were edited. History must be append-only.

## Goals / Non-Goals

**Goals:**

- The safety rules can be read in one place each: `agent/policy.py` (approval), `servers/*.py` (permissions).
- Replacing a mock with a real server is a change in `config/systems.toml`.
- All behaviour except the model's own judgement is tested without a model.

**Non-Goals:**

- Company login, deployment, load, monitoring.
- Quality evaluation of answers at scale. There are a few live checks, not a benchmark.

## Overview

```
 Browser / CLI
      │  signed session (demo: choose a person)
      ▼
 Chat service ── conversations + checkpoints (SQLite) ── audit log (JSONL)
      │
      ▼
 LangGraph:  prepare → agent ⇄ review → tools
                          │       │        │
                          │       │        └─ runs the calls, records them
                          │       └─ asks the person (interrupt)
                          └─ Claude
      │  one token per person and per system
      ▼
 MCP servers:  BambooHR │ Jira │ OneDrive │ TMA │ Web │ Documents
```

## Decisions

### 1. One agent with an explicit graph
One `StateGraph` with all tools in one context. `review` only decides and asks; `tools` only executes and records. LangGraph runs an interrupted node again from its start when it resumes, so a node that both asks and writes could write twice.
*Alternatives:* supervisor with sub-agents (loses facts between agents), `create_agent` with middleware (same loop, but the order of the safety steps is not visible in one place).

### 2. MCP over Streamable HTTP, one server per system
Each server is a FastMCP app under its own address. In the demo one process hosts them all.
*Alternatives:* stdio (one process per person and system, and identity through environment variables), direct Python functions (no real boundary, nothing to replace).

### 3. Identity in a token per system
The chat service signs a JWT with the person's email, five minutes validity and the system as audience. The servers read the person only from the token. In production the company's identity provider issues it (OAuth token exchange), and the audience keeps a token for one system from working on another.
*Alternative:* one service account and rules in the prompt. Rejected, see exploration 4.

### 4. Approval from tool annotations, closed by default
`readOnlyHint: true` runs directly. Everything else needs approval. A server's configuration can set `approval = "never"`, used only for document drafts. The annotation comes from a server we configured, so we trust it as much as the server itself.

### 5. Own web search tool with a name check
The names of clients, projects and people are loaded with the person's own rights. Queries are compared after lower-casing and after converting Macedonian Cyrillic to Latin. Without the list, every query asks. Provider: Tavily if a key is set, otherwise DuckDuckGo through the `ddgs` package, which needs no key.
*Alternative:* the search tool built into the Claude API. The query would leave before the check.

### 6. Fixed document tools
Word takes a small Markdown subset, Excel takes sheets with rows, PowerPoint takes slides with bullet points. Our code does the layout.
*Alternative:* model-written code in a sandbox: more flexible, needs isolation.

### 7. Append-only conversation
The system prompt is written once per conversation and stored with it. The tool order is fixed. The current date goes into each message of the person, not into the system prompt. When the tool limit is reached, tools stay in the request and return "limit reached" instead of being removed.

### 8. Model through one factory
`claude-opus-5-6`, adaptive thinking, effort `medium`, server-side fallback for refusals. A second provider sends the same requests through the `claude` command line, so that the demo runs with a Claude Code login and without an API key. It is slower, does not stream, and is meant for one's own machine only.

### 9. Mock state in JSON files
One file per system under `var/`. Easy to open and show during a demo. One process writes, so a lock is enough.

### 10. A turn does not depend on the browser
A turn runs in the background and the page listens to its events. Closing the page does not cut off a write.

## Risks / Trade-offs

- [The name check compares text. A description without the name passes] → It reduces accidental leaks, it is not data loss prevention. For strict needs set `approval = "always"` for the web server.
- [Prompt injection can still influence the *text* of an answer] → It cannot read more than the person can, and cannot write or search for internal names without approval.
- [People approve without reading] → The card shows the arguments in plain form and each action has its own buttons.
- [`ddgs` reads public result pages and can be blocked] → Errors are reported as such. Use a Tavily key for an important demo.
- [`langchain.mcp` is marked beta] → It is used in one file, `agent/toolbox.py`.
- [Claude Opus 5.6 needs 30-day data retention] → An organisation with zero data retention sets `claude-opus-5-5`.
- [Demo login has no password] → The page says so, and the server listens on this machine only.

## Migration Plan

From demo to a pilot, one system at a time:

1. Replace the person picker with company login and the token signing with the identity provider.
2. Replace Jira first: Atlassian offers its own MCP server. Change the address in `config/systems.toml`, then review its tool list and annotations.
3. OneDrive next, with permissions passed through. Then BambooHR and TMA, probably with small own servers over their APIs. The tool signatures of the mocks are the draft.
4. Start read-only (`approval = "always"` or write tools not offered), then allow writes per system.

Going back is a change of the address in the configuration.
