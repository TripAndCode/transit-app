"""The frontend's own wording, read by the server wherever a file it writes says
what a screen says: a credit, an annotation. Read here rather than copied, so
the two never drift. The deploy image copies ``frontend/src`` next to this
package; each caller reads its block at import, so a missing file fails the
app's start instead of a download.
"""

import json
from functools import cache
from pathlib import Path
from typing import Any

FRONTEND_SRC = Path(__file__).resolve().parent.parent / "frontend" / "src"
UI_LANGS = ("ja", "en")


@cache
def _locale(lang: str) -> dict[str, Any]:
    return json.loads((FRONTEND_SRC / "i18n" / "locales" / f"{lang}.json").read_text(encoding="utf-8"))


def locale_block(name: str) -> dict[str, Any]:
    """The top-level *name* block of each UI language's locale file, by language."""
    return {lang: _locale(lang)[name] for lang in UI_LANGS}
