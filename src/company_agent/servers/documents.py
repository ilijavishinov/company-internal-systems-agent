"""Creates Word, Excel and PowerPoint files as private drafts."""

from __future__ import annotations

import re
import secrets
from collections.abc import Callable
from pathlib import Path
from typing import Any

from fastmcp import FastMCP
from pydantic import BaseModel, Field

from company_agent.mock.people import COMPANY
from company_agent.servers import office
from company_agent.servers.common import WRITE, Refusal, ServerContext, current_person, new_server


class Sheet(BaseModel):
    """One sheet of an Excel file."""

    name: str = Field(description="Name of the sheet, at most 31 characters")
    columns: list[str]
    rows: list[list[str | float | int | None]] = Field(description="Values in column order")


class Slide(BaseModel):
    """One slide of a presentation."""

    title: str
    bullets: list[str] = Field(description="Three to six short points")
    speaker_notes: str = ""


def create(context: ServerContext) -> FastMCP:
    server = new_server("documents", "Documents", context)
    store = context.store

    def save(
        title: str, extension: str, text: str, write: Callable[[Path], None]
    ) -> dict[str, Any]:
        person = current_person()
        if not title.strip():
            raise Refusal("title must not be empty.")
        document_id = f"D-{secrets.token_hex(6)}"
        name = re.sub(r"[^\w \-]", "", title).strip()[:80] or "Document"
        filename = f"{name}.{extension}"
        store.files_folder.mkdir(parents=True, exist_ok=True)
        write(store.files_folder / document_id)
        with store.change("documents") as state:
            state["documents"][document_id] = {
                "owner": person.email,
                "filename": filename,
                "created": context.today().isoformat(),
                "text": text,
            }
        return {"document_id": document_id, "filename": filename}

    def made_for() -> str:
        person = current_person()
        return f"Prepared for {person.name}, {COMPANY}, on {context.today().isoformat()}."

    @server.tool(annotations=WRITE)
    def documents_create_word(title: str, body: str, sources: list[str]) -> dict[str, Any]:
        """Create a Word document. The person gets it as a private download.

        body: Markdown with ## headings, paragraphs, - or 1. lists, **bold** and | tables |.
        Do not repeat the title in it. sources: what the facts come from, for example
        "Jira, project HEL" or a web address. They are added at the end.
        """
        text = f"# {title}\n\n{body}\n\nSources: {'; '.join(sources)}"
        return save(
            title,
            "docx",
            text,
            lambda path: office.write_word(path, title, body, sources, made_for()),
        )

    @server.tool(annotations=WRITE)
    def documents_create_excel(title: str, sheets: list[Sheet]) -> dict[str, Any]:
        """Create an Excel file. Write numbers as numbers, without units, so they can be summed."""
        if not sheets:
            raise Refusal("At least one sheet is needed.")
        for sheet in sheets:
            if any(len(row) != len(sheet.columns) for row in sheet.rows):
                raise Refusal(
                    f"In sheet '{sheet.name}' a row has more or fewer values than columns."
                )
        tables = [(sheet.name, sheet.columns, sheet.rows) for sheet in sheets]
        text = "\n\n".join(
            "\n".join([f"## {name}", " | ".join(columns)])
            + "\n"
            + "\n".join(" | ".join("" if v is None else str(v) for v in row) for row in rows)
            for name, columns, rows in tables
        )
        return save(title, "xlsx", text, lambda path: office.write_excel(path, tables))

    @server.tool(annotations=WRITE)
    def documents_create_powerpoint(
        title: str, slides: list[Slide], sources: list[str]
    ) -> dict[str, Any]:
        """Create a PowerPoint presentation. A title slide and a slide with sources are added."""
        if not slides:
            raise Refusal("At least one slide is needed.")
        pages = [(slide.title, slide.bullets, slide.speaker_notes) for slide in slides]
        text = "\n\n".join(f"## {name}\n" + "\n".join(points) for name, points, _ in pages)
        return save(
            title,
            "pptx",
            text,
            lambda path: office.write_powerpoint(path, title, pages, sources, made_for()),
        )

    return server
