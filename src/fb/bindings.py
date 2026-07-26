# CyberDeck framebuffer HMI — live text bindings

"""Resolve ``{name}`` placeholders in a text value against live providers.

A **provider** is a zero-arg callable returning the current string for one key
(``clock`` -> ``"08:15"``). :func:`render_template` swaps every ``{key}`` for
its provider's output; keys without a provider are left verbatim (so a stray
brace never crashes and the paginator's ``{page}`` — already substituted before
the runtime sees it — is untouched here). :func:`binding_keys` reports which
provider-backed placeholders a template uses, so the runtime knows whether a
region is live and worth re-evaluating.

Kept pure and provider-agnostic: the deck wires real services in
:mod:`src.fb.providers`; tests pass fakes.
"""

from __future__ import annotations

import re
from collections.abc import Callable

Provider = Callable[[], str]

_PLACEHOLDER = re.compile(r"\{(\w+)\}")


def render_template(template: str, providers: dict[str, Provider]) -> str:
    """*template* with each ``{key}`` replaced by ``providers[key]()``.

    Unknown keys are left as ``{key}``. A provider that raises yields ``"?"``
    for its slot rather than taking down the render loop.
    """

    def _sub(match: re.Match[str]) -> str:
        key = match.group(1)
        provider = providers.get(key)
        if provider is None:
            return match.group(0)
        try:
            return provider()
        except Exception:  # noqa: BLE001 — a flaky sensor must not kill the UI
            return "?"

    return _PLACEHOLDER.sub(_sub, template)


def binding_keys(template: str, providers: dict[str, Provider]) -> set[str]:
    """The provider-backed placeholder keys present in *template*."""
    return {k for k in _PLACEHOLDER.findall(template) if k in providers}
