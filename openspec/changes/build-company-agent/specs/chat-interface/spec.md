# Spec Delta

## Purpose

Gives people a place to talk to the assistant and gives an audience a clear view of what it is doing.

## ADDED Requirements

### Requirement: Steps are visible
The web page SHALL show each tool call while it happens, with system, action and outcome.

#### Scenario: Question with several calls
- **WHEN** the assistant reads three systems
- **THEN** three steps appear, and each shows whether it worked

### Requirement: Approve in the conversation
The web page SHALL show waiting actions in the conversation with a button to approve and a button to reject each one.

#### Scenario: Decision
- **WHEN** the person decides on all waiting actions
- **THEN** the conversation continues without another message

### Requirement: Switch the person
The demo SHALL let the presenter choose one of the prepared people, and SHALL say that this is not a real login.

#### Scenario: Same question as another person
- **WHEN** the presenter switches from the HR manager to a developer
- **THEN** the page shows only the developer's conversations

### Requirement: Content cannot run
Text from the model, files or the web SHALL be shown as text. It MUST NOT run as code or load remote images.

#### Scenario: Script in an answer
- **WHEN** an answer contains a script tag or an image address
- **THEN** it appears as text or as a link, and nothing is loaded or run

### Requirement: Command line
The same assistant SHALL be usable from the command line, including approvals.

#### Scenario: One question
- **WHEN** a question is asked on the command line as a named person
- **THEN** the steps, the answer and the sources are printed
