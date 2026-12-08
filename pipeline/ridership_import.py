"""Ridership CSV import: aggregate boardings and alightings per stop and time
band (IC-card extracts, 乗降調査, estimates) parsed into the rows
``ridership_observations`` stores.

The import holds aggregate counts only. Three rules keep it that way:

- A count below :data:`MIN_CELL_COUNT` (k) never leaves the parser as a
  number. Its row is kept with that count ``None`` and its ``*_suppressed``
  flag set, so coverage can say the cell exists while its count is unknown.
- A file with a column that looks like a person-level identifier (a card id, a
  user id, a name) is refused whole: such a file is a transaction log, not an
  aggregate.
- A second row for a cell already read is refused rather than summed, since
  two counts below k could otherwise add up past it.

The caller never stores the uploaded bytes; only :class:`Observation` rows
leave this module.

Band times are on the timetable's clock, as GTFS writes ``departure_time``:
minutes since 00:00 of the service date, past 24:00 after midnight. A band
must lie inside the app's service day
(:data:`pipeline.service_day.SERVICE_DAY_CUTOVER_HOURS` to 24 hours later), so
an after-midnight band written ``01:00`` is refused rather than filed on the
wrong day.
"""

from __future__ import annotations

import csv
import io
import re
import unicodedata
from collections.abc import Iterable
from dataclasses import dataclass, field
from datetime import date
from typing import get_args

from pipeline.day_types import DayType
from pipeline.service_day import SERVICE_DAY_CUTOVER_HOURS

MIN_CELL_COUNT = 10
MAX_UPLOAD_BYTES = 10 * 1024 * 1024
MAX_DATA_ROWS = 100_000
MAX_REJECTIONS_SHOWN = 50
SOURCE_KINDS = ("ic", "survey", "estimate")
DAY_TYPES: tuple[str, ...] = get_args(DayType)

_MAX_COUNT = 2**31 - 1
_SERVICE_DAY_START_MIN = SERVICE_DAY_CUTOVER_HOURS * 60
_SERVICE_DAY_END_MIN = _SERVICE_DAY_START_MIN + 24 * 60

_COLUMNS = (
    "stop_id",
    "stop_name",
    "route",
    "day_type",
    "date_from",
    "date_to",
    "band_start",
    "band_end",
    "boardings",
    "alightings",
)

_DAY_TYPE_LABELS: dict[str, str] = {
    **{d: d for d in DAY_TYPES},
    "平日": "weekday",
    "土曜": "saturday",
    "日祝": "sunday_holiday",
    "土日祝": "weekend_holiday",
}

# Header words that name a person or their card rather than a place and time.
_IDENTIFIER_WORDS = re.compile(
    r"card|idm|e-?mail|phone|birth|address|氏名|名前|会員|利用者|カード|個人|電話|メール|住所|生年月日"
)
_IDENTIFIER_IDS = re.compile(
    r"(user|member|customer|passenger|person|rider|account|client|traveller|traveler)[\s_-]?(id|no|num|number|code)"
)
_IDENTIFIER_EXACT = frozenset({"name", "tel", "uid"})

_TIME = re.compile(r"(\d{1,2}):([0-5]\d)")
_COUNT = re.compile(r"\d{1,3}(?:,\d{3})+|\d+")
_DATE = re.compile(r"(\d{4})[-/](\d{1,2})[-/](\d{1,2})")


def search_key(text: str) -> str:
    """The key two names compare equal by: NFKC-folded, trimmed and
    lowercased, as the frontend's ``utils/searchText.ts::searchKey`` folds
    every search box, so full-width IME input matches the plain spelling."""
    return unicodedata.normalize("NFKC", text).strip().lower()


def _fold_id(text: str) -> str:
    return unicodedata.normalize("NFKC", text).strip()


