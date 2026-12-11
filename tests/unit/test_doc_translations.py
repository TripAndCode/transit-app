"""Human docs come in Japanese/English pairs that stay in step, and their links resolve.

A pair is a doc and its translation, side by side: ``X.md`` + ``X.ja.md`` (English
base), ``X.md`` + ``X.en.md`` (Japanese base), ``X.ja.md`` + ``X.en.md``, or ``ja.md`` +
``en.md``. Prose is translated and structure is not, so a pair shares its heading
outline, its fenced code (``<…>`` placeholders aside), its link targets and its images.
Every pair outside ``frontend/public/``, which the app serves itself, names its partner
near the top so a reader can switch language.
"""

from __future__ import annotations

import html
import os
import re
import subprocess
import unicodedata
from collections import Counter
from collections.abc import Iterable, Iterator
from dataclasses import dataclass
from pathlib import Path, PurePosixPath
from posixpath import normpath
from typing import Literal
from urllib.parse import unquote

import pytest

ROOT = Path(__file__).resolve().parents[2]

_PROCESS_DOCS = frozenset({"AGENTS.md", "CLAUDE.md"})
_PROCESS_DIRS = (".claude/", ".agents/", ".codex/", ".github/", "docs/superpowers/")
_APP_SERVED = "frontend/public/"
_SWITCH_WINDOW = 5

_FENCE = re.compile(r"^\s*(`{3,}|~{3,})(.*)$")
_HEADING = re.compile(r"^(#{1,6})\s+(.*?)\s*#*\s*$")
_INLINE_CODE = re.compile(r"`[^`]*`")
_CODE_SPAN_SPLIT = re.compile(f"({_INLINE_CODE.pattern})")
# Paired `_`/`__` emphasis only: a lone `_` inside or after a word stays, as in `snake_case_`.
_EMPHASIS = re.compile(r"(?<!\w)(_{1,2})(?=\S)(.+?)(?<=\S)\1(?!\w)")
_LINK = re.compile(r'(!?)\[((?:[^\[\]]|\[[^\]]*\])*)\]\(\s*<?([^)\s>]+)>?(?:\s+"[^"]*")?\s*\)')
_PLACEHOLDER = re.compile(r"<[^<>\n]+>")
_SCHEME = re.compile(r"^[a-zA-Z][a-zA-Z0-9+.-]*:")
_LANG_SUFFIX = re.compile(r"\.(ja|en)\.md$")
# A language token stands alone between separators: pulse.en.webp, deed.ja, user-manual/en.md.
_LANG_TOKEN = re.compile(r"(?<=[./])(ja|en)(?=[./]|$)")


@dataclass(frozen=True, order=True)
class DocPair:
    first: str
    second: str


def tracked_docs() -> list[str]:
    listed = subprocess.run(
        ["git", "-C", str(ROOT), "ls-files", "-z", "*.md"],
        capture_output=True,
        text=True,
        check=True,
    ).stdout
    return sorted(
        path for path in listed.split("\0") if path and path not in _PROCESS_DOCS and not path.startswith(_PROCESS_DIRS)
    )


def discover_pairs(paths: Iterable[str]) -> list[DocPair]:
    present = set(paths)
    pairs: set[DocPair] = set()
    for path in present:
        name = PurePosixPath(path).name
        if name == "ja.md":
            partners = [str(PurePosixPath(path).with_name("en.md"))]
        elif name.endswith(".ja.md"):
            partners = [path.removesuffix(".ja.md") + ".en.md"]
        elif name == "en.md" or name.endswith(".en.md"):
            continue
        else:
            stem = path.removesuffix(".md")
            partners = [stem + ".ja.md", stem + ".en.md"]
        partner = next((p for p in partners if p in present), None)
        if partner:
            pairs.add(DocPair(path, partner))
    return sorted(pairs)


def _marked_language(path: str) -> str | None:
    name = PurePosixPath(path).name
    if name in ("ja.md", "en.md"):
        return name[:2]
    match = _LANG_SUFFIX.search(name)
    return match.group(1) if match else None


def language_of(path: str, partner: str) -> Literal["ja", "en"]:
    marked = _marked_language(path) or ("en" if _marked_language(partner) == "ja" else "ja")
    return "ja" if marked == "ja" else "en"


def _switch_line(path: str, partner: str) -> str:
    name = PurePosixPath(partner).name
    if language_of(path, partner) == "en":
        return f"English | [日本語]({name})"
    return f"[English]({name}) | 日本語"


def _split(lines: list[str]) -> tuple[list[str], list[str]]:
    """Prose lines, and the body of each fenced block."""
    prose: list[str] = []
    blocks: list[str] = []
    fence: str | None = None
    body: list[str] = []
    for line in lines:
        match = _FENCE.match(line)
        if fence is None:
            if match:
                fence, body = match.group(1), []
            else:
                prose.append(line)
        elif (
            match and match.group(1)[0] == fence[0] and len(match.group(1)) >= len(fence) and not match.group(2).strip()
        ):
            blocks.append("\n".join(body))
            fence = None
        else:
            body.append(line)
    return prose, blocks


