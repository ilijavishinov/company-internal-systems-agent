# Design

## Context

LangGraph streams events of all agents, and the page already shows tool calls. What is missing are times, model calls, their inputs, and a record that outlives the stream.

## Goals / Non-Goals

**Goals:**

- See the mechanisms: delegation, parallel work, separate context, waiting.
- No service outside this machine, and no additional program to start.

**Non-Goals:**

- Monitoring many users, alerts, or statistics over all questions.

## Decisions

### 1. Own small trace store instead of a platform

| Option | For | Against |
|---|---|---|
| **Own store and panel** (chosen) | Shows exactly our concepts, works offline, readable code | We maintain it |
| LangSmith | Built into LangGraph, rich | Company data leaves the machine |
| Langfuse or Phoenix, self-hosted | Open source, rich | Another server and database for a demo |
| OpenTelemetry | Standard for operations | Needs a viewer, and does not show the agents as a map |

The steps have the form of OpenTelemetry spans (id, parent, start, end, attributes), so an exporter can be added in `trace.py` for real use.

### 2. Recorded where it happens
Four places in the graph record: the model call, the tool call, the specialist, and the approval. LangChain callbacks would also see everything, but as framework steps with foreign names, and they would not know what an approval is.

### 3. A step has an id that is known in advance
A node that waits for a person runs again from its start. An approval and a specialist therefore get an id made from the call they belong to. Starting the same step twice keeps the first start.

### 4. The stream carries summaries, the details are requested
A model call can contain a long file. The stream carries name, times and usage. The content is loaded when somebody opens the step.

### 5. One picture for live and replay
The panel draws from the list of steps and one moment in time. Live, the moment is now. In a replay it is the position of the slider. So both cannot differ.

## Risks / Trade-offs

- [Traces contain instructions, files and salaries in plain text] → Same protection as conversations: local, only for the owner. `COMPANY_AGENT_TRACE_CONTENT=false` keeps only names, times and usage.
- [The database grows] → No automatic deletion in the demo. The file can be deleted at any time.
- [Mock tools answer in milliseconds, model calls in seconds] → Bars have a minimum width, and every step shows its duration as text.