class UploadError(Exception):
    """A whole file refused: ``code`` names why, ``columns`` the headers
    concerned."""

    def __init__(self, code: str, columns: Iterable[str] = ()) -> None:
        super().__init__(code)
        self.code = code
        self.columns = list(columns)


@dataclass(frozen=True)
class Catalog:
    """An agency's current timetable, as the parser matches against it. Each
    map's key is the folded spelling and its value every id spelled so."""

    stop_ids: dict[str, frozenset[str]]
    stops_by_name: dict[str, frozenset[str]]
    route_codes: dict[str, frozenset[str]]
    routes_by_name: dict[str, frozenset[str]]

    @classmethod
    def build(cls, *, stops: Iterable[tuple[str, str | None]], routes: Iterable[tuple[str, str | None]]) -> Catalog:
        """From ``(stop_id, stop_name)`` and ``(route_code, route_short_name)`` pairs."""
        ids: dict[str, set[str]] = {}
        by_name: dict[str, set[str]] = {}
        for stop_id, name in stops:
            ids.setdefault(_fold_id(stop_id), set()).add(stop_id)
            if name:
                by_name.setdefault(search_key(name), set()).add(stop_id)
        codes: dict[str, set[str]] = {}
        route_names: dict[str, set[str]] = {}
        for code, short_name in routes:
            codes.setdefault(search_key(code), set()).add(code)
            if short_name:
                route_names.setdefault(search_key(short_name), set()).add(code)
        return cls(
            stop_ids=_frozen(ids),
            stops_by_name=_frozen(by_name),
            route_codes=_frozen(codes),
            routes_by_name=_frozen(route_names),
        )


def _frozen(groups: dict[str, set[str]]) -> dict[str, frozenset[str]]:
    return {k: frozenset(v) for k, v in groups.items()}


def _pick(raw: str, candidates: frozenset[str]) -> str | None:
    """The one id *raw* names among those folding alike: the one spelled as
    *raw*, else as its NFKC fold, else the only one; ``None`` while several
    remain."""
    for spelling in (raw.strip(), _fold_id(raw)):
        if spelling in candidates:
            return spelling
    return next(iter(candidates)) if len(candidates) == 1 else None


@dataclass(frozen=True)
class Observation:
    stop_id: str
    route_code: str | None
    day_type: str | None
    band_start_min: int
    band_end_min: int
    boardings: int | None
    alightings: int | None
    boardings_suppressed: bool
    alightings_suppressed: bool

    @property
    def suppressed(self) -> bool:
        return self.boardings_suppressed or self.alightings_suppressed


@dataclass(frozen=True)
class Rejection:
    """One refused row: ``row`` is its spreadsheet row, the header being row 1."""

    row: int
    code: str
    column: str | None = None
    value: str | None = None


@dataclass
class ParseResult:
    encoding: str
    observations: list[Observation] = field(default_factory=list)
    rejections: list[Rejection] = field(default_factory=list)
    rejected: int = 0
    ignored_columns: list[str] = field(default_factory=list)

    @property
    def accepted(self) -> int:
        return sum(1 for o in self.observations if not o.suppressed)

    @property
    def suppressed(self) -> int:
        return sum(1 for o in self.observations if o.suppressed)

    def reject(self, rejection: Rejection) -> None:
        self.rejected += 1
        if len(self.rejections) < MAX_REJECTIONS_SHOWN:
            self.rejections.append(rejection)


class _RowError(Exception):
    def __init__(self, code: str, column: str | None = None, value: str | None = None) -> None:
        super().__init__(code)
        self.code, self.column, self.value = code, column, value


def _decode(raw: bytes) -> tuple[str, str]:
    """UTF-8 (with or without a BOM), else CP932, the Windows Shift_JIS a
    Japanese spreadsheet exports: plain ``shift_jis`` lacks the NEC and IBM
    extensions (①, ㈱, 髙) those files carry."""
    try:
        return raw.decode("utf-8-sig"), "utf-8"
    except UnicodeDecodeError:
        pass
    try:
        return raw.decode("cp932"), "cp932"
    except UnicodeDecodeError as exc:
        raise UploadError("encoding") from exc


