"""The council report as an Excel workbook or a PowerPoint deck, written
from a :class:`~pipeline.reports.council_layout.CouncilDocument`.

Feed-written, admin-written and operator text (agency, corridor, place and
timetable names) reaches these files, so every text cell is plain text and
never anything a viewer runs or follows:

- a workbook text cell gets the CSV's formula rule (:func:`api.csv_cells.inert`)
  and is then stored as a string, whatever it opens with, so neither Excel nor
  openpyxl reads it as a formula or an external reference;
- neither file carries a hyperlink: a URL in a credit is text;
- characters XML cannot hold are dropped and a cell's text is capped, so a
  malformed name cannot fail the export or swell the file.

The deck is built in code on python-pptx's default template. ``template`` is
the hook for a tracked council template: its first layout named "Blank" (else
its last) carries each slide.
"""

from __future__ import annotations

import io
from pathlib import Path
from typing import Literal

from fastapi.responses import Response
from openpyxl import Workbook
from openpyxl.cell.cell import ILLEGAL_CHARACTERS_RE
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.worksheet.worksheet import Worksheet
from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.enum.shapes import MSO_SHAPE
from pptx.util import Emu, Pt

from api.csv_cells import inert
from pipeline.reports.council_layout import SLIDE_NOTE_LINES, Cell, CouncilDocument, Table, display_figure, label

OfficeFormat = Literal["xlsx", "pptx"]
OFFICE_FORMATS: tuple[OfficeFormat, ...] = ("xlsx", "pptx")

#: The longest text a cell or a slide line keeps.
MAX_CELL_CHARS = 4000
MAX_SLIDE_LINE_CHARS = 300

OFFICE_MEDIA_TYPES: dict[OfficeFormat, str] = {
    "xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    "pptx": "application/vnd.openxmlformats-officedocument.presentationml.presentation",
}

# Neutral slate and grey: the deck reads as a reference document, and no
# figure is coloured as an alarm.
_INK = RGBColor(0x2B, 0x33, 0x3B)
_MUTED = RGBColor(0x5F, 0x6B, 0x76)
_TILE_FILL = RGBColor(0xEE, 0xF1, 0xF4)
_TILE_LINE = RGBColor(0xC9, 0xD1, 0xD9)
_HEADER_FILL = "E6EAEE"
# 16:9, the shape a council room's projector shows.
_WIDESCREEN = (Emu(12192000), Emu(6858000))


def _clean(text: str, limit: int) -> str:
    return ILLEGAL_CHARACTERS_RE.sub("", text)[:limit]


def _write(ws: Worksheet, row: int, column: int, value: Cell, *, bold: bool = False) -> None:
    """One cell: a number as a number, None as an empty cell, and text as an
    inert string."""
    cell = ws.cell(row=row, column=column)
    if value is None:
        return
    if isinstance(value, bool):
        raise TypeError("a workbook cell takes words for a yes/no, not a bool")
    if isinstance(value, int | float):
        cell.value = value
        cell.number_format = "#,##0" if isinstance(value, int) else "0.0#"
    else:
        cell.value = inert(_clean(str(value), MAX_CELL_CHARS))
        cell.data_type = "s"
        cell.alignment = Alignment(wrap_text=True, vertical="top")
    if bold:
        cell.font = Font(bold=True)


def _write_table(ws: Worksheet, row: int, table: Table) -> int:
    if table.title is not None:
        _write(ws, row, 1, table.title, bold=True)
        row += 1
    for column, name in enumerate(table.header, start=1):
        _write(ws, row, column, name, bold=True)
        ws.cell(row=row, column=column).fill = PatternFill("solid", fgColor=_HEADER_FILL)
    row += 1
    for cells in table.rows:
        for column, value in enumerate(cells, start=1):
            _write(ws, row, column, value)
        row += 1
    for note in table.notes:
        _write(ws, row, 1, note)
        row += 1
    return row


def workbook_bytes(doc: CouncilDocument) -> bytes:
    """The workbook: one sheet per :attr:`CouncilDocument.sheets`, each
    starting with the document's header block."""
    wb = Workbook()
    wb.remove(wb.active)
    for sheet in doc.sheets:
        ws = wb.create_sheet(sheet.name)
        row = 1
        for name, value in doc.header:
            _write(ws, row, 1, name, bold=True)
            _write(ws, row, 2, value)
            row += 1
        for block in sheet.blocks:
            row += 1
            if isinstance(block, Table):
                row = _write_table(ws, row, block)
            else:
                for line in block:
                    _write(ws, row, 1, line)
                    row += 1
        ws.column_dimensions["A"].width = 34
        for letter in "BCDEFGHI":
            ws.column_dimensions[letter].width = 18
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def _text(slide, left, top, width, height, lines: list[str], size: int, *, color=_INK, bold: bool = False) -> None:
    frame = slide.shapes.add_textbox(left, top, width, height).text_frame
    frame.word_wrap = True
    for i, line in enumerate(lines):
        paragraph = frame.paragraphs[0] if i == 0 else frame.add_paragraph()
        run = paragraph.add_run()
        run.text = _clean(line, MAX_SLIDE_LINE_CHARS)
        run.font.size = Pt(size)
        run.font.bold = bold
        run.font.color.rgb = color


