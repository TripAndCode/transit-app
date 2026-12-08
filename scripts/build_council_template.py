"""Build the council deck's slide template, pipeline/reports/templates/council.pptx.

The deck (api.office_files.slides_bytes) is built on this file's slide master
and two of its layouts, by name: ``Title Only`` for the headline and the
corridor slides, and ``Title and Content`` for the definitions slide, whose
body placeholder (idx 1) holds the definitions. A municipality restyles the
deck by replacing the file with its own, keeping those two layout names and
placeholders; tests/unit/test_council_template.py checks a file for them.

This script writes the app's own plain template: python-pptx's default
master, widened to 16:9, its unused layouts removed, its title and body
placeholders placed for the wider slide, and its document properties fixed
so that every build has the same parts. Run it from the repository root::

    python scripts/build_council_template.py
"""

from __future__ import annotations

import sys
from datetime import datetime, timezone
from pathlib import Path

from pptx import Presentation
from pptx.oxml.ns import qn
from pptx.util import Emu

TEMPLATE = Path(__file__).resolve().parents[1] / "pipeline" / "reports" / "templates" / "council.pptx"
LAYOUTS = ("Title Only", "Title and Content")

# 16:9, the shape a council room's projector shows.
WIDTH, HEIGHT = Emu(12192000), Emu(6858000)
MARGIN = Emu(457200)
TITLE_TOP, TITLE_HEIGHT = Emu(300000), Emu(600000)
BODY_TOP = Emu(1000000)
# The deck writes its footer from here down.
FOOTER_TOP = HEIGHT - Emu(650000)
# Neutral slate: the deck reads as a reference document.
INK = "2B333B"
TITLE_PT = 24
# Fixed, so the file's parts do not change from one build to the next.
BUILT = datetime(2026, 1, 1, tzinfo=timezone.utc)


def _place_title(shape) -> None:
    shape.left, shape.top, shape.width, shape.height = MARGIN, TITLE_TOP, WIDTH - 2 * MARGIN, TITLE_HEIGHT


def _place_body(shape) -> None:
    shape.left, shape.top = MARGIN, BODY_TOP
    shape.width, shape.height = WIDTH - 2 * MARGIN, FOOTER_TOP - BODY_TOP - Emu(50000)


def _title_style(master) -> None:
    """A title left-aligned, 24 pt, bold, in the ink colour, set on the
    master's title style so every layout inherits it."""
    level = master.element.find(f".//{qn('p:titleStyle')}/{qn('a:lvl1pPr')}")
    level.set("algn", "l")
    run = level.find(qn("a:defRPr"))
    run.set("sz", str(int(TITLE_PT * 100)))
    run.set("b", "1")
    fill = run.find(qn("a:solidFill"))
    for child in list(fill):
        fill.remove(child)
    colour = fill.makeelement(qn("a:srgbClr"), {"val": INK})
    fill.append(colour)


def build(path: Path = TEMPLATE) -> Path:
    prs = Presentation()
    prs.slide_width, prs.slide_height = WIDTH, HEIGHT
    for layout in list(prs.slide_layouts):
        if layout.name not in LAYOUTS:
            prs.slide_layouts.remove(layout)
    for holder in (prs.slide_master, *prs.slide_layouts):
        for shape in holder.placeholders:
            kind = shape.placeholder_format.idx
            if kind == 0:
                _place_title(shape)
            elif kind == 1:
                _place_body(shape)
    _title_style(prs.slide_master)
    props = prs.core_properties
    props.title = "Council report"
    props.author = props.last_modified_by = "transit-app"
    props.created = props.modified = BUILT
    props.revision = 1
    path.parent.mkdir(parents=True, exist_ok=True)
    prs.save(str(path))
    return path


if __name__ == "__main__":
    written = build(Path(sys.argv[1]) if len(sys.argv) > 1 else TEMPLATE)
    print(f"wrote {written} ({written.stat().st_size} bytes)")
