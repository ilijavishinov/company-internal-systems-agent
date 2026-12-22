# Tasks

## 1. Recording

- [x] 1.1 Trace store with steps, contents and an option without contents; `pytest tests/test_trace.py -k contents`
- [x] 1.2 Recording of agents, model calls, tool calls and approvals, continued after a decision and a restart; `pytest tests/test_trace.py -k approval`
- [x] 1.3 Failures and interruptions; `pytest tests/test_trace.py -k "broken or interrupted or every_question"`

## 2. Panel

- [x] 2.1 API for steps and their contents, private to the person; `pytest tests/test_trace.py -k approval`
- [x] 2.2 Map, timeline, numbers, contents and replay, light and dark; `pytest -m browser -k observing`
- [x] 2.3 Waiting for a person on the map; `pytest -m browser -k at_work`

## 3. Around it

- [x] 3.1 `serve --port 0` on free ports; started and opened by hand
- [x] 3.2 README, guide and review notes
- [x] 3.3 A real question observed with the real models

## Workflow follow-up

- After approval of the two earlier changes: `openspec archive add-observability`.
