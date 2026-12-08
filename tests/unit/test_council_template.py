"""The council deck's tracked slide template: that it loads with the
layouts the deck builds on, that the committed file is the build script's
output, and that the deck follows whichever template it is given."""

from __future__ import annotations

import importlib.util
import io
import zipfile
from pathlib import Path

from pptx import Presentation

from api.office_files import COUNCIL_TEMPLATE, slides_bytes
from pipeline.agg_registry import METHOD_VERSION
from pipeline.reports.slide_geometry import BODY_LAYOUT, BODY_PLACEHOLDER, REFERENCE_SIZE, TITLE_LAYOUT
from tests.unit.test_council_office_files import _STAMP, _document, _footer, _slide_text

_SCRIPT = Path(__file__).resolve().parents[2] / "scripts" / "build_council_template.py"
_CREDIT = "出典: テストデータ (CC BY 4.0)"


def _builder():
    spec = importlib.util.spec_from_file_location("build_council_template", _SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_the_template_loads_with_the_layouts_and_placeholders_the_deck_needs():
    prs = Presentation(str(COUNCIL_TEMPLATE))
    layouts = {layout.name: layout for layout in prs.slide_layouts}
    assert {TITLE_LAYOUT, BODY_LAYOUT} <= set(layouts)
    assert 0 in {ph.placeholder_format.idx for ph in layouts[TITLE_LAYOUT].placeholders}
    body = {ph.placeholder_format.idx for ph in layouts[BODY_LAYOUT].placeholders}
    assert {0, BODY_PLACEHOLDER} <= body
    assert (prs.slide_width, prs.slide_height) == REFERENCE_SIZE


def test_the_template_is_small():
    assert COUNCIL_TEMPLATE.stat().st_size < 32 * 1024


def test_the_committed_template_is_what_the_script_builds(tmp_path):
    built = _builder().build(tmp_path / "council.pptx")
    with zipfile.ZipFile(COUNCIL_TEMPLATE) as committed, zipfile.ZipFile(built) as fresh:
        assert committed.namelist() == fresh.namelist()
        changed = [name for name in committed.namelist() if committed.read(name) != fresh.read(name)]
    assert not changed, f"rebuild pipeline/reports/templates/council.pptx with the script: {changed}"


def test_every_slide_is_built_on_a_template_layout_with_its_title_in_the_placeholder():
    doc = _document(snapshot=_STAMP)
    deck = Presentation(io.BytesIO(slides_bytes(doc)))
    assert [s.slide_layout.name for s in deck.slides] == [TITLE_LAYOUT, TITLE_LAYOUT, BODY_LAYOUT]
    assert deck.slides[0].shapes.title.text_frame.text == doc.title
    assert deck.slides[2].placeholders[BODY_PLACEHOLDER].text_frame.text.splitlines() == doc.notes


def test_every_slide_carries_the_method_version_the_snapshot_id_and_the_credit():
    deck = Presentation(io.BytesIO(slides_bytes(_document(snapshot=_STAMP, credit=_CREDIT))))
    for slide in deck.slides:
        footer = _footer(slide)
        assert METHOD_VERSION in footer and _STAMP.snapshot_id in footer and _CREDIT in footer


def test_a_replaced_template_restyles_the_deck_at_its_own_size(tmp_path):
    restyled = Presentation(str(COUNCIL_TEMPLATE))
    restyled.slide_width, restyled.slide_height = 9144000, 6858000
    path = tmp_path / "municipal.pptx"
    restyled.save(str(path))
    deck = Presentation(io.BytesIO(slides_bytes(_document(snapshot=_STAMP), template=path)))
    assert (deck.slide_width, deck.slide_height) == (9144000, 6858000)
    for slide in deck.slides:
        placed = [shape for shape in slide.shapes if not shape.is_placeholder]
        assert placed and all(shape.left + shape.width <= deck.slide_width for shape in placed)
        assert _STAMP.snapshot_id in _footer(slide)
        assert any(text for text in _slide_text(slide))