def _looks_like_identifier(header: str) -> bool:
    key = search_key(header)
    return key in _IDENTIFIER_EXACT or bool(_IDENTIFIER_WORDS.search(key) or _IDENTIFIER_IDS.search(key))


def _columns(header: list[str]) -> tuple[dict[str, int], list[str]]:
    """Each known column's index, and the headers ignored; refuses a file
    with an identifier column or without the columns a row needs."""
    identifiers = [h for h in header if search_key(h) not in _COLUMNS and _looks_like_identifier(h)]
    if identifiers:
        raise UploadError("identifier_column", identifiers)
    index: dict[str, int] = {}
    ignored: list[str] = []
    for i, h in enumerate(header):
        key = search_key(h)
        if key in _COLUMNS and key not in index:
            index[key] = i
        elif h.strip():
            ignored.append(h)
    missing = []
    if "stop_id" not in index and "stop_name" not in index:
        missing.append("stop_id")
    if "day_type" not in index and not ("date_from" in index and "date_to" in index):
        missing.append("day_type")
    missing += [c for c in ("band_start", "band_end", "boardings") if c not in index]
    if missing:
        raise UploadError("missing_columns", missing)
    return index, ignored


def _minutes(value: str, column: str) -> int:
    m = _TIME.fullmatch(unicodedata.normalize("NFKC", value).strip())
    if m is None:
        raise _RowError("bad_time", column, value)
    return int(m.group(1)) * 60 + int(m.group(2))


def _count(value: str, column: str) -> int:
    text = unicodedata.normalize("NFKC", value).strip()
    if _COUNT.fullmatch(text) is None:
        raise _RowError("bad_count", column, value)
    n = int(text.replace(",", ""))
    if n > _MAX_COUNT:
        raise _RowError("bad_count", column, value)
    return n


def _k_rule(n: int | None) -> tuple[int | None, bool]:
    """A count below k as unknown: never stored, only flagged."""
    if n is None:
        return None, False
    if n < MIN_CELL_COUNT:
        return None, True
    return n, False


def _date(value: str, column: str) -> date:
    m = _DATE.fullmatch(unicodedata.normalize("NFKC", value).strip())
    try:
        if m is None:
            raise ValueError
        return date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
    except ValueError:
        raise _RowError("bad_date", column, value) from None