def _links(prose: list[str]) -> Iterator[tuple[bool, str]]:
    for line in prose:
        for match in _LINK.finditer(_INLINE_CODE.sub("", line)):
            yield match.group(1) == "!", match.group(3)


def _slug_char(c: str) -> bool:
    # GitHub keeps letters, marks, decimal and letter numbers (Ⅰ, １) and connector
    # punctuation (_, ＿); other numbers such as ① and ² drop like punctuation.
    category = unicodedata.category(c)
    return c in " -" or category[0] in "LM" or category in ("Nd", "Nl", "Pc")


def github_slug(heading_text: str) -> str:
    text = _LINK.sub(lambda m: m.group(2), heading_text)
    pieces = _CODE_SPAN_SPLIT.split(text)
    plain = "".join(
        piece[1:-1] if i % 2 else _EMPHASIS.sub(r"\2", html.unescape(piece)) for i, piece in enumerate(pieces)
    )
    return "".join(c for c in plain.strip().lower() if _slug_char(c)).replace(" ", "-")


def _anchors(text: str) -> set[str]:
    prose, _ = _split(text.splitlines())
    seen: Counter[str] = Counter()
    anchors: set[str] = set()
    for line in prose:
        if match := _HEADING.match(line):
            slug = github_slug(match.group(2))
            anchors.add(f"{slug}-{seen[slug]}" if seen[slug] else slug)
            seen[slug] += 1
    return anchors


def _resolve(doc: str, target: str) -> str:
    path = unquote(target)
    if path.startswith("/"):
        return normpath(path.lstrip("/"))
    return normpath(str(PurePosixPath(doc).parent / path))


def _link_key(doc: str, target: str) -> str:
    """What a link points at, with the language taken out, so a pair's links compare equal."""
    target = target.split("#", 1)[0]
    if not _SCHEME.match(target):
        target = _LANG_SUFFIX.sub(".md", _resolve(doc, target))
    return _LANG_TOKEN.sub("LANG", target)


def _shape(path: str, text: str, partner: str) -> dict[str, object]:
    lines = text.splitlines()
    switch = _switch_line(path, partner)
    if not path.startswith(_APP_SERVED) and switch in lines[:_SWITCH_WINDOW]:
        lines.remove(switch)
    prose, blocks = _split(lines)
    links: Counter[str] = Counter()
    images: Counter[str] = Counter()
    for is_image, target in _links(prose):
        if not target.startswith("#"):
            (images if is_image else links)[_link_key(path, target)] += 1
    return {
        "outline": [len(m.group(1)) for line in prose if (m := _HEADING.match(line))],
        "code": [_PLACEHOLDER.sub("<>", block) for block in blocks],
        "links": links,
        "images": images,
    }


def _difference(name: str, mine: object, theirs: object) -> str:
    if isinstance(mine, Counter) and isinstance(theirs, Counter):
        here, there = sorted((mine - theirs).elements()), sorted((theirs - mine).elements())
        return f"{name} differ: only here {here}, only there {there}"
    assert isinstance(mine, list) and isinstance(theirs, list)
    pairs = zip(mine, theirs, strict=False)
    at = next((i for i, (a, b) in enumerate(pairs) if a != b), min(len(mine), len(theirs)))
    return f"{name} differ from item {at + 1} ({len(mine)} items here, {len(theirs)} there)"


def pair_problems(first: str, first_text: str, second: str, second_text: str) -> list[str]:
    mine, theirs = _shape(first, first_text, second), _shape(second, second_text, first)
    problems = [
        f"{first} vs {second}: {_difference(name, mine[name], theirs[name])}"
        for name in ("outline", "code", "links", "images")
        if mine[name] != theirs[name]
    ]
    for path, text, partner in ((first, first_text, second), (second, second_text, first)):
        switch = _switch_line(path, partner)
        if not path.startswith(_APP_SERVED) and switch not in text.splitlines()[:_SWITCH_WINDOW]:
            problems.append(f"{path}: switch line {switch!r} is not in its first {_SWITCH_WINDOW} lines")
    return problems


def _exists(root: Path, rel: str) -> bool:
    """Exact-case existence, so a case-insensitive filesystem agrees with CI's."""
    here = root
    for part in PurePosixPath(rel).parts:
        if not here.is_dir() or part not in os.listdir(here):
            return False
        here = here / part
    return True