def _blank_layout(prs):
    for layout in prs.slide_layouts:
        if layout.name == "Blank":
            return layout
    return prs.slide_layouts[len(prs.slide_layouts) - 1]


def slides_bytes(doc: CouncilDocument, template: Path | None = None) -> bytes:
    """Three slides: the headline and its figures; the operator's figures
    along each corridor, or the corridor section's words; the definitions
    and caveats. Each ends with :attr:`CouncilDocument.footer`."""
    prs = Presentation(str(template)) if template is not None else Presentation()
    if template is None:
        prs.slide_width, prs.slide_height = _WIDESCREEN
    width, height = prs.slide_width or _WIDESCREEN[0], prs.slide_height or _WIDESCREEN[1]
    margin = Emu(457200)
    inner = width - 2 * margin
    layout = _blank_layout(prs)

    def slide(title: str):
        s = prs.slides.add_slide(layout)
        _text(s, margin, Emu(300000), inner, Emu(600000), [title], 24, bold=True)
        _text(s, margin, height - Emu(500000), inner, Emu(350000), [doc.footer], 9, color=_MUTED)
        return s

    first = slide(doc.title)
    period = next((value for name, value in doc.header if name == label("period", doc.locale)), "")
    _text(first, margin, Emu(900000), inner, Emu(400000), [str(period)], 14, color=_MUTED)
    _text(first, margin, Emu(1350000), inner, Emu(1000000), doc.headline, 16)
    gap = Emu(150000)
    tile_w = Emu(int((inner - gap * (len(doc.tiles) - 1)) / max(len(doc.tiles), 1)))
    for i, tile in enumerate(doc.tiles):
        left = margin + i * (tile_w + gap)
        box = first.shapes.add_shape(MSO_SHAPE.ROUNDED_RECTANGLE, left, Emu(2600000), tile_w, Emu(1500000))
        box.fill.solid()
        box.fill.fore_color.rgb = _TILE_FILL
        box.line.color.rgb = _TILE_LINE
        _text(first, left, Emu(2700000), tile_w, Emu(600000), [tile.label], 11, color=_MUTED)
        _text(first, left, Emu(3300000), tile_w, Emu(700000), [tile.display], 22, bold=True)

    corridor = doc.corridor_slide
    if isinstance(corridor, Table):
        second = slide(corridor.title or "")
        rows, columns = len(corridor.rows) + 1, len(corridor.header)
        table = second.shapes.add_table(rows, columns, margin, Emu(1100000), inner, Emu(300000 * rows)).table
        for column, name in enumerate(corridor.header):
            table.cell(0, column).text = _clean(name, MAX_SLIDE_LINE_CHARS)
        for r, cells in enumerate(corridor.rows, start=1):
            for column, value in enumerate(cells):
                table.cell(r, column).text = _clean(display_figure(value), MAX_SLIDE_LINE_CHARS)
        for r in range(rows):
            for column in range(columns):
                for paragraph in table.cell(r, column).text_frame.paragraphs:
                    for run in paragraph.runs:
                        run.font.size = Pt(10)
        if corridor.notes:
            _text(second, margin, height - Emu(900000), inner, Emu(350000), corridor.notes, 10, color=_MUTED)
    else:
        second = slide(corridor[0] if corridor else "")
        _text(second, margin, Emu(1100000), inner, height - Emu(1800000), corridor[1:SLIDE_NOTE_LINES], 12)

    third = slide(label("slide_definitions", doc.locale))
    notes = doc.notes[:SLIDE_NOTE_LINES]
    if len(doc.notes) > SLIDE_NOTE_LINES:
        notes.append(label("slide_lines_capped", doc.locale, rest=len(doc.notes) - SLIDE_NOTE_LINES))
    _text(third, margin, Emu(1000000), inner, height - Emu(1600000), notes, 10)

    buf = io.BytesIO()
    prs.save(buf)
    return buf.getvalue()


def office_response(fmt: OfficeFormat, doc: CouncilDocument) -> Response:
    """The document as a download in *fmt*."""
    content = workbook_bytes(doc) if fmt == "xlsx" else slides_bytes(doc)
    return Response(
        content=content,
        media_type=OFFICE_MEDIA_TYPES[fmt],
        headers={"Content-Disposition": f'attachment; filename="{doc.file_stem}.{fmt}"'},
    )
