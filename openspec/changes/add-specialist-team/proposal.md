# Proposal

## Why

The project's goal is to learn multi-agent architectures. The first change chose a single agent on purpose, so the project shows no coordination between agents, and its claim that splitting loses facts was never tested.

## What Changes

- A second mode answers with a team: a coordinator talks to the person, and four specialists (people, projects, files, web) do the lookups.
- Specialists only read. Changes and documents stay with the coordinator.
- Each conversation uses one mode. The team is the default, and the single agent remains for comparison.
- The page and the command line show who did what, and how many model calls and tokens an answer took.
- A command asks both modes the same questions and compares facts found, time, model calls and tokens.

## Capabilities

### New Capabilities

- `specialist-team`: answering with a coordinator and read-only specialists, the borders between them, and the comparison with a single agent

### Modified Capabilities

None. All requirements of `build-company-agent` hold in both modes. That change is still in review, so it has no main spec to modify.

## Impact

- `agent/graph.py`, `agent/prompt.py`, `service.py`, the page and the command line change. The MCP servers do not.
- A new file `config/team.toml` describes the team.
- More model calls per answer than with a single agent.
