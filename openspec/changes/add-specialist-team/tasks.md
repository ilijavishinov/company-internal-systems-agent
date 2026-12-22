# Tasks

## 1. Team

- [x] 1.1 Team definition in `config/team.toml`, every tool with exactly one owner; `pytest tests/test_team.py -k owner`
- [x] 1.2 Instructions for the coordinator and the specialists; `pytest tests/test_team.py -k one_answer`
- [x] 1.3 A simpler model for specialists; `pytest tests/test_team.py -k simpler_model`

## 2. Graph

- [x] 2.1 Tasks as `Send`, specialists as subgraphs at the same time; `pytest tests/test_team.py -k "one_answer or same_time"`
- [x] 2.2 Borders between agents; `pytest tests/test_team.py -k "own_area or permissions"`
- [x] 2.3 Approvals inside specialists, several at once, also after a restart; `pytest tests/test_team.py -k "decisions or waits"`
- [x] 2.4 Failures and interruptions; `pytest tests/test_team.py -k "failed or interruption"`
- [x] 2.5 Mode stored with the conversation, older conversations included; `pytest tests/test_team.py -k "mode or before"`

## 3. Interface

- [x] 3.1 Mode, tasks, reports and usage in the API and on the page; `pytest tests/test_web_app.py -k mode` and `pytest -m browser -k team`
- [x] 3.2 `--mode` and team member in the command line; `uv run company-agent tools`
- [x] 3.3 Comparison of both modes; `pytest tests/test_compare.py`

## 4. Whole system

- [x] 4.1 The live questions in both modes; `pytest -m live`
- [x] 4.2 Comparison with the real models, results in `docs/multi-agent.md`
- [x] 4.3 README, overview in Macedonian and review notes

## Workflow follow-up

- The owner reviews `REVIEW.md` and `docs/multi-agent.md`.
- After approval: `openspec archive build-company-agent`, then `openspec archive add-specialist-team`.
