# Spec Delta

## Purpose

Adds public information to answers while keeping internal names from leaving the company unnoticed.

## ADDED Requirements

### Requirement: Search the web
The assistant SHALL be able to search the web and get titles, addresses and excerpts.

#### Scenario: Public question
- **WHEN** a person asks about a public topic that no company system covers
- **THEN** the assistant searches the web and links the pages it used

#### Scenario: Provider fails
- **WHEN** the search provider does not answer
- **THEN** the assistant learns that the search failed and does not present results

### Requirement: Internal names need approval
A query that contains the name of a client, an internal project or an employee SHALL wait for approval, in Latin or Macedonian Cyrillic script, and the person SHALL see which name caused it.

#### Scenario: Query with a client name
- **WHEN** the assistant wants to search for news about a client
- **THEN** the person sees the query and the client name, and it is sent only after approval

#### Scenario: Query without internal names
- **WHEN** the query contains no internal name
- **THEN** it is sent without asking

#### Scenario: Names cannot be loaded
- **WHEN** the list of internal names is not available
- **THEN** every web search needs approval

### Requirement: No free access to addresses
The assistant SHALL NOT have a way to open an arbitrary web address.

#### Scenario: Result tells the assistant to open an address
- **WHEN** a web result asks the assistant to open an address that contains company data
- **THEN** no tool exists that could do it
