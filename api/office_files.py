"""The council report as an Excel workbook or a PowerPoint deck, written
from a :class:`~pipeline.reports.council_layout.CouncilDocument`, and any
other laid-out document (:class:`Workbook`) as a workbook or a CSV.

Feed-written, admin-written and operator text (agency, corridor, place and
timetable names) reaches these files, so every text cell is plain text and
never anything a viewer runs or follows:

- a workbook or CSV text cell gets the formula rule
  (:func:`api.csv_cells.inert`); a workbook writes it as a string, with
  XlsxWriter's formula and URL detection off, so no cell becomes a formula,
  an external reference or a hyperlink.
  :class:`~pipeline.reports.council_layout.Trusted` text, which the server
  mints, skips the formula rule and is written as a string all the same;
- no file carries a hyperlink: a URL in a credit is text;
- in every file, characters XML cannot hold are dropped and a cell's text is
  capped, so a malformed name cannot fail the export or swell the file.

The deck is built on the slide master and layouts of
:data:`COUNCIL_TEMPLATE` (``scripts/build_council_template.py`` writes it), so
a municipality restyles it by replacing that file: the titles and the
definitions go into the layouts' placeholders, and the tiles, the table and
the footer are placed inside the template's own slide size.
"""

from __future__ import annotations

import asyncio
import csv
import io
import re
from collections.abc import Sequence
from pathlib import Path
from typing import Any, Literal, Protocol

import xlsxwriter
from fastapi import HTTPException
from fastapi.responses import Response
from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.enum.shapes import MSO_SHAPE
from pptx.util import Emu, Pt

from api.csv_cells import inert
from pipeline.reports.columns import DocumentKind, Layout
from pipeline.reports.council_layout import Cell, CouncilDocument, Sheet, Table, Trusted, display_figure, label
from pipeline.reports.formats import preset_for

OfficeFormat = Literal["xlsx", "pptx"]
OFFICE_FORMATS: tuple[OfficeFormat, ...] = ("xlsx", "pptx")

#: The longest text a cell or a slide line keeps.
MAX_CELL_CHARS = 4000

OFFICE_MEDIA_TYPES: dict[OfficeFormat, str] = {
    "xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    "pptx": "application/vnd.openxmlformats-officedocument.presentationml.presentation",
}

# The control characters XML 1.0 cannot hold; tab, newline and carriage
# return stay.
_NOT_XML = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f]")

# Neutral slate and grey: the deck reads as a reference document, and no
# figure is coloured as an alarm.
_INK = RGBColor(0x2B, 0x33, 0x3B)
_MUTED = RGBColor(0x5F, 0x6B, 0x76)
_TILE_FILL = RGBColor(0xEE, 0xF1, 0xF4)
_TILE_LINE = RGBColor(0xC9, 0xD1, 0xD9)
_HEADER_FILL = "#E6EAEE"
#: The council deck's template. It lives in the package, not under docs/,
#: because the deployed image ships the package and leaves docs/ out.
COUNCIL_TEMPLATE = Path(__file__).resolve().parents[1] / "pipeline" / "reports" / "templates" / "council.pptx"
#: The template's layouts the deck uses, by name: a title alone, and a title
#: over a body placeholder (idx 1).
TITLE_LAYOUT = "Title Only"
BODY_LAYOUT = "Title and Content"
BODY_PLACEHOLDER = 1
# The slide size the deck's positions are drawn for, 16:9; a template of
# another size has them scaled to its own.
_REFERENCE_SIZE = (12192000, 6858000)


#: The ``layout`` query every export that takes a 様式 preset describes.
LAYOUT_QUERY_DESCRIPTION = (
    "A 様式 preset's key (pipeline/reports/formats/), laying the file's main table out in its columns; unset, "
    "the file's own columns. 422 for a key that names no preset of this document."
)


def resolve_layout(key: str | None, document: DocumentKind, default: Layout) -> Layout:
    """The preset *key* of *document*, or *default* without one; 422 for a
    key no preset of *document* has."""
    if key is None:
        return default
    try:
        return preset_for(key, document)
    except LookupError:
        raise HTTPException(status_code=422, detail=f"no {document} layout named {key!r}") from None


def _clean(text: str, limit: int = MAX_CELL_CHARS) -> str:
    return _NOT_XML.sub("", text)[:limit]


class Workbook(Protocol):
    """A document laid out as sheets, each starting with ``header``'s
    (label, value) rows, and named ``file_stem`` when downloaded."""

    @property
    def header(self) -> Sequence[tuple[str, Cell]]: ...

    @property
    def sheets(self) -> Sequence[Sheet]: ...

    @property
    def file_stem(self) -> str: ...


