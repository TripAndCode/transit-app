"""Pure-logic tests for `api.routers.admin`'s feature-doc helpers:
`_feature_doc_title` (title derivation, no filesystem/DB) and
`_list_feature_docs` (real filesystem glob against this repo's own
`docs/features/`, still no DB). Lives under `tests/unit/` per AGENTS.md's
"pure logic tests bypass DB fixtures" convention -- `tests/unit/conftest.py`
overrides the session-scoped `apply_schema` autouse fixture so these don't
need a reachable Postgres at all.

Also covers `_resolve_feature_doc_path`: the
single-file slug resolver used by `get_architecture_doc` to read one doc
directly instead of scanning the whole directory, with traversal
protection (charset validation + `Path.is_relative_to`).
"""

from __future__ import annotations

from pathlib import Path

from api.routers import admin
from api.routers.admin import (
    _feature_doc_title,
    _has_real_content,
    _list_feature_docs,
    _read_feature_doc,
    _resolve_feature_doc_path,
    _strip_language_switch,
)


def test_feature_doc_title_uses_leading_h1():
    assert _feature_doc_title("# Ask tab\n\nSome body text.\n", "fallback-slug") == "Ask tab"


def test_feature_doc_title_skips_leading_blank_lines():
    assert _feature_doc_title("\n\n  # Map tab\nbody", "fallback-slug") == "Map tab"


def test_feature_doc_title_falls_back_when_first_line_not_h1():
    # First non-blank line is an HTML comment, not a `# ` heading -- never
    # raises, falls back to the slug instead of guessing.
    assert _feature_doc_title("<!-- a comment -->\n# Real Title\n", "fallback-slug") == "fallback-slug"


def test_feature_doc_title_falls_back_on_empty_file():
    assert _feature_doc_title("", "fallback-slug") == "fallback-slug"
    assert _feature_doc_title("   \n\n  \n", "fallback-slug") == "fallback-slug"


def test_list_feature_docs_finds_real_repo_docs():
    """Enumeration is a live glob, not a hardcoded list -- these files exist
    in the actual repo tree (predate this item) and must be found."""
    slugs = {p.stem for p in _list_feature_docs()}
    assert "ask-tab" in slugs
    assert "map-tab" in slugs


def test_list_feature_docs_sorted_by_filename():
    paths = _list_feature_docs()
    assert paths == sorted(paths)


def test_list_feature_docs_skips_html_comment_only_placeholders(tmp_path, monkeypatch):
    """An HTML-comment-only `.md` file must never reach the admin UI."""
    (tmp_path / "real-tab.md").write_text("# Real Tab\n\nBody text.\n")
    (tmp_path / "placeholder-tab.md").write_text("<!-- just a comment -->\n")
    monkeypatch.setattr(admin, "_FEATURE_DOCS_DIR", Path(tmp_path))

    slugs = {p.stem for p in _list_feature_docs()}
    assert slugs == {"real-tab"}


def test_has_real_content_true_for_normal_markdown():
    assert _has_real_content("# Title\n\nBody text.\n") is True


def test_has_real_content_false_for_comment_only():
    assert _has_real_content("<!-- just a comment -->\n") is False


def test_has_real_content_false_for_empty_or_whitespace():
    assert _has_real_content("") is False
    assert _has_real_content("   \n\n  \n") is False


def test_has_real_content_true_when_comment_plus_real_text():
    assert _has_real_content("<!-- note -->\n# Title\nBody\n") is True


def test_resolve_feature_doc_path_accepts_valid_slug(tmp_path, monkeypatch):
    monkeypatch.setattr(admin, "_FEATURE_DOCS_DIR", Path(tmp_path))
    (tmp_path / "ask-tab.md").write_text("# Ask tab\n")
    resolved = _resolve_feature_doc_path("ask-tab")
    assert resolved == (tmp_path / "ask-tab.md").resolve()


def test_resolve_feature_doc_path_rejects_uppercase():
    assert _resolve_feature_doc_path("Ask-Tab") is None


def test_resolve_feature_doc_path_rejects_underscore_and_dot():
    assert _resolve_feature_doc_path("ask_tab") is None
    assert _resolve_feature_doc_path("ask.tab") is None


def test_resolve_feature_doc_path_rejects_parent_traversal(tmp_path, monkeypatch):
    monkeypatch.setattr(admin, "_FEATURE_DOCS_DIR", Path(tmp_path))
    assert _resolve_feature_doc_path("..") is None
    assert _resolve_feature_doc_path("../secrets") is None


