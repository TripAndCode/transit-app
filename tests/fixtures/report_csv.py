"""A report CSV split into its preamble, column header and rows.

How many preamble rows sit above the header depends on the request's dates
(a holiday or heavy rain in the period adds annotation rows) and the agency's
feed (the credit), so a test finds the header instead of counting to it.
"""

import csv
import io
from typing import NamedTuple


class ReportCsv(NamedTuple):
    #: The single-cell rows above the header: the definition line first.
    preamble: list[str]
    header: list[str]
    rows: list[list[str]]


def read_report_csv(text: str) -> ReportCsv:
    """*text* split at its header, the first row of more than one cell: every
    preamble row is one cell and every report's header several."""
    lines = list(csv.reader(io.StringIO(text.lstrip("﻿"))))
    at = next(i for i, row in enumerate(lines) if len(row) > 1)
    return ReportCsv([row[0] for row in lines[:at]], lines[at], lines[at + 1 :])