class _Sheet:
    """One worksheet's cells, each written by its own type."""

    def __init__(self, wb: xlsxwriter.Workbook, ws) -> None:
        self.ws = ws
        self.text = wb.add_format({"text_wrap": True, "valign": "top"})
        self.bold = wb.add_format({"bold": True, "text_wrap": True, "valign": "top"})
        self.head = wb.add_format({"bold": True, "text_wrap": True, "valign": "top", "bg_color": _HEADER_FILL})
        self.count = wb.add_format({"num_format": "#,##0", "valign": "top"})
        self.decimal = wb.add_format({"num_format": "0.0####", "valign": "top"})
        self.wb = wb
        self.numbers: dict[str, Any] = {}

    def number_style(self, number_format: str):
        if number_format not in self.numbers:
            self.numbers[number_format] = self.wb.add_format({"num_format": number_format, "valign": "top"})
        return self.numbers[number_format]

    def write(self, row: int, column: int, value: Cell, style=None, number_format: str | None = None) -> None:
        """A number as a number, in *number_format* when one is named, None as
        an empty cell, and text as a string, inert unless the server minted
        it."""
        if value is None:
            if style is not None:
                self.ws.write_blank(row, column, None, style)
            return
        if isinstance(value, bool):
            raise TypeError("a workbook cell takes words for a yes/no, not a bool")
        if isinstance(value, int | float):
            if number_format is not None:
                self.ws.write_number(row, column, value, self.number_style(number_format))
                return
            self.ws.write_number(row, column, value, self.count if isinstance(value, int) else self.decimal)
            return
        text = _clean(str(value))
        self.ws.write_string(row, column, text if isinstance(value, Trusted) else inert(text), style or self.text)

    def table(self, row: int, table: Table) -> int:
        if table.title is not None:
            self.write(row, 0, table.title, self.bold)
            row += 1
        for column, name in enumerate(table.header):
            self.write(row, column, name, self.head)
        row += 1
        formats = table.formats or []
        for cells in table.rows:
            for column, value in enumerate(cells):
                self.write(row, column, value, number_format=formats[column] if column < len(formats) else None)
            row += 1
        for note in table.notes:
            self.write(row, 0, note)
            row += 1
        return row


def workbook_bytes(doc: Workbook) -> bytes:
    """The workbook: one sheet per :attr:`Workbook.sheets`, each starting
    with the document's header block."""
    buf = io.BytesIO()
    options = {"in_memory": True, "strings_to_formulas": False, "strings_to_urls": False, "strings_to_numbers": False}
    with xlsxwriter.Workbook(buf, options) as wb:
        for sheet in doc.sheets:
            out = _Sheet(wb, wb.add_worksheet(sheet.name))
            row = 0
            for name, value in doc.header:
                out.write(row, 0, name, out.bold)
                out.write(row, 1, value)
                row += 1
            for block in sheet.blocks:
                row += 1
                if isinstance(block, Table):
                    row = out.table(row, block)
                else:
                    for line in block:
                        out.write(row, 0, line)
                        row += 1
            out.ws.set_column(0, 0, 34)
            out.ws.set_column(1, 8, 18)
    return buf.getvalue()


def _lines(frame, lines: list[str], size: int, *, color=_INK, bold: bool = False) -> None:
    frame.word_wrap = True
    for i, line in enumerate(lines):
        paragraph = frame.paragraphs[0] if i == 0 else frame.add_paragraph()
        run = paragraph.add_run()
        run.text = _clean(line)
        run.font.size = Pt(size)
        run.font.bold = bold
        run.font.color.rgb = color


def _text(slide, left, top, width, height, lines: list[str], size: int, *, color=_INK, bold: bool = False) -> None:
    _lines(slide.shapes.add_textbox(left, top, width, height).text_frame, lines, size, color=color, bold=bold)


