# Tasks

All tasks are done. The command after each task proves it. Without `-m`, `pytest` needs no model and no network.

## 1. Project and mock company

- [x] 1.1 Create the Python project with settings and `config/systems.toml`; `uv run mypy` and `uv run ruff check .` pass
- [x] 1.2 Create the invented company and the connected data, relative to today; `pytest tests/test_systems.py -k "helios or agree or reset or age"`

## 2. Mock systems as MCP servers

- [x] 2.1 Tokens per person and system, refused when missing, expired, forged or for another system; `pytest tests/test_permissions.py -k token`
- [x] 2.2 BambooHR with leave, absences and compensation; `pytest tests/test_systems.py -k leave` and `pytest tests/test_permissions.py -k "compensation or absence or balance"`
- [x] 2.3 Jira with search, summary and changes; `pytest tests/test_systems.py -k "issue or overdue or status"`
- [x] 2.4 OneDrive with hidden restricted files; `pytest tests/test_permissions.py -k file`
- [x] 2.5 TMA with budgets, reports and logging hours; `pytest tests/test_systems.py -k hours` and `pytest tests/test_permissions.py -k "money or hours"`
- [x] 2.6 Web search with two providers; `pytest tests/test_web_search.py -k "failed or address"`
- [x] 2.7 Word, Excel and PowerPoint; `pytest tests/test_documents.py`
- [x] 2.8 Commands to run the servers alone and to list the tools; `uv run company-agent tools`

## 3. Agent

- [x] 3.1 Load the tools of all systems for one person and leave out what is down; `pytest tests/test_agent.py -k "missing_system or removed or disappears"`
- [x] 3.2 Approval policy, closed by default; `pytest tests/test_agent.py -k mark`
- [x] 3.3 Name check for web queries in Latin and Cyrillic script; `pytest tests/test_web_search.py`
- [x] 3.4 Graph with separate steps for asking and executing; `pytest tests/test_agent.py -k "change or decision or approval or execution"`
- [x] 3.5 Limit of tool rounds, refused and cut-off replies; `pytest tests/test_agent.py -k "rounds or cut_off"`
- [x] 3.6 Append-only conversation, restart, and recovery without repeating a change; `pytest tests/test_agent.py -k "append or restart or interrupted"`
- [x] 3.7 Record of every tool call; checked in `pytest tests/test_agent.py -k "approval or rejected"`
- [x] 3.8 Claude through the API and through Claude Code; `pytest tests/test_claude_code.py`

## 4. Interface

- [x] 4.1 API with private conversations and downloads; `pytest tests/test_web_app.py`
- [x] 4.2 Page with steps, approvals, files and safe text; `pytest -m browser`
- [x] 4.3 Command line with approvals; `uv run company-agent ask "Which project is most at risk?" --as ana`
- [x] 4.4 README, overview in Macedonian and review notes; the commands in them were run as written

## 5. Whole system

- [x] 5.1 Six questions to the real model, including the planted instructions; `pytest -m live`
- [x] 5.2 The real application in a browser with the real model: Word, PowerPoint and Excel files created and inspected, Excel totals compared with the TMA data

## Workflow follow-up

- The owner works through `REVIEW.md` and approves or asks for changes.
- After approval: `openspec archive build-company-agent`, which moves the specs to `openspec/specs/`.