class _Reader:
    def __init__(self, catalog: Catalog, index: dict[str, int], period: tuple[date, date]) -> None:
        self.catalog, self.index, self.period = catalog, index, period
        self.seen: dict[tuple, int] = {}

    def cell(self, cells: list[str], column: str) -> str:
        i = self.index.get(column)
        return cells[i] if i is not None and i < len(cells) else ""

    def stop(self, cells: list[str]) -> str:
        raw_id = self.cell(cells, "stop_id")
        if raw_id.strip():
            candidates = self.catalog.stop_ids.get(_fold_id(raw_id))
            if not candidates:
                raise _RowError("unknown_stop", "stop_id", raw_id)
            stop_id = _pick(raw_id, candidates)
            if stop_id is None:
                raise _RowError("ambiguous_stop", "stop_id", raw_id)
            return stop_id
        name = self.cell(cells, "stop_name")
        if not name.strip():
            raise _RowError("missing_stop", "stop_id" if "stop_id" in self.index else "stop_name")
        matches = self.catalog.stops_by_name.get(search_key(name), frozenset())
        if not matches:
            raise _RowError("unknown_stop", "stop_name", name)
        if len(matches) > 1:
            raise _RowError("ambiguous_stop", "stop_name", name)
        return next(iter(matches))

    def route(self, cells: list[str]) -> str | None:
        raw = self.cell(cells, "route")
        if not raw.strip():
            return None
        key = search_key(raw)
        if key in self.catalog.route_codes:
            code = _pick(raw, self.catalog.route_codes[key])
            if code is None:
                raise _RowError("ambiguous_route", "route", raw)
            return code
        matches = self.catalog.routes_by_name.get(key, frozenset())
        if not matches:
            raise _RowError("unknown_route", "route", raw)
        if len(matches) > 1:
            raise _RowError("ambiguous_route", "route", raw)
        return next(iter(matches))

    def day_type(self, cells: list[str]) -> str | None:
        """The row's day type, or ``None`` for a row whose dates are the
        import's whole period."""
        label = self.cell(cells, "day_type")
        if label.strip():
            day_type = _DAY_TYPE_LABELS.get(search_key(label))
            if day_type is None:
                raise _RowError("bad_day_type", "day_type", label)
            return day_type
        start, end = self.cell(cells, "date_from"), self.cell(cells, "date_to")
        if not start.strip() and not end.strip():
            raise _RowError("bad_day_type", "day_type" if "day_type" in self.index else "date_from")
        if (_date(start, "date_from"), _date(end, "date_to")) != self.period:
            raise _RowError("period_mismatch", "date_from", f"{start}–{end}")
        return None

    def band(self, cells: list[str]) -> tuple[int, int]:
        start = _minutes(self.cell(cells, "band_start"), "band_start")
        end = _minutes(self.cell(cells, "band_end"), "band_end")
        if end <= start:
            raise _RowError("bad_band", "band_end", self.cell(cells, "band_end"))
        if start < _SERVICE_DAY_START_MIN:
            raise _RowError("band_before_service_day", "band_start", self.cell(cells, "band_start"))
        if end > _SERVICE_DAY_END_MIN:
            raise _RowError("band_after_service_day", "band_end", self.cell(cells, "band_end"))
        return start, end

    def observation(self, row: int, cells: list[str]) -> Observation:
        stop_id = self.stop(cells)
        route_code = self.route(cells)
        day_type = self.day_type(cells)
        start, end = self.band(cells)
        boardings, b_suppressed = _k_rule(_count(self.cell(cells, "boardings"), "boardings"))
        raw_alightings = self.cell(cells, "alightings")
        alightings, a_suppressed = _k_rule(_count(raw_alightings, "alightings") if raw_alightings.strip() else None)
        key = (stop_id, route_code, day_type, start, end)
        if key in self.seen:
            raise _RowError("duplicate", None, str(self.seen[key]))
        self.seen[key] = row
        return Observation(stop_id, route_code, day_type, start, end, boardings, alightings, b_suppressed, a_suppressed)


def parse_upload(raw: bytes, catalog: Catalog, *, period_start: date, period_end: date) -> ParseResult:
    """Parse one uploaded CSV against ``catalog``; whole-file refusals raise
    :class:`UploadError`, row refusals are collected on the result."""
    if len(raw) > MAX_UPLOAD_BYTES:
        raise UploadError("too_large")
    text, encoding = _decode(raw)
    records = csv.reader(io.StringIO(text, newline=""))
    try:
        header = next(records, None)
        if not header or not any(h.strip() for h in header):
            raise UploadError("empty")
        index, ignored = _columns(header)
        result = ParseResult(encoding=encoding, ignored_columns=ignored)
        reader = _Reader(catalog, index, (period_start, period_end))
        data_rows = 0
        for row, cells in enumerate(records, start=2):
            if not any(c.strip() for c in cells):
                continue
            data_rows += 1
            if data_rows > MAX_DATA_ROWS:
                raise UploadError("too_many_rows")
            if len(cells) > len(header):
                result.reject(Rejection(row, "malformed_row"))
                continue
            try:
                result.observations.append(reader.observation(row, cells))
            except _RowError as exc:
                result.reject(Rejection(row, exc.code, exc.column, exc.value))
    except csv.Error as exc:
        raise UploadError("malformed_csv") from exc
    return result
