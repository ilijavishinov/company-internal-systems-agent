# Proposal

## Why

Company information is spread over BambooHR, Jira, OneDrive, TMA and more. Questions that matter, such as "which project is at risk and why?", need several of them, so today a person opens each system and joins the facts by hand. A demo should show that one agent can do this safely, on behalf of the person who asks.

The alternatives and the arguments are in [exploration.md](exploration.md).

## What Changes

- A chat agent answers questions by reading several systems live and naming its sources.
- Four systems are available as MCP servers with invented data: BambooHR, Jira, OneDrive and TMA.
- Each system sees which person is asking and applies that person's permissions.
- The agent can change data (create an issue, log hours, request leave, save a file), and each change waits for the person's approval.
- The agent can search the web. A query that would reveal a client, project or colleague waits for approval.
- The agent can generate Word, Excel and PowerPoint files.
- A web page and a command line show the answer, the steps, the approvals and the files.

## Capabilities

### New Capabilities

- `cross-system-assistant`: answering in conversation from several systems, with sources, limits and honest handling of gaps
- `company-system-access`: which systems can be reached, what each one offers, and how one is replaced or missing
- `identity-and-permissions`: acting as the person who asks, permissions per system, private conversations, audit
- `action-approval`: which actions wait for a person, what that person sees, and what happens after the decision
- `web-search`: searching public information without leaking internal names
- `document-generation`: creating and delivering Word, Excel and PowerPoint files
- `chat-interface`: the web page and command line used in the demo

### Modified Capabilities

None. This is the first change in the project.

## Impact

- New Python project. Main dependencies: LangGraph, LangChain (Anthropic and MCP), FastMCP, python-docx, openpyxl, python-pptx.
- Needs a Claude model: through the Claude API, or through a logged-in Claude Code for a demo on one's own machine.
- Web search sends queries to a public search provider.
- No real company system is touched.
