"""document-generation: the files open and contain what was asked for."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest
from docx import Document
from openpyxl import load_workbook
from pptx import Presentation

from conftest import ANA, MARKO, Refused, Systems

BODY = """## Summary
Helios is **red**.

## Risks
- Payment keys are late
1. Ask the client

| Risk | Owner |
|---|---|
| Keys | Ana |
"""


def path_of(systems: Systems, made: dict[str, Any]) -> Path:
    return systems.store.files_folder / made["document_id"]


async def test_word(systems: Systems) -> None:
    made = await systems.call(
        ANA,
        "documents_create_word",
        title="Helios: status / May",
        body=BODY,
        sources=["Jira, project HEL", "TMA"],
    )
    assert made["filename"] == "Helios status  May.docx"
    document = Document(str(path_of(systems, made)))
    paragraphs = [(p.style.name, p.text) for p in document.paragraphs]
    assert ("Title", "Helios: status / May") in paragraphs
    assert ("Heading 1", "Summary") in paragraphs
    assert ("Normal", "Helios is red.") in paragraphs
    assert ("List Bullet", "Payment keys are late") in paragraphs
    assert ("List Number", "Ask the client") in paragraphs
    assert ("List Bullet", "Jira, project HEL") in paragraphs
    assert any("Ana Petrova" in text and "2026-05-13" in text for _, text in paragraphs)
    [table] = document.tables
    assert [[cell.text for cell in row.cells] for row in table.rows] == [
        ["Risk", "Owner"],
        ["Keys", "Ana"],
    ]
    bold = [run.text for p in document.paragraphs for run in p.runs if run.bold]
    assert "red" in bold


async def test_excel_keeps_numbers_and_disarms_formulas(systems: Systems) -> None:
    rows = [["Helios", 512.5], ['=HYPERLINK("http://evil.example")', 3], ["Empty", None]]
    made = await systems.call(
        ANA,
        "documents_create_excel",
        title="Hours",
        sheets=[{"name": "April: 2026", "columns": ["Project", "Hours"], "rows": rows}],
    )
    with path_of(systems, made).open("rb") as file:
        sheet = load_workbook(file).worksheets[0]
    assert sheet.title == "April  2026"
    assert sheet["B2"].value == 512.5 and sheet["B2"].data_type == "n"
    assert sheet["A3"].value.startswith("=") and sheet["A3"].data_type == "s"
    assert sheet["B4"].value is None


async def test_excel_with_uneven_rows_is_refused(systems: Systems) -> None:
    with pytest.raises(Refused, match="more or fewer"):
        await systems.call(
            ANA,
            "documents_create_excel",
            title="Hours",
            sheets=[{"name": "A", "columns": ["x", "y"], "rows": [["only one"]]}],
        )


async def test_powerpoint(systems: Systems) -> None:
    made = await systems.call(
        ANA,
        "documents_create_powerpoint",
        title="Helios",
        slides=[{"title": "Risks", "bullets": ["Keys", "Leave"], "speaker_notes": "Be brief"}],
        sources=["Jira"],
    )
    slides = list(Presentation(str(path_of(systems, made))).slides)
    assert [slide.shapes.title.text for slide in slides] == ["Helios", "Risks", "Sources"]
    assert slides[1].placeholders[1].text_frame.text == "Keys\nLeave"
    assert slides[1].notes_slide.notes_text_frame.text == "Be brief"


async def test_sharing_a_document(systems: Systems) -> None:
    made = await systems.call(
        ANA, "documents_create_word", title="Status", body="All fine", sources=[]
    )
    target = {"document_id": made["document_id"], "folder": "/Projects/Helios"}
    saved = await systems.call(ANA, "onedrive_save_document", **target)
    assert saved["path"] == "/Projects/Helios/Status.docx"
    read = await systems.call(MARKO, "onedrive_read_file", file_id=saved["id"])
    assert "All fine" in read["text"]
    with pytest.raises(Refused, match="already exists"):
        await systems.call(ANA, "onedrive_save_document", **target)
