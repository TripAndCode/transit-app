"""Build the council deck's slide template, pipeline/reports/templates/council.pptx.

The deck (api.office_files.slides_bytes) is built on this file's slide master
and the two layouts pipeline.reports.slide_geometry names: a title alone for
the headline and the corridor slides, and a title over a body placeholder for
the definitions.

The deck is restyled by editing this script and rebuilding: the committed
file must be this script's output, part for part
(tests/unit/test_council_template.py), so the template stays reproducible
and reviewable as code. The script writes python-pptx's default master,
widened to 16:9, its unused layouts removed, its title and body placeholders
placed by slide_geometry, its title style set, and its document properties
fixed so that every build has the same parts. Run it from the repository
root::

    python scripts/build_council_template.py
"""

from __future__ import annotations

import sys
from datetime import datetime, timezone
from pathlib import Path

from pptx import Presentation
from pptx.oxml.ns import qn
from pptx.util import Emu

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from pipeline.reports.slide_geometry import (  # noqa: E402  (sys.path injection above)
    BODY_LAYOUT,
    BODY_PLACEHOLDER,
    BODY_TOP,
    FOOTER_FROM_BOTTOM,
    MARGIN,
    REFERENCE_SIZE,
    TITLE_HEIGHT,
    TITLE_LAYOUT,
    TITLE_TOP,
)

TEMPLATE = ROOT / "pipeline" / "reports" / "templates" / "council.pptx"
WIDTH, HEIGHT = REFERENCE_SIZE
FOOTER_TOP = HEIGHT - FOOTER_FROM_BOTTOM
# Neutral slate: the deck reads as a reference document.
INK = "2B333B"
TITLE_PT = 24
# Fixed, so the file's parts do not change from one build to the next.
BUILT = datetime(2026, 1, 1, tzinfo=timezone.utc)


def _place_title(shape) -> None:
    shape.left, shape.top = Emu(MARGIN), Emu(TITLE_TOP)
    shape.width, shape.height = Emu(WIDTH - 2 * MARGIN), Emu(TITLE_HEIGHT)


def _place_body(shape) -> None:
    shape.left, shape.top = Emu(MARGIN), Emu(BODY_TOP)
    shape.width, shape.height = Emu(WIDTH - 2 * MARGIN), Emu(FOOTER_TOP - BODY_TOP - 50000)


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
    prs.slide_width, prs.slide_height = Emu(WIDTH), Emu(HEIGHT)
    for layout in list(prs.slide_layouts):
        if layout.name not in (TITLE_LAYOUT, BODY_LAYOUT):
            prs.slide_layouts.remove(layout)
    for holder in (prs.slide_master, *prs.slide_layouts):
        for shape in holder.placeholders:
            kind = shape.placeholder_format.idx
            if kind == 0:
                _place_title(shape)
            elif kind == BODY_PLACEHOLDER:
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