def test_resolve_feature_doc_path_rejects_encoded_traversal_segment(tmp_path, monkeypatch):
    """A literal '%2e%2e' slug (as a path param would look after any upstream
    percent-decoding collapses it to '..') must still be rejected by the
    charset check -- '.' and '%' are both outside `[a-z0-9-]`."""
    monkeypatch.setattr(admin, "_FEATURE_DOCS_DIR", Path(tmp_path))
    assert _resolve_feature_doc_path("%2e%2e") is None
    assert _resolve_feature_doc_path("%2e%2efoo") is None


def test_resolve_feature_doc_path_rejects_absolute_path(tmp_path, monkeypatch):
    monkeypatch.setattr(admin, "_FEATURE_DOCS_DIR", Path(tmp_path))
    assert _resolve_feature_doc_path("/etc/passwd") is None


def test_resolve_feature_doc_path_rejects_slug_with_slash(tmp_path, monkeypatch):
    monkeypatch.setattr(admin, "_FEATURE_DOCS_DIR", Path(tmp_path))
    assert _resolve_feature_doc_path("sub/dir") is None


def test_resolve_feature_doc_path_returns_path_even_when_file_missing(tmp_path, monkeypatch):
    """Charset-valid slug that simply has no matching file still resolves to
    a path inside the docs dir -- existence is the caller's job (`is_file()`),
    so a missing doc 404s instead of raising."""
    monkeypatch.setattr(admin, "_FEATURE_DOCS_DIR", Path(tmp_path))
    resolved = _resolve_feature_doc_path("no-such-doc")
    assert resolved == (tmp_path / "no-such-doc.md").resolve()
    assert not resolved.is_file()


def test_listing_skips_language_variants(tmp_path, monkeypatch):
    (tmp_path / "a.md").write_text("# A\n\nEnglish\n")
    (tmp_path / "a.ja.md").write_text("# エー\n\n日本語\n")
    monkeypatch.setattr(admin, "_FEATURE_DOCS_DIR", Path(tmp_path))
    assert [p.name for p in _list_feature_docs()] == ["a.md"]


def test_read_feature_doc_serves_japanese_when_present(tmp_path, monkeypatch):
    (tmp_path / "a.md").write_text("# A\n\nEnglish\n")
    (tmp_path / "a.ja.md").write_text("# エー\n\n日本語\n")
    monkeypatch.setattr(admin, "_FEATURE_DOCS_DIR", Path(tmp_path))
    assert "日本語" in (_read_feature_doc("a", "ja") or "")
    assert "English" in (_read_feature_doc("a", "en") or "")


def test_read_feature_doc_falls_back_to_english(tmp_path, monkeypatch):
    (tmp_path / "a.md").write_text("# A\n\nEnglish\n")
    monkeypatch.setattr(admin, "_FEATURE_DOCS_DIR", Path(tmp_path))
    assert "English" in (_read_feature_doc("a", "ja") or "")


def test_read_feature_doc_falls_back_when_japanese_is_placeholder(tmp_path, monkeypatch):
    (tmp_path / "a.md").write_text("# A\n\nEnglish\n")
    (tmp_path / "a.ja.md").write_text("<!-- todo -->\n")
    monkeypatch.setattr(admin, "_FEATURE_DOCS_DIR", Path(tmp_path))
    assert "English" in (_read_feature_doc("a", "ja") or "")


def test_read_feature_doc_rejects_japanese_variant_outside_dir(tmp_path, monkeypatch):
    docs = tmp_path / "features"
    docs.mkdir()
    (docs / "a.md").write_text("# A\n\nEnglish\n")
    (tmp_path / "secret.md").write_text("# Secret\n\nsecret text\n")
    (docs / "a.ja.md").symlink_to(tmp_path / "secret.md")
    monkeypatch.setattr(admin, "_FEATURE_DOCS_DIR", docs)
    served = _read_feature_doc("a", "ja") or ""
    assert "English" in served
    assert "secret text" not in served


def test_read_feature_doc_is_none_for_missing_or_placeholder_base(tmp_path, monkeypatch):
    (tmp_path / "b.md").write_text("<!-- todo -->\n")
    (tmp_path / "b.ja.md").write_text("# ビー\n\n日本語\n")
    monkeypatch.setattr(admin, "_FEATURE_DOCS_DIR", Path(tmp_path))
    assert _read_feature_doc("missing", "ja") is None
    assert _read_feature_doc("b", "en") is None
    assert _read_feature_doc("b", "ja") is None
    assert _read_feature_doc("../secret", "ja") is None


def test_strip_language_switch():
    assert _strip_language_switch("# A\n\nEnglish | [日本語](a.ja.md)\n\nBody\n") == "# A\n\nBody\n"
    assert _strip_language_switch("# エー\n\n[English](a.md) | 日本語\n\n本文\n") == "# エー\n\n本文\n"
    prose = "# A\n\nWe ship 日本語 | English labels.\n"
    assert _strip_language_switch(prose) == prose
