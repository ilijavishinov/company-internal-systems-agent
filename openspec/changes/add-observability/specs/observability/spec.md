# Spec Delta

## Purpose

Makes visible how an answer came about: which agent did what, when, with which input and at what cost.

## ADDED Requirements

### Requirement: Every question leaves a trace
The system SHALL record each question as one trace with a step for every agent, model call, tool call and approval. Each step SHALL have its parent, start, end and outcome. Model calls SHALL also have the model and its usage.

#### Scenario: Question answered by a team
- **WHEN** two specialists each make a model call and a tool call
- **THEN** the trace contains both specialists, and their calls are recorded under them

#### Scenario: Refused lookup
- **WHEN** a system refuses a tool call
- **THEN** the step is marked as not completed and contains the refusal

### Requirement: Waiting for the person is visible
Time in which an agent waits for a decision SHALL be a step of its own, and MUST NOT count as work of the agents.

#### Scenario: Approval after a while
- **WHEN** a person approves an action after one minute, even after a restart of the application
- **THEN** the trace continues, the approval step lasts one minute, and nothing appears twice

### Requirement: Input and output of a step can be read
The system SHALL show for a model call its instructions, all messages, the tool names and the reply. For a tool call it SHALL show arguments, result and decision.

#### Scenario: What did the specialist know?
- **WHEN** a person opens the first model call of a specialist
- **THEN** its instructions and its task are shown exactly as they were sent

### Requirement: The panel follows the work
While a question is answered, the page SHALL show which agents and systems are active, and add steps to the timeline as they begin and end.

#### Scenario: Two specialists at once
- **WHEN** two specialists work at the same time
- **THEN** both are shown as active on the map and their bars overlap in the timeline

### Requirement: A finished question can be replayed
The person SHALL be able to move through the time of a finished question and see on the map what was active at that moment.

#### Scenario: Replay
- **WHEN** the person starts the replay
- **THEN** map and timeline show the course of the question from its start, faster than it happened

### Requirement: Traces are private and optional
A trace SHALL be readable only by the person who asked. It MUST be possible to turn off the recording of contents and keep only names, times and usage.

#### Scenario: Trace of someone else
- **WHEN** a person requests the trace of another person's conversation
- **THEN** the answer is the same as for a conversation that does not exist

#### Scenario: Contents turned off
- **WHEN** the recording of contents is turned off
- **THEN** no instruction, question, argument or result is stored in the trace

### Requirement: Recording does not disturb the answer
A failure while recording MUST NOT stop or change an answer.

#### Scenario: Database not writable
- **WHEN** a step cannot be recorded
- **THEN** the question is answered and the failure is in the log

#### Scenario: Interrupted question
- **WHEN** the application stops while a question is answered
- **THEN** the open steps are shown as interrupted, and not as still running
