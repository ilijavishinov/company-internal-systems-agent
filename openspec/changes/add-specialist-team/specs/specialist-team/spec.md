# Spec Delta

## Purpose

Lets a coordinator answer with the help of read-only specialists, each with its own area and its own tools, and makes this way of working comparable with a single agent.

## ADDED Requirements

### Requirement: The coordinator delegates lookups
In team mode the coordinator SHALL get facts from company systems and the web only by giving tasks to specialists.

#### Scenario: Question about two areas
- **WHEN** a person asks who is away next week and what urgent work they have
- **THEN** the coordinator gives tasks to the people specialist and the projects specialist and joins their reports

#### Scenario: Coordinator tries a lookup itself
- **WHEN** the coordinator calls a tool that belongs to a specialist
- **THEN** the tool does not run and the coordinator is told that it is not available to it

### Requirement: Independent tasks run at the same time
Tasks that the coordinator gives in one step SHALL run at the same time, and the coordinator SHALL continue when all of them are finished.

#### Scenario: Two tasks in one step
- **WHEN** the coordinator gives one task to each of two specialists
- **THEN** the second starts before the first is finished, and the coordinator receives both reports together

### Requirement: A specialist has only its own tools
A specialist SHALL be able to use only the read-only tools of the systems in its area. This MUST hold even when the model asks for another tool.

#### Scenario: Web specialist asks for an internal tool
- **WHEN** the web specialist calls a Jira tool
- **THEN** the tool does not run

#### Scenario: Projects specialist asks for a change
- **WHEN** the projects specialist calls the tool that creates an issue
- **THEN** the tool does not run and nobody is asked for approval

### Requirement: Specialists see only their task
A specialist SHALL receive the task, the date and the person it works for, but not the conversation or other reports. Only its final report SHALL reach the coordinator.

#### Scenario: Long file
- **WHEN** the files specialist reads a long file
- **THEN** the coordinator receives the report and not the text of the file

### Requirement: The rules are the same as for a single agent
Permissions, approvals, limits and the record of tool calls SHALL apply to every agent of the team. The record SHALL name the agent.

#### Scenario: Web search with a client name
- **WHEN** the web specialist wants to search for a client's name
- **THEN** the person is asked, the other specialists' finished work is kept, and the search runs only after approval

#### Scenario: Two agents wait at once
- **WHEN** two web tasks both wait for approval
- **THEN** the person decides on each one, and each specialist receives its own decision

#### Scenario: Salary of a colleague
- **WHEN** a developer's coordinator asks the people specialist for a colleague's salary
- **THEN** BambooHR refuses, as it does for a single agent

### Requirement: A failed specialist does not stop the team
When a specialist fails or has no available system, the coordinator SHALL be told and SHALL continue with the others.

#### Scenario: Specialist fails
- **WHEN** the model call of one specialist fails
- **THEN** the other reports still arrive and the coordinator learns which one is missing

### Requirement: Mode belongs to the conversation
The person SHALL be able to choose the mode for a new conversation. An existing conversation MUST keep its mode.

#### Scenario: Default changes
- **WHEN** a conversation began with a single agent and the person now chooses the team
- **THEN** the old conversation continues with the single agent and the next new one uses the team

### Requirement: Teamwork is visible
The page SHALL show each task under the specialist that got it, with the calls that the specialist made, also when an old conversation is opened.

#### Scenario: Open an old conversation
- **WHEN** a person opens a conversation answered by the team
- **THEN** the tasks and the calls inside them are shown

### Requirement: The team is configured
Names, areas and descriptions of specialists SHALL be configuration. Read-only tools of a system that no specialist covers SHALL go to the coordinator, so that no system becomes unreachable.

#### Scenario: System without a specialist
- **WHEN** a system is connected and no specialist covers it
- **THEN** the coordinator can use its tools directly

#### Scenario: System with two specialists
- **WHEN** two specialists claim the same system
- **THEN** the application refuses to start and names the system

### Requirement: Compare both modes
The system SHALL be able to ask both modes the same questions and report, for each, the expected facts that were found, time, model calls and tokens.

#### Scenario: Comparison
- **WHEN** the comparison is started
- **THEN** it says how many answers it will request before it starts, and shows both modes side by side with the number of runs