def doc_problems(path: str, text: str, root: Path) -> list[str]:
    prose, _ = _split(text.splitlines())
    problems: list[str] = []
    for _, target in _links(prose):
        if _SCHEME.match(target):
            continue
        base, _, fragment = target.partition("#")
        fragment = unquote(fragment)
        if not base:
            if fragment not in _anchors(text):
                problems.append(f"{path}: anchor {target!r} names no heading")
            continue
        rel = _resolve(path, base)
        if rel == ".." or rel.startswith("../") or not _exists(root, rel):
            problems.append(f"{path}: link {target!r} is missing")
        elif fragment and rel.endswith(".md"):
            if fragment not in _anchors((root / rel).read_text(encoding="utf-8")):
                problems.append(f"{path}: anchor {target!r} names no heading in {rel}")
    return problems


EN_GUIDE = """# Guide

English | [日本語](guide.ja.md)

## Setup

See [operations](../operations.md#load-data) and the
[licence](https://creativecommons.org/licenses/by/4.0/deed.en).

```bash
make serve PORT=<port>
```

![Pulse](images/pulse.en.webp)

## Notes

Done.
"""

JA_GUIDE = """# ガイド

[English](guide.md) | 日本語

## 準備

[運用](../operations.ja.md#データの読み込み)と
[ライセンス](https://creativecommons.org/licenses/by/4.0/deed.ja)を参照してください。

```bash
make serve PORT=<ポート>
```

![概況](images/pulse.ja.webp)

## 補足

以上です。
"""


def _guide_problems(ja_text: str) -> list[str]:
    return pair_problems("docs/guide.md", EN_GUIDE, "docs/guide.ja.md", ja_text)


def _read(path: str) -> str:
    return (ROOT / path).read_text(encoding="utf-8")


def test_discovery_pairs_every_naming_form():
    paths = [
        "README.md",
        "README.ja.md",
        "docs/methodology.md",
        "docs/methodology.en.md",
        "frontend/public/legal/terms.ja.md",
        "frontend/public/legal/terms.en.md",
        "frontend/public/user-manual/ja.md",
        "frontend/public/user-manual/en.md",
        "docs/architecture.md",
    ]
    assert discover_pairs(paths) == [
        DocPair("README.md", "README.ja.md"),
        DocPair("docs/methodology.md", "docs/methodology.en.md"),
        DocPair("frontend/public/legal/terms.ja.md", "frontend/public/legal/terms.en.md"),
        DocPair("frontend/public/user-manual/ja.md", "frontend/public/user-manual/en.md"),
    ]


def test_tracked_docs_leave_out_process_docs():
    docs = tracked_docs()
    assert "README.md" in docs and "docs/methodology.md" in docs
    process = (".claude/", ".agents/", ".codex/", ".github/", "docs/superpowers/")
    assert [d for d in docs if d in {"AGENTS.md", "CLAUDE.md"} or d.startswith(process)] == []


def test_language_of():
    assert language_of("README.md", "README.ja.md") == "en"
    assert language_of("README.ja.md", "README.md") == "ja"
    assert language_of("docs/methodology.md", "docs/methodology.en.md") == "ja"
    assert language_of("frontend/public/user-manual/ja.md", "frontend/public/user-manual/en.md") == "ja"
    assert language_of("frontend/public/user-manual/en.md", "frontend/public/user-manual/ja.md") == "en"


def test_github_slug_matches_github():
    assert github_slug("Load data") == "load-data"
    assert github_slug("停留所（全事業者）") == "停留所全事業者"
    assert github_slug("日種別・事業者の比較") == "日種別事業者の比較"
    assert github_slug("`make check` and CI") == "make-check-and-ci"
    assert github_slug("`agg_route_daily` rows") == "agg_route_daily-rows"
    assert github_slug("The [Ask](ask-tab.md) tab") == "the-ask-tab"
    assert github_slug("手順①") == "手順"
    assert github_slug("例 ①②") == "例-"
    assert github_slug("x²") == "x"
    assert github_slug("a＿b") == "a＿b"
    assert github_slug("ステップ１") == "ステップ１"
    assert github_slug("第Ⅰ部") == "第ⅰ部"
    assert github_slug("Q&amp;A") == "qa"
    assert github_slug("`a&amp;b` code") == "aampb-code"
    assert github_slug("_emphasis_ heading") == "emphasis-heading"
    assert github_slug("__bold__ and _it_ x") == "bold-and-it-x"
    assert github_slug("__init__ method") == "init-method"
    assert github_slug("`__init__` method") == "__init__-method"
    assert github_slug("snake_case_ end") == "snake_case_-end"


def test_clean_pair_has_no_problems():
    assert _guide_problems(JA_GUIDE) == []


def test_outline_mismatch_is_reported():
    problems = _guide_problems(JA_GUIDE.replace("## 補足", "### 補足"))
    assert len(problems) == 1 and "outline" in problems[0]


