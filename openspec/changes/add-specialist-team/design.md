# Design

## Context

The single agent from `build-company-agent` is one LangGraph loop: `prepare → agent → review → tools`. Its exploration rejected sub-agents because facts get lost in summaries. This change builds them anyway, to learn the pattern and to test that claim.

## Goals / Non-Goals

**Goals:**

- The coordination is visible in the graph and not hidden in a library.
- The safety code is shared by both modes, so there is one approval rule and one place that executes calls.

**Non-Goals:**

- Specialists that talk to each other, or that delegate further.
- Memory of a specialist between tasks.

## The graph

```
              ┌──────────────────────────────────────────────┐
              ▼                                              │
 prepare → agent (coordinator) → review ─┬─ Send ─► people ──┤
              │                          ├─ Send ─► projects ┤
              └─► end                    ├─ Send ─► files ───┼─► tools
                                         ├─ Send ─► web ─────┘
                                         └─ no tasks ───────────► tools

 inside each specialist:  prepare → agent ⇄ review → tools → report
```

## Decisions

### 1. Which multi-agent pattern

| Pattern | Who decides what is next | Fits here? |
|---|---|---|
| **Coordinator with specialists** (chosen) | The coordinator, after every step | One voice for the person, one place for changes |
| Handoff or swarm | The active agent passes the conversation on | For conversations that change topic. Bad for joining facts |
| Fixed pipeline | The code | The areas a question needs are not known in advance |
| Group chat | A moderator or turns | Many calls, hard to limit |

### 2. Tasks are tool calls, specialists are graph nodes
The coordinator sees tools named `ask_people`, `ask_projects` and so on. The graph turns each call into a `Send` to the node of that specialist. All `Send`s of one step run at the same time, and `tools` starts when the last one is finished.
*Alternative:* run the specialist inside an ordinary tool function. Less code, but the graph would no longer show the team.

### 3. A specialist is the same loop with less in it
The specialist node starts the existing single-agent graph as a subgraph, with its own instructions, its own message list and a toolbox that contains only its tools. The border is the toolbox and not the prompt: a tool that is not in it cannot run.

### 4. The coordinator keeps what no specialist has
Specialists get the read-only tools of their systems. The coordinator gets the rest: changes, documents, and systems without a specialist. So no tool can be forgotten.

### 5. Changes run after all reports
`tools` follows the specialists instead of running beside them. If a specialist waits for an approval, no change runs in the same step, and none can run twice when the graph resumes.

### 6. Approvals inside a specialist
A specialist can stop for approval, for example for a web search. LangGraph keeps the finished work of the others and continues the waiting subgraph. Several can wait at once, so each decision goes back with the id of its interrupt.

### 7. The mode is stored with the conversation
Both modes have different instructions and tools, and Claude Opus 5.6 rejects a conversation where these change.

### 8. A stronger model coordinates, a simpler one looks things up
The coordinator uses Claude Opus 5.6 and the specialists Claude Sonnet 5.6 with effort `low`. A specialist has a small, clear task and few tools, and most of the reading happens there, so this is where a cheaper model saves the most. Planning, joining facts and changes stay with the stronger one. `SPECIALIST_MODEL` and `SPECIALIST_EFFORT` change it.
*Consequence:* the comparison with the single agent measures the whole arrangement, model choice included. To measure only the architecture, set the same model for both.

## Risks / Trade-offs

- [A specialist leaves out a fact because it does not know why it matters] → Its instructions ask for exact rules and deadlines and for anything nearby that changes the picture. The comparison measures the rest.
- [The coordinator writes a task that lacks context] → Its instructions say that a specialist sees only the task.
- [More model calls] → Shown under each answer.
- [Hidden instructions in a file reach the coordinator through a report] → As before, they can influence text but not run a change without approval.
- [A comparison with few runs proves little] → The output shows the number of runs, and the facts are checked by fixed patterns that I wrote.
