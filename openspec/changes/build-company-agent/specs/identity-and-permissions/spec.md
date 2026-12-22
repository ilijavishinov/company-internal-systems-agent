# Spec Delta

## Purpose

Makes sure that the assistant can never see or do more than the person who asks, and that it is possible to check later what it did.

## ADDED Requirements

### Requirement: The assistant acts as the person who asks
Every call to a system SHALL carry a signed, short-lived proof of who is asking, valid for that one system. A system MUST refuse calls without it.

#### Scenario: No proof
- **WHEN** a system is called without a token, with a wrong signature, or with a token for another system
- **THEN** the call is refused

#### Scenario: The model tries to choose the person
- **WHEN** the model asks for "my" data or logs hours
- **THEN** the person comes from the token, and no tool argument can replace that person

### Requirement: Compensation is restricted
The system SHALL show compensation only to the person concerned, to HR, and to the chief executive.

#### Scenario: Developer asks for a colleague's salary
- **WHEN** a developer asks what a colleague earns
- **THEN** BambooHR refuses, and no amount reaches the assistant

#### Scenario: HR asks
- **WHEN** an HR manager asks for the same salary
- **THEN** the amount is returned

### Requirement: Reasons for absence are restricted
The system SHALL show the type of an absence only to the person concerned, their manager, HR and the chief executive. Others SHALL see only that the person is away.

#### Scenario: Colleague is on sick leave
- **WHEN** a developer asks who is away
- **THEN** the colleague is listed as away without the reason

### Requirement: Files follow their permissions
OneDrive SHALL list, find and open only files the person may read. A restricted file MUST look the same as a file that does not exist.

#### Scenario: Search without access
- **WHEN** a developer searches for a word that occurs only in a client contract they may not read
- **THEN** the search returns nothing and does not hint at the file

### Requirement: Time and money follow project roles
TMA SHALL show hours of individual people only to that person, to the manager of the project, to HR and to the chief executive. Rates and amounts SHALL be shown only to the project's manager and the chief executive.

#### Scenario: Developer asks for the project budget
- **WHEN** a developer asks for the budget of a project
- **THEN** hours are shown and amounts of money are not

#### Scenario: Developer asks for hours per person
- **WHEN** a developer requests a report grouped by person
- **THEN** only their own hours are returned, and the result says that it is limited

### Requirement: Conversations and documents are private
A person SHALL only open their own conversations and generated documents.

#### Scenario: Conversation of someone else
- **WHEN** a person requests a conversation or document that belongs to someone else
- **THEN** the answer is the same as for one that does not exist

### Requirement: Tool calls are recorded
The system SHALL record each tool call with time, person, conversation, tool, arguments, decision and outcome.

#### Scenario: Rejected action
- **WHEN** a person rejects an action
- **THEN** the record shows the action, who rejected it, and that it did not run