def slides_bytes(doc: CouncilDocument, template: Path | None = None) -> bytes:
    """Three slides on *template*'s layouts (:data:`COUNCIL_TEMPLATE` unless
    named): the headline and its figures; the operator's figures along each
    corridor, or the corridor section's words; the definitions and caveats,
    the comparison verdict first. Each ends with
    :attr:`CouncilDocument.footer`, written as a text box: a new slide takes
    no footer placeholder from its layout."""
    prs = Presentation(str(template or COUNCIL_TEMPLATE))
    width, height = prs.slide_width or _REFERENCE_SIZE[0], prs.slide_height or _REFERENCE_SIZE[1]

    def x(emu: int) -> Emu:
        return Emu(int(emu * width / _REFERENCE_SIZE[0]))

    def y(emu: int) -> Emu:
        return Emu(int(emu * height / _REFERENCE_SIZE[1]))

    margin = x(457200)
    inner = Emu(width - 2 * margin)
    footer_top = Emu(height - y(650000))

    def slide(title: str, layout_name: str = TITLE_LAYOUT):
        s = prs.slides.add_slide(prs.slide_layouts.get_by_name(layout_name))
        s.shapes.title.text_frame.text = _clean(title)
        _text(s, margin, footer_top, inner, y(560000), doc.footer, 8, color=_MUTED)
        return s

    first = slide(doc.title)
    period = next((value for name, value in doc.header if name == label("period", doc.locale)), "")
    _text(first, margin, y(900000), inner, y(400000), [str(period)], 14, color=_MUTED)
    _text(first, margin, y(1350000), inner, y(1000000), doc.headline, 16)
    gap = x(150000)
    tile_w = Emu(int((inner - gap * (len(doc.tiles) - 1)) / max(len(doc.tiles), 1)))
    for i, tile in enumerate(doc.tiles):
        left = margin + i * (tile_w + gap)
        box = first.shapes.add_shape(MSO_SHAPE.ROUNDED_RECTANGLE, left, y(2600000), tile_w, y(1500000))
        box.fill.solid()
        box.fill.fore_color.rgb = _TILE_FILL
        box.line.color.rgb = _TILE_LINE
        _text(first, left, y(2700000), tile_w, y(600000), [tile.label], 11, color=_MUTED)
        _text(first, left, y(3300000), tile_w, y(700000), [tile.display], 20, bold=True)

    corridor = doc.corridor_slide
    if isinstance(corridor, Table):
        second = slide(corridor.title or "")
        rows, columns = len(corridor.rows) + 1, len(corridor.header)
        row_h = y(300000)
        table = second.shapes.add_table(rows, columns, margin, y(1100000), inner, row_h * rows).table
        for column, name in enumerate(corridor.header):
            table.cell(0, column).text = _clean(name)
        for r, cells in enumerate(corridor.rows, start=1):
            for column, value in enumerate(cells):
                table.cell(r, column).text = _clean(display_figure(value))
        for r in range(rows):
            for column in range(columns):
                for paragraph in table.cell(r, column).text_frame.paragraphs:
                    for run in paragraph.runs:
                        run.font.size = Pt(10)
        if corridor.notes:
            notes_top = Emu(y(1100000) + row_h * rows + y(100000))
            _text(second, margin, notes_top, inner, footer_top - notes_top, corridor.notes, 9, color=_MUTED)
    else:
        second = slide(corridor[0] if corridor else "")
        _text(second, margin, y(1100000), inner, footer_top - y(1200000), corridor[1:], 12)

    third = slide(label("slide_definitions", doc.locale), BODY_LAYOUT)
    _lines(third.placeholders[BODY_PLACEHOLDER].text_frame, doc.notes, 10)

    buf = io.BytesIO()
    prs.save(buf)
    return buf.getvalue()


def _csv_cell(value: Cell) -> Cell:
    if not isinstance(value, str):
        return value
    text = _clean(value)
    return text if isinstance(value, Trusted) else inert(text)


def csv_text(doc: Workbook, table: Table, notes: Sequence[str] = (), after: Sequence[Table] = ()) -> str:
    """*table* as a report CSV: a BOM, so Excel reads the file as UTF-8, the
    document's header block and *notes* as one-cell preamble rows, then the
    columns and the rows, and each table of *after* below a blank row. Every
    text cell but the server's own is inert."""
    buf = io.StringIO()
    buf.write("\ufeff")
    w = csv.writer(buf)
    for name, value in doc.header:
        w.writerow([_csv_cell(f"{name}: {'' if value is None else value}")])
    for line in notes:
        w.writerow([_csv_cell(line)])
    for i, block in enumerate([table, *after]):
        if i:
            w.writerow([])
        w.writerow([_csv_cell(name) for name in block.header])
        for row in block.rows:
            w.writerow([_csv_cell(value) for value in row])
    return buf.getvalue()


def _download(content: bytes | str, media_type: str, filename: str) -> Response:
    return Response(
        content=content,
        media_type=media_type,
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


async def workbook_response(doc: Workbook) -> Response:
    """*doc* as an xlsx download, built off the event loop: writing a file is
    CPU work that would hold up every other request."""
    content = await asyncio.to_thread(workbook_bytes, doc)
    return _download(content, OFFICE_MEDIA_TYPES["xlsx"], f"{doc.file_stem}.xlsx")


async def csv_response(doc: Workbook, table: Table, notes: Sequence[str] = (), after: Sequence[Table] = ()) -> Response:
    """:func:`csv_text` as a download, built off the event loop."""
    content = await asyncio.to_thread(csv_text, doc, table, notes, after)
    return _download(content, "text/csv; charset=utf-8", f"{doc.file_stem}.csv")


async def office_response(fmt: OfficeFormat, doc: CouncilDocument) -> Response:
    """The document as a download in *fmt*, built off the event loop."""
    if fmt == "xlsx":
        return await workbook_response(doc)
    content = await asyncio.to_thread(slides_bytes, doc)
    return _download(content, OFFICE_MEDIA_TYPES[fmt], f"{doc.file_stem}.{fmt}")
