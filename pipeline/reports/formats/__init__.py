"""様式 presets: named layouts of a document's main table, one TOML file each
in this directory, its file name the key an export's ``layout`` query names.

No official per-column 様式 is published for the route table, the
places-to-monitor list or an experiment's results, so the shipped presets are
the app's own mappings, each saying so in its notes. A council adds its own by
adding a file here; presets are read from this directory alone, never
uploaded.

TOML, read with the standard library's ``tomllib``, needs no dependency and
has no unsafe-load mode. Every file is read and checked at import, against
the document's field registry, so a preset naming a field the document does
not have fails the application's start and the test suite, never a request.

A file holds::

    document = "routes"            # routes, monitoring or experiment
    title_ja = "..."
    title_en = "..."
    notes_ja = ["..."]             # optional, printed under the table
    notes_en = ["..."]

    [[columns]]                    # one per column, left to right
    field = "on_time_pct"          # a key of the document's field registry
    header_ja = "定時率（％）"
    header_en = "On-time (%)"
    number_format = "0.0"          # optional, columns.NUMBER_FORMAT
"""

from __future__ import annotations

import re
import tomllib
from collections.abc import Mapping
from pathlib import Path
from typing import Any, cast

from pipeline.reports import experiment_layout, monitoring_layout, route_table_layout
from pipeline.reports.columns import DOCUMENTS, NUMBER_FORMAT, Column, DocumentKind, Layout

FORMATS_DIR = Path(__file__).parent

FIELD_REGISTRIES: dict[DocumentKind, frozenset[str]] = {
    "routes": frozenset(route_table_layout.FIELDS),
    "monitoring": frozenset(monitoring_layout.FIELDS),
    "experiment": frozenset(experiment_layout.FIELDS),
}

_KEY = re.compile(r"^[a-z][a-z0-9_]{0,39}$")
_TOP = {"document", "title_ja", "title_en", "notes_ja", "notes_en", "columns"}
_TOP_REQUIRED = {"document", "title_ja", "title_en", "columns"}
_COLUMN = {"field", "header_ja", "header_en", "number_format"}
_COLUMN_REQUIRED = {"field", "header_ja", "header_en"}


class PresetError(ValueError):
    """A preset file that cannot be used, naming the file and what is wrong."""


def _text(value: Any, where: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise PresetError(f"{where} must be non-empty text")
    return value


def _keys(table: Mapping[str, Any], allowed: set[str], required: set[str], where: str) -> None:
    unknown = sorted(set(table) - allowed)
    if unknown:
        raise PresetError(f"{where} has unknown keys: {', '.join(unknown)}")
    missing = sorted(required - set(table))
    if missing:
        raise PresetError(f"{where} lacks: {', '.join(missing)}")


def _notes(value: Any, where: str) -> tuple[str, ...]:
    if not isinstance(value, list):
        raise PresetError(f"{where} must be a list of text")
    return tuple(_text(line, where) for line in value)


def _column(raw: Any, fields: frozenset[str], where: str) -> Column:
    if not isinstance(raw, dict):
        raise PresetError(f"{where} must be a table")
    _keys(raw, _COLUMN, _COLUMN_REQUIRED, where)
    name = _text(raw["field"], f"{where}.field")
    if name not in fields:
        raise PresetError(f"{where}.field {name!r} is not a field of this document")
    number_format = raw.get("number_format")
    if number_format is not None and (not isinstance(number_format, str) or not NUMBER_FORMAT.match(number_format)):
        raise PresetError(f"{where}.number_format {number_format!r} is not a count's format such as 0, 0.0 or #,##0")
    return Column(
        name,
        _text(raw["header_ja"], f"{where}.header_ja"),
        _text(raw["header_en"], f"{where}.header_en"),
        number_format,
    )


def load_preset(path: Path, registries: Mapping[DocumentKind, frozenset[str]] = FIELD_REGISTRIES) -> Layout:
    """The preset in *path*, its columns checked against *registries*."""
    key = path.stem
    if not _KEY.match(key):
        raise PresetError(f"{path.name}: the file name is its query key, lower-case letters, digits and _")
    try:
        raw = tomllib.loads(path.read_text(encoding="utf-8"))
    except (tomllib.TOMLDecodeError, UnicodeDecodeError) as exc:
        raise PresetError(f"{key}: {exc}") from exc
    _keys(raw, _TOP, _TOP_REQUIRED, key)
    document = raw["document"]
    if document not in DOCUMENTS:
        raise PresetError(f"{key}: document {document!r} is not one of {', '.join(DOCUMENTS)}")
    fields = registries[cast(DocumentKind, document)]
    columns_raw = raw["columns"]
    if not isinstance(columns_raw, list) or not columns_raw:
        raise PresetError(f"{key}: columns must list at least one column")
    columns = tuple(_column(c, fields, f"{key}: columns[{i}]") for i, c in enumerate(columns_raw))
    seen: set[str] = set()
    for column in columns:
        if column.field in seen:
            raise PresetError(f"{key}: field {column.field!r} is laid out twice")
        seen.add(column.field)
    return Layout(
        key=key,
        document=cast(DocumentKind, document),
        columns=columns,
        title_ja=_text(raw["title_ja"], f"{key}.title_ja"),
        title_en=_text(raw["title_en"], f"{key}.title_en"),
        notes_ja=_notes(raw.get("notes_ja", []), f"{key}.notes_ja"),
        notes_en=_notes(raw.get("notes_en", []), f"{key}.notes_en"),
    )


def load_presets(
    directory: Path = FORMATS_DIR, registries: Mapping[DocumentKind, frozenset[str]] = FIELD_REGISTRIES
) -> dict[str, Layout]:
    """Every ``*.toml`` preset in *directory*, by key."""
    return {path.stem: load_preset(path, registries) for path in sorted(directory.glob("*.toml"))}


PRESETS: dict[str, Layout] = load_presets()


def preset_for(key: str, document: DocumentKind) -> Layout:
    """The preset *key* of *document*; LookupError for any other key."""
    preset = PRESETS.get(key)
    if preset is None or preset.document != document:
        raise LookupError(f"no {document} layout named {key!r}")
    return preset
