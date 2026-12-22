# Spec Delta

## Purpose

Defines how the company systems are offered to the assistant, so that each mock can be replaced by the real system without changing the assistant.

## ADDED Requirements

### Requirement: Each system is an MCP server
BambooHR, Jira, OneDrive, TMA, web search and document generation SHALL each be available as a separate MCP server that any MCP client with a valid token can use.

#### Scenario: Other client
- **WHEN** another MCP client connects to the Jira server with a valid token
- **THEN** it can list and call the Jira tools

### Requirement: Systems are configured, not coded
The address, the display name and the approval rule of each system SHALL be configuration. Adding, removing or replacing a system MUST NOT need a change in the assistant.

#### Scenario: System removed from the configuration
- **WHEN** a system is removed from the configuration and the application is restarted
- **THEN** the assistant works with the remaining systems

### Requirement: People and absences
The BambooHR server SHALL offer employee search, employee details, who is away in a period, leave balance, compensation, and a request for leave.

#### Scenario: Who is away
- **WHEN** a period is given
- **THEN** each approved absence that overlaps the period is returned with the person and the dates

### Requirement: Projects and issues
The Jira server SHALL offer project list, project summary, issue search, issue details, creating an issue, commenting, and changing status.

#### Scenario: Overdue issues
- **WHEN** issues are searched with the overdue filter
- **THEN** only unfinished issues with a due date before today are returned, with the total number of matches

#### Scenario: Status change that the workflow does not allow
- **WHEN** an issue is moved to a status that does not exist
- **THEN** the change is refused and the allowed values are named

### Requirement: Files
The OneDrive server SHALL offer folder listing, full-text search, reading a file, and saving a generated document.

#### Scenario: Search
- **WHEN** a word from the text of a file is searched
- **THEN** the file is returned with an excerpt around the match

### Requirement: Time and budgets
The TMA server SHALL offer projects with their clients, hours reports grouped by person, project, or week, budget use, and logging hours.

#### Scenario: Hours report
- **WHEN** a report for a period grouped by project is requested
- **THEN** the hours per project and the total are returned

#### Scenario: Invalid entry
- **WHEN** hours are logged for a future date, an unknown project, or above 24 hours in one day
- **THEN** the entry is refused with the reason

### Requirement: Mock data is recent and connected
The mock data SHALL be created relative to the current day, and the same people, clients and projects SHALL appear in all systems.

#### Scenario: Reset
- **WHEN** the data is reset
- **THEN** all systems contain current dates again and earlier demo changes are gone
