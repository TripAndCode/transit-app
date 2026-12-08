"""A document's main table as a list of columns, each naming one field of the
document's field registry and the words heading it.

Every exported table that a 様式 can rearrange (the route table, the
places-to-monitor list, the experiment's routes) is built here from a
:class:`Layout`: the document's own default, written in code, or a preset read
from ``pipeline/reports/formats/``. One path lays out both, so a preset can
only rearrange, rename and format what the default already states.
"""

from __future__ import annotations

import re
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any, Literal

from pipeline.reports.council_layout import Cell, Table

DocumentKind = Literal["routes", "monitoring", "experiment"]
DOCUMENTS: tuple[DocumentKind, ...] = ("routes", "monitoring", "experiment")

#: A field's cell from one row of the document and the file's locale. An
#: unknown figure is None, which a file writes as an empty cell.
FieldFn = Callable[[Any, str], Cell]

#: The number formats a column may name: a count, optionally grouped, with up
#: to four decimals. A percentage is held as 0 to 100, so a ``%`` format, which
#: multiplies by 100, would misstate it; anything else (colours, conditions,
#: text) is not a number's format.
NUMBER_FORMAT = re.compile(r"^(#,##)?0(\.0{1,4})?$")

_LABELS: dict[tuple[str, str], str] = {
    ("layout", "ja"): "様式",
    ("layout", "en"): "Layout",
}


def label(key: str, locale: str) -> str:
    return _LABELS[(key, "en" if locale == "en" else "ja")]


@dataclass(frozen=True)
class Column:
    field: str
    header_ja: str
    header_en: str
    number_format: str | None = None

    def header(self, locale: str) -> str:
        return self.header_en if locale == "en" else self.header_ja


@dataclass(frozen=True)
class Layout:
    """A document's columns. ``key`` is the preset's query key, or the
    document's own name for its default; a default has no title or notes of
    its own, so a file laid out by it reads as before any preset existed."""

    key: str
    document: DocumentKind
    columns: tuple[Column, ...]
    title_ja: str | None = None
    title_en: str | None = None
    notes_ja: tuple[str, ...] = field(default=())
    notes_en: tuple[str, ...] = field(default=())

    @property
    def is_preset(self) -> bool:
        return self.title_ja is not None

    def title(self, locale: str) -> str | None:
        return self.title_en if locale == "en" else self.title_ja

    def notes(self, locale: str) -> list[str]:
        return list(self.notes_en if locale == "en" else self.notes_ja)

    def header_rows(self, locale: str) -> list[tuple[str, Cell]]:
        """The header block's row naming the preset; none for a default."""
        title = self.title(locale)
        return [] if title is None else [(label("layout", locale), title)]

    def stem(self, stem: str) -> str:
        return f"{stem}_{self.key}" if self.is_preset else stem


def default_layout(document: DocumentKind, columns: Iterable[Column]) -> Layout:
    return Layout(key=document, document=document, columns=tuple(columns))


def columns_table(
    layout: Layout,
    fields: Mapping[str, FieldFn],
    rows: Iterable[Any],
    locale: str,
    *,
    keep: Callable[[Column], bool] | None = None,
    title: str | None = None,
    notes: Sequence[str] = (),
) -> Table:
    """*rows* laid out in *layout*'s columns that *keep* keeps, every cell
    read through *fields*."""
    columns = [c for c in layout.columns if keep is None or keep(c)]
    return Table(
        [c.header(locale) for c in columns],
        [[fields[c.field](row, locale) for c in columns] for row in rows],
        title,
        list(notes),
        formats=[c.number_format for c in columns],
    )
