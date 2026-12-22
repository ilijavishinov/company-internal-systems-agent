# How the team of agents works

A guide to the multi-agent part of this project, with the places in the code. The single agent is still there, so you can compare both on the same question.

## The idea

A **coordinator** talks to the person. Four **specialists** look things up. This pattern is often called *supervisor* or *orchestrator with workers*.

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

| Agent | Model | Tools |
|---|---|---|
| Coordinator | Claude Opus 5.6, effort `medium` | one per specialist, all changes, documents |
| People | Claude Sonnet 5.6, effort `low` | read BambooHR |
| Projects | Claude Sonnet 5.6 | read Jira and TMA |
| Files | Claude Sonnet 5.6 | read OneDrive |
| Web | Claude Sonnet 5.6 | web search |

## Follow one question

*"Who is away next week, and what urgent work do they have?"*

1. The coordinator sees no Jira and no BambooHR. It sees tools named `ask_people` and `ask_projects`, and calls both with a written task.
2. `hand_out` turns each call into a `Send`. LangGraph starts both specialists at the same time.
3. Each specialist starts with an empty conversation: its instructions and its task. It works in the same loop as the single agent, with fewer tools.
4. Its last message is the report. Only the report goes back, as the result of the tool call.
5. `tools` starts when the last specialist is finished. Then the coordinator reads the reports and answers, or gives new tasks.

The panel on the right of the page shows all of this while it happens. Press **Replay** afterwards and watch the map, then click the first model call of a specialist: its instructions and its task are all it knows. In the terminal:

```bash
uv run company-agent ask "Who is away next week, and what urgent work do they have?" --mode team
```

## Six ideas worth learning, and where they are

| Idea | Why it matters | Code |
|---|---|---|
| **A task is a tool call** | The model needs no new skill to delegate | `Specialist.definition` in `agent/team.py` |
| **`Send` for parallel work** | The number of workers is decided while it runs | `hand_out` in `agent/graph.py` |
| **An agent as a subgraph** | One loop for everyone, so one set of safety rules | `_specialist_node` in `agent/graph.py` |
| **Separate context** | A long file fills the specialist's context, not the coordinator's | the `worker.ainvoke` call in the same function |
| **Borders by tools, not by prompt** | A tool that an agent does not have cannot run, whatever the model writes | `Specialist.toolbox` in `agent/team.py` |
| **Interrupts inside a subgraph** | One specialist waits for a person while the others keep their results | `GraphBubbleUp` in `agent/graph.py`, `decide` in `service.py` |

## What is difficult

- **The task text is everything.** The specialist does not know the conversation. A vague task gives a vague report. Compare the tasks in a good and in a bad answer.
- **Reports lose facts.** A specialist does not know what the others found, so it can leave out a sentence that turns out to be important. Its instructions therefore ask for exact rules and deadlines, and for things it noticed nearby.
- **Stopping and resuming.** When a specialist waits for an approval, LangGraph runs its node again from the start. The subgraph inside continues where it stopped. Everything before the subgraph call runs twice, so it must have no effect outside.
- **Two agents can wait at once.** One answer for all would give a decision to the wrong agent. Each decision goes back with the id of its interrupt.
- **An interrupted turn.** A finished report is visible in the state before LangGraph has saved it with the conversation. A test found that it got lost; see `close_interrupted`.

## Other patterns

| Pattern | Who decides what is next | Good for |
|---|---|---|
| Coordinator with specialists | One agent, after every step | Joining facts from several areas |
| Handoff, also called swarm | The active agent passes the conversation on | Support that moves from topic to topic |
| Pipeline | The code | Steps that are always the same |
| Evaluator with optimizer | A second agent judges the first | Work with clear quality criteria |
| Group chat | A moderator, or turns | Discussing alternatives. Hard to limit |

## When is a team worth it?

Measured on 22 December 2026 with `company-agent compare --runs 2`: three questions, two runs each, averages per answer.

| | One agent (Opus) | Team (Opus and Sonnet) |
|---|---|---|
| Expected facts found | 30 of 30 | 30 of 30 |
| Seconds | 27 | 66 |
| Model calls | 2.7 | 11.2 |
| Failed lookups | 0.0 | 0.2 |
| Tokens read | 36,070 | 75,242 |
| Tokens written | 2,829 | 11,248 |
| At API prices | $0.16 | $0.36 |

**On this demo, one agent is the better choice.** It finds the same facts, more than twice as fast and for less than half the price. The simpler model does not make the team cheaper, because the team makes four times as many calls and writes every fact twice: once in a report and once in the answer.

This is a small measurement. The mock files are short, there are only 25 tools, and everything ran through Claude Code, which adds a start-up time to every model call. A team should do better when:

- there are too many tools for one agent to choose from,
- files or web pages are so long that they fill the context,
- agents must not share access, for example web and internal data,
- different people build and test the parts.

### What the measurements taught

1. **First run: 74 seconds, $0.49.** The people specialist asked for the leave balance of every colleague and was refused each time.
2. **Lower effort and "stop when you can answer the task": 62 seconds, $0.37.** Cheaper, but the refused lookups were still there. The steps on the page showed it, the numbers did not.
3. **The real cause was in the task and in the tool.** The coordinator asked whether each absence was "approved or still pending", and the tool did not say who may use it. The tool descriptions now say so. Refused lookups are almost gone, but the time is about the same.

So: read the tasks and steps, not only the totals, and describe the limits of a tool in the tool itself. The coordinator still asks for more than a question needs, which is the next thing to improve.

The first run also reported two missing facts that were in the answers in other words, so the patterns were too narrow. Read the answers too: `--save answers.md`.

## Try it yourself

1. **Change who knows what.** Move `tma` from `projects` to a new specialist `time` in `config/team.toml`. No code changes. What happens to questions about progress *and* hours?
2. **Remove a specialist.** Delete `[specialists.files]`. The coordinator gets the OneDrive tools itself. A mix like this is often the best design.
3. **Change the models.** Set `COMPANY_AGENT_SPECIALIST_MODEL=claude-haiku-5-5` and run `uv run company-agent compare`. Which facts disappear first?
4. **Measure only the architecture.** Set `COMPANY_AGENT_SPECIALIST_MODEL=claude-opus-5-6`, so that all agents use the same model.
5. **Break the report.** Remove the section "The report" from the specialist's instructions in `agent/prompt.py` and compare again.
