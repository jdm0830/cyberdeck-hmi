# CyberDeckOS — pytest fixtures

"""Shared test setup.

Widgets size themselves from the ``$deck-*`` layout tokens that the real
:class:`~src.app.CyberDeckApp` injects via ``get_css_variables`` (see
:mod:`src.layout`). Tests that mount a widget or screen inside a bare
``textual.app.App`` harness would otherwise hit ``UnresolvedVariableError``, so
this autouse fixture gives every test App the same default (roomy) tokens. The
real app still overrides them with density-correct values.
"""

from __future__ import annotations

import pytest
from textual.app import App

from src import layout


@pytest.fixture(autouse=True)
def _deck_layout_tokens(monkeypatch: pytest.MonkeyPatch) -> None:
    """Make the $deck-* layout tokens resolvable in any test App harness."""
    original = App.get_css_variables

    def patched(self: App) -> dict[str, str]:
        variables = original(self)
        # Defaults only — CyberDeckApp.get_css_variables re-applies the correct
        # density on top of these via dict.update.
        for key, value in layout.tokens(compact=False).items():
            variables.setdefault(key, value)
        return variables

    monkeypatch.setattr(App, "get_css_variables", patched)
