"""Layout of the generated Office files."""

from __future__ import annotations

import re
from collections.abc import Sequence
from pathlib import Path
from typing import Any

from docx import Document
from docx.document import Document as WordDocument
from docx.shared import Pt, RGBColor
from docx.text.paragraph import Paragraph
from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill
from openpyxl.utils import get_column_letter
from pptx import Presentation
from pptx.dml.color import RGBColor as SlideColor
from pptx.enum.shapes import MSO_SHAPE
from pptx.enum.text import PP_ALIGN
from pptx.util import Inches
from pptx.util import Pt as SlidePt

ACCENT = "1F5C57"

type Cell = str | float | int | None

_BOLD = re.compile(r"\*\*(.+?)\*\*")
_ITEM = re.compile(r"^\s*(?:([-*])|\d+[.)])\s+(.*)$")
_TABLE_RULE = re.compile(r"^\|?[\s:|-]+\|?$")


def write_word(path: Path, title: str, body: str, sources: list[str], made_for: str) -> None:
    document = Document()
    document.styles["Normal"].font.name = "Calibri"
    document.styles["Normal"].font.size = Pt(11)
    for level in ("Title", "Heading 1", "Heading 2", "Heading 3"):
        document.styles[level].font.color.rgb = RGBColor.from_string(ACCENT)
    document.add_heading(title, level=0)
    document.add_paragraph(made_for)
    _add_markdown(document, body)
    if sources:
        document.add_heading("Sources", level=1)
        for source in sources:
            document.add_paragraph(source, style="List Bullet")
    with path.open("wb") as file:
        document.save(file)


def _add_markdown(document: WordDocument, text: str) -> None:
    """Headings, lists, tables and bold text. Anything else becomes a paragraph."""
    lines = text.splitlines()
    position = 0
    while position < len(lines):
        line = lines[position].strip()
        position += 1
        if not line:
            continue
        if line.startswith("#"):
            marks = len(line) - len(line.lstrip("#"))
            document.add_heading(line.lstrip("# "), level=min(max(marks - 1, 1), 3))
        elif line.startswith("|"):
            table = [line]
            while position < len(lines) and lines[position].strip().startswith("|"):
                table.append(lines[position].strip())
                position += 1
            _add_table(document, table)
        elif item := _ITEM.match(line):
            style = "List Bullet" if item.group(1) else "List Number"
            _add_text(document.add_paragraph(style=style), item.group(2))
        else:
            _add_text(document.add_paragraph(), line)


def _add_text(paragraph: Paragraph, text: str) -> None:
    for index, part in enumerate(_BOLD.split(text)):
        if part:
            paragraph.add_run(part).bold = index % 2 == 1


def _add_table(document: WordDocument, lines: list[str]) -> None:
    rows = [
        [cell.strip() for cell in line.strip("|").split("|")]
        for line in lines
        if not _TABLE_RULE.match(line)
    ]
    if not rows:
        return
    table = document.add_table(rows=0, cols=max(len(row) for row in rows))
    table.style = "Light Grid Accent 1"
    for number, row in enumerate(rows):
        cells = table.add_row().cells
        for cell, value in zip(cells, row, strict=False):
            _add_text(cell.paragraphs[0], value if number else f"**{value}**")
    document.add_paragraph()


def write_excel(
    path: Path, sheets: Sequence[tuple[str, list[str], Sequence[Sequence[Cell]]]]
) -> None:
    workbook = Workbook()
    workbook.remove(workbook.active)
    for name, columns, rows in sheets:
        sheet = workbook.create_sheet(re.sub(r"[\[\]:*?/\\]", " ", name)[:31] or "Sheet")
        for row_number, row in enumerate([columns, *rows], start=1):
            for column_number, value in enumerate(row, start=1):
                cell = sheet.cell(row_number, column_number, value)
                if isinstance(value, str):
                    # Also for text that starts with "=", which would otherwise be calculated.
                    cell.data_type = "s"
        for cell in sheet[1]:
            cell.font = Font(bold=True, color="FFFFFF")
            cell.fill = PatternFill("solid", fgColor=ACCENT)
        for number, column in enumerate(columns, start=1):
            longest = max([len(column), *(len(str(row[number - 1] or "")) for row in rows)])
            sheet.column_dimensions[get_column_letter(number)].width = min(longest + 3, 60)
        sheet.freeze_panes = "A2"
        sheet.auto_filter.ref = sheet.dimensions
    with path.open("wb") as file:
        workbook.save(file)


def write_powerpoint(
    path: Path,
    title: str,
    slides: Sequence[tuple[str, list[str], str]],
    sources: list[str],
    made_for: str,
) -> None:
    presentation = Presentation()
    presentation.slide_width, presentation.slide_height = Inches(13.333), Inches(7.5)
    # The library types placeholders loosely, so slides are Any here.
    opening: Any = presentation.slides.add_slide(presentation.slide_layouts[0])
    _add_band(opening, Inches(0.35), Inches(7.5))
    _set_title(opening, title, top=2.4, size=40)
    subtitle = opening.placeholders[1]
    _place(subtitle, top=4.2, height=1)
    subtitle.text = made_for
    subtitle.text_frame.paragraphs[0].alignment = PP_ALIGN.LEFT
    subtitle.text_frame.paragraphs[0].font.size = SlidePt(18)
    for name, points, notes in [*slides, ("Sources", sources, "")]:
        slide: Any = presentation.slides.add_slide(presentation.slide_layouts[1])
        _add_band(slide, Inches(13.333), Inches(0.14))
        _set_title(slide, name, top=0.45, size=30)
        body = slide.placeholders[1]
        _place(body, top=1.75, height=5.2)
        frame = body.text_frame
        frame.word_wrap = True
        for number, point in enumerate(points):
            paragraph = frame.paragraphs[0] if number == 0 else frame.add_paragraph()
            paragraph.text = point
            paragraph.font.size = SlidePt(20 if len(points) <= 6 else 16)
            paragraph.space_after = SlidePt(8)
        if notes:
            slide.notes_slide.notes_text_frame.text = notes
    with path.open("wb") as file:
        presentation.save(file)


def _add_band(slide: Any, width: int, height: int) -> None:
    band = slide.shapes.add_shape(MSO_SHAPE.RECTANGLE, 0, 0, width, height)
    band.fill.solid()
    band.fill.fore_color.rgb = SlideColor.from_string(ACCENT)
    band.line.fill.background()


def _set_title(slide: Any, text: str, top: float, size: int) -> None:
    title = slide.shapes.title
    _place(title, top=top, height=1.2)
    title.text = text
    title.text_frame.word_wrap = True
    for paragraph in title.text_frame.paragraphs:
        paragraph.alignment = PP_ALIGN.LEFT
        paragraph.font.size = SlidePt(size)
        paragraph.font.bold = True
        paragraph.font.color.rgb = SlideColor.from_string(ACCENT)


def _place(shape: Any, top: float, height: float) -> None:
    shape.left, shape.top = Inches(0.9), Inches(top)
    shape.width, shape.height = Inches(11.5), Inches(height)
