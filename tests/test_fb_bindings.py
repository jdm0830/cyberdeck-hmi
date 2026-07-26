# Tests — fb HMI live text bindings (template resolution, provider safety)

from __future__ import annotations

from src.fb.bindings import binding_keys, render_template


def _providers() -> dict:
    return {"clock": lambda: "08:15", "mem": lambda: "42%"}


def test_render_substitutes_known_keys() -> None:
    assert render_template("{mem} {clock}", _providers()) == "42% 08:15"


def test_render_leaves_unknown_keys_verbatim() -> None:
    # {page} is substituted by the paginator before the runtime sees it; an
    # unknown provider key must survive untouched, not crash.
    assert render_template("{page} {clock}", _providers()) == "{page} 08:15"


def test_render_no_placeholders_is_identity() -> None:
    assert render_template("static", _providers()) == "static"


def test_provider_exception_becomes_placeholder_glyph() -> None:
    def boom() -> str:
        raise RuntimeError("sensor gone")

    assert render_template("{batt}", {"batt": boom}) == "?"


def test_binding_keys_only_reports_backed_placeholders() -> None:
    assert binding_keys("{mem} {clock} {page}", _providers()) == {"mem", "clock"}
    assert binding_keys("no braces here", _providers()) == set()
