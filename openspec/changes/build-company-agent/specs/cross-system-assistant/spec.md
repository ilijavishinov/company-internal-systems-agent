# Spec Delta

## Purpose

Lets a person ask a question in plain language and get one answer that joins facts from several company systems, with sources and without invented facts.

## ADDED Requirements

### Requirement: Answers join several systems
The assistant SHALL answer a question by reading as many of the available systems as the question needs, in one conversation turn.

#### Scenario: Question that needs several systems
- **WHEN** a person asks which colleagues are away next week and what urgent work they have
- **THEN** the assistant reads the absences from BambooHR and the issues from Jira, and gives one combined answer

#### Scenario: Follow-up question
- **WHEN** a person asks "and who could take over?" after an earlier answer
- **THEN** the assistant uses the earlier conversation to understand the question

### Requirement: Sources are visible
Every answer based on a system SHALL show which systems were read. This list MUST come from the calls that were made, not from the model's own statement.

#### Scenario: Answer from two systems
- **WHEN** an answer used Jira and TMA
- **THEN** the person sees Jira and TMA listed as sources of that answer

#### Scenario: Call that failed
- **WHEN** a call to a system failed or was refused
- **THEN** that call does not add the system to the sources

### Requirement: Gaps are stated
When a system is unavailable or refuses access, the assistant SHALL be told so, and SHALL answer from what remains and name what is missing.

#### Scenario: One system is down
- **WHEN** Jira cannot be reached and a person asks about project status
- **THEN** the assistant answers from the other systems and says that Jira was not available

### Requirement: Work per question is limited
The assistant SHALL stop calling tools after a configured number of rounds for one question and answer with what it has.

#### Scenario: Limit reached
- **WHEN** the assistant reaches the limit and asks for another tool
- **THEN** the tool does not run and the assistant is asked to answer with the facts it has

#### Scenario: Limit ignored
- **WHEN** the assistant still asks for a tool after that
- **THEN** the turn ends with a message that the limit was reached

### Requirement: Conversations survive a restart
The system SHALL keep conversations, including one that waits for an approval, when it is restarted.

#### Scenario: Restart while an approval is open
- **WHEN** the system restarts while an action waits for approval
- **THEN** the person can open the conversation and decide

### Requirement: Interrupted work is not repeated
When a turn was cut off after a tool call was requested and before its result was recorded, the system SHALL report the result of that call as unknown and MUST NOT run it again by itself.

#### Scenario: Crash during a write
- **WHEN** the system stopped while logging hours and the person sends a new message
- **THEN** the assistant learns that the outcome is unknown and must be checked, and no second entry is written