def test_code_mismatch_is_reported():
    problems = _guide_problems(JA_GUIDE.replace("make serve", "make server"))
    assert len(problems) == 1 and "code" in problems[0]


def test_placeholders_may_differ():
    en = "# A\n\nEnglish | [日本語](a.ja.md)\n\n```\nls <newest>/<file name>\n```\n"
    ja = "# エー\n\n[English](a.md) | 日本語\n\n```\nls <最新>/<ファイル名>\n```\n"
    assert pair_problems("a.md", en, "a.ja.md", ja) == []


def test_link_mismatch_is_reported():
    problems = _guide_problems(JA_GUIDE.replace("以上です。", "[設計](../architecture.md)も参照してください。"))
    assert len(problems) == 1 and "links" in problems[0]


def test_language_token_links_compare_equal():
    en = "# A\n\nEnglish | [日本語](a.ja.md)\n\n[b](b.md) [c](c.en.md) [d](https://x.org/deed.en)\n"
    ja = "# エー\n\n[English](a.md) | 日本語\n\n[b](b.ja.md) [c](c.md) [d](https://x.org/deed.ja)\n"
    assert pair_problems("a.md", en, "a.ja.md", ja) == []


def test_image_mismatch_is_reported():
    problems = _guide_problems(JA_GUIDE.replace("pulse.ja.webp", "routes.ja.webp"))
    assert len(problems) == 1 and "images" in problems[0]


def test_missing_switch_line_is_reported():
    problems = _guide_problems(JA_GUIDE.replace("[English](guide.md) | 日本語\n\n", ""))
    assert len(problems) == 1 and "switch" in problems[0]


def test_switch_line_must_name_the_partner():
    problems = _guide_problems(JA_GUIDE.replace("[English](guide.md)", "[English](other.md)"))
    assert any("switch" in p for p in problems)


def test_app_served_pair_needs_no_switch_line():
    ja = "# 規約\n\n本文です。\n"
    en = "# Terms\n\nBody.\n"
    assert pair_problems("frontend/public/legal/x.ja.md", ja, "frontend/public/legal/x.en.md", en) == []


def test_links_in_code_are_not_links(tmp_path):
    text = "# A\n\nWrite `[x](nope.md)` like this.\n\n```markdown\n[y](gone.md#nowhere)\n```\n"
    assert doc_problems("docs/a.md", text, tmp_path) == []
    en = "# A\n\nEnglish | [日本語](a.ja.md)\n\nWrite `[x](nope.md)` like this.\n"
    ja = "# エー\n\n[English](a.md) | 日本語\n\nこのように書きます。\n"
    assert pair_problems("a.md", en, "a.ja.md", ja) == []


def test_missing_relative_target_is_reported(tmp_path):
    (tmp_path / "docs").mkdir()
    problems = doc_problems("docs/a.md", "# A\n\n[b](b.md)\n", tmp_path)
    assert len(problems) == 1 and "missing" in problems[0]
    (tmp_path / "docs" / "b.md").write_text("# B\n", encoding="utf-8")
    assert doc_problems("docs/a.md", "# A\n\n[b](b.md)\n", tmp_path) == []


def test_link_outside_the_repo_is_reported(tmp_path):
    (tmp_path / "repo").mkdir()
    (tmp_path / "outside.md").write_text("# O\n", encoding="utf-8")
    problems = doc_problems("a.md", "# A\n\n[o](../outside.md)\n", tmp_path / "repo")
    assert len(problems) == 1 and "missing" in problems[0]


def test_broken_anchor_is_reported(tmp_path):
    (tmp_path / "docs").mkdir()
    (tmp_path / "docs" / "b.md").write_text("# B\n\n## 停留所（全事業者）\n", encoding="utf-8")
    text = (
        "# A\n\n## Load data\n\n## 例\n\n## 例\n\n"
        "[ok](#load-data) [ok](#例-1) [ok](b.md#停留所全事業者)\n"
        "[bad](#nope) [bad](#例-2) [bad](b.md#停留所)\n"
    )
    problems = doc_problems("docs/a.md", text, tmp_path)
    assert len(problems) == 3 and all("anchor" in p for p in problems)
    for broken in ("'#nope'", "'#例-2'", "'b.md#停留所'"):
        assert any(broken in p for p in problems)


@pytest.mark.parametrize("pair", discover_pairs(tracked_docs()), ids=lambda p: p.first)
def test_pair_is_in_step(pair):
    assert pair_problems(pair.first, _read(pair.first), pair.second, _read(pair.second)) == []


@pytest.mark.parametrize("path", tracked_docs())
def test_doc_links_resolve(path: str):
    assert doc_problems(path, _read(path), ROOT) == []


def test_every_doc_has_a_partner():
    paired = {p for pair in discover_pairs(tracked_docs()) for p in (pair.first, pair.second)}
    assert sorted(set(tracked_docs()) - paired) == []
