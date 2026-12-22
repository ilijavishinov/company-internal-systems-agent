# Proposal

## Why

The page shows what the agents did, but not how they work: what happens at the same time, where the time goes, what each model call was sent, and why an agent asked for something. Those are the questions one has when learning multi-agent architectures, or when an answer is wrong.

## What Changes

- Every question leaves a trace: agents, model calls, tool calls and approvals, with start, end, result and usage.
- A panel on the right of the page shows the trace while it happens: a map of the agents, a timeline, and on click everything that was sent and came back.
- A finished question can be replayed.
- Traces are kept, also for old conversations, and are visible only to the person who asked.
- `company-agent serve --port 0` uses free ports.

## Capabilities

### New Capabilities

- `observability`: recording, showing and replaying how a question was answered

### Modified Capabilities

None. `build-company-agent` and `add-specialist-team` are still in review.

## Impact

- New `trace.py`, small additions in `agent/graph.py`, `service.py` and `web/app.py`, a new page module `observe.js`.
- A new local database `var/traces.sqlite`. It contains instructions, questions and results in plain text, like the conversations.
