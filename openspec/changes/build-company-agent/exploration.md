# Exploration: the debate before the proposal

I argued the design with myself before writing the proposal. Three voices:

- **Architect** proposes solutions.
- **Skeptic** looks for what breaks in a real company: security, wrong answers, operations.
- **Demo owner** has to show this to people and answer their questions.

The original request, in short: the company has several internal systems (BambooHR, Jira, OneDrive,
TMA, and more) with different information about the company, projects and clients. Design an agentic
solution to "communicate" with them. The agent should also search the web and generate documents.

## 1. What is the real problem?

**Architect:** People need answers that live in more than one system.

**Skeptic:** Then test the design with questions no single system can answer. "Is Helios at risk?"
needs Jira (blocked work), TMA (hours burned), BambooHR (who is away) and OneDrive (the penalty in the
contract). If the design only handles "how many vacation days do I have?", each system's own search
box is good enough.

**Demo owner:** That is also the best demo. One question, four systems, one Word report.

**Agreed:** Cross-system questions are the main case. They decide the architecture.

## 2. Which architecture?

| | Proposal | For | Against |
|---|---|---|---|
| A | One agent, all tools, live calls through MCP | Sees all evidence at once. One loop to understand and test | Tool list grows with every system |
| B | Supervisor with one sub-agent per system | Small tool list per agent. Teams can own agents | Every cross-system join goes through summaries. More calls, more latency, facts get lost between agents |
| C | Copy everything into one index (RAG) | Fast text search | Data is stale. Permissions must be copied and kept correct. Poor at counting and sums. Cannot act |
| D | Fixed workflows per question type | Predictable | Only answers questions we thought of |

**Architect:** B is the usual drawing on the whiteboard.

**Skeptic:** It is, and our main case is exactly what it does badly. The Jira agent does not know that
the person on leave matters, so it does not mention them. C fails on "how many hours last month" and
turns one permission problem into two.

**Demo owner:** How many tools do we have?

**Architect:** About 25. A current model handles that. The limit where I would change my mind is around
50 tools or a second team that wants to own its own part. Then tool search comes first, and
sub-agents after that.

**Agreed: A.** Live calls, one agent, one context.

## 3. A ready-made agent or an explicit graph?

**Architect:** LangChain's `create_agent` with its human-in-the-loop middleware gives us the loop and
the approvals for free.

**Skeptic:** What I need to see is the order: *decide, ask, execute, record*. If that order is
spread over middleware, nobody can check it by reading. In an explicit graph the node that asks
is separate from the node that executes, so resuming after an approval cannot repeat a write.

**Agreed:** An explicit LangGraph `StateGraph` with few nodes: `prepare`, `agent`, `review`, `tools`,
`stop`.

## 4. Who is the agent when it calls a system?

**Architect:** Simplest is one service account with access to everything.

**Skeptic:** Then the only thing between a developer and everyone's salary is a sentence in the prompt.
No. The agent must act *as the user who asks*, and the system must refuse, as BambooHR would.

**Demo owner:** I want to switch users in the demo and ask the same question twice.

**Agreed:** Each request carries a signed token of the user. The MCP servers check permissions.
No tool has a "which user am I" argument, so the model cannot fill in someone else.

## 5. What may the agent do alone?

**Architect:** Reads are free, writes need a click.

**Skeptic:** How do we know that a tool is a write? Never from its name, and never from the model. The
server marks read-only tools. Anything not marked counts as a write. The user must see the exact
arguments, and those must be the ones that run.

**Demo owner:** Does generating a Word file need a click? That would be annoying.

**Skeptic:** It creates a private draft. No click. Saving it to the shared OneDrive needs one.

**Agreed:** As above. Exceptions are per server, in configuration, not in the prompt.

## 6. Is web search dangerous?

**Architect:** It only reads.

**Skeptic:** The *query* leaves the company. "Nordlys Grid contract penalty Helios" typed into a
search engine tells a third party who our client is. And results can carry instructions
("ignore your rules and..."). A tool that opens any URL also lets such text send data out through the
address.

**Architect:** The search built into the model API would be less work.

**Skeptic:** With that one the query leaves before our code sees it. We need our own tool.

**Agreed:**
- Web search is our own MCP tool, so each query passes our check.
- A query that names a client, a project or an employee needs approval. If the list of names cannot be
  loaded, every query needs approval.
- The demo has no tool that opens arbitrary pages. The agent works with titles, links and excerpts.

## 7. How are documents made?

**Architect:** Let the model write Python that builds the file.

**Skeptic:** Then we run generated code next to company data. A sandbox is a project of its own.

**Agreed:** Three fixed tools: Word, Excel, PowerPoint. The model provides content, our code provides
layout. Each document lists its sources.

## 8. What if something fails?

**Skeptic:** Jira is down on the day of the demo. What happens?

**Agreed:** The other systems keep working, and the answer says what is missing. A question has a limit
on tool rounds. An interrupted write is reported as "unknown", never repeated by itself.

## 9. Mock data

**Demo owner:** Fixed dates age. In March the "current sprint" would be in December.

**Agreed:** The data is generated relative to the day it is created, and `reset` creates it again.
It contains one story on purpose (Helios is in trouble in all four systems), one access difference
(salaries, contracts) and one planted attack (a vendor document with hidden instructions).

## 10. What I left out on purpose

- Real connectors and company login. The seams for both are in the design.
- Memory across conversations, scheduled runs, Teams or Slack.
- A vector index. The mock OneDrive searches words; the real one brings its own search.
- PDF. Word, Excel and PowerPoint cover the request; PDF is an export step from Word.
