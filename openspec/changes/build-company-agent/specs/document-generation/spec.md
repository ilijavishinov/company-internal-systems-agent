# Spec Delta

## Purpose

Turns findings into files that people can edit and share: Word, Excel and PowerPoint.

## ADDED Requirements

### Requirement: Generate Office files
The assistant SHALL be able to create Word, Excel and PowerPoint files from content it provides.

#### Scenario: Report
- **WHEN** a person asks for a status report in Word
- **THEN** a .docx file with title, headings, paragraphs, lists and tables is created

#### Scenario: Numbers
- **WHEN** a table is written to Excel
- **THEN** numbers are stored as numbers, so that they can be summed

#### Scenario: Text that looks like a formula
- **WHEN** a cell text starts with "="
- **THEN** it is stored as text and is not calculated

### Requirement: Documents name their sources
Each Word and PowerPoint document SHALL end with the list of sources and the person and date it was made for.

#### Scenario: Report from three systems
- **WHEN** the assistant creates a report and names three sources
- **THEN** the three sources are listed in the file

### Requirement: Drafts are private
A generated file SHALL be a private draft that the person can download. It is saved to OneDrive only as an approved action.

#### Scenario: Download
- **WHEN** a document was created
- **THEN** the person who asked can download it, and nobody else can

#### Scenario: Share
- **WHEN** the person asks to save the document in a OneDrive folder
- **THEN** the action waits for approval and the file appears in the folder after it
