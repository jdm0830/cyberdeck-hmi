# CyberDeckOS — modular tool definitions

"""Load the pentesting toolkit from one YAML file per category.

``toolkit/<category>.yaml`` is the unit of authorship: editing "Recon" means
opening one reviewable file, and adding a category means adding a file — nothing
central lists them. Each file declares the category (its label, drawn icon and
colour family) and its tools, and each tool carries everything the UI needs to
present it: the command, whether it captures output or takes the terminal, its
own glyph and hue, and a one-line blurb for the detail screen.

Two derived properties keep the rest of the app oblivious to the file format:
:attr:`ToolDef.command` puts back the ``sudo`` prefix that ``root: true``
factored out, and :attr:`ToolDef.spec` rebuilds the ``(exec, interactive)`` pair
the menu tree has always been built from — capture-mode commands get the
``bash -c`` wrapper here rather than in the YAML, so the file stays a clean
command line.
"""

from __future__ import annotations

import functools
import os
from pathlib import Path
from typing import Literal

import yaml
from pydantic import BaseModel, model_validator

Spec = tuple[str, bool]  # (exec_string, is_interactive)

Mode = Literal["capture", "interactive"]


class ToolDef(BaseModel):
    """One tool: what it runs, how it runs, and how it looks."""

    id: str
    label: str
    exec: str
    mode: Mode = "capture"
    icon: str | None = None  # drawn glyph name; falls back to the category's
    icon_color: str | None = None  # hex hue; falls back to the category's
    badge: str | None = None  # small chip on the tile (e.g. "ref")
    root: bool = False  # prefix sudo when running
    package: str | None = None  # install override; else derived from the binary
    about: str = ""  # one-line blurb for the tool-detail screen
    example: bool = False  # kept in the YAML as a template, never shown as a tile

    @property
    def command(self) -> str:
        """The command line as typed, with the ``root`` sudo prefix restored."""
        return f"sudo {self.exec}" if self.root else self.exec

    @property
    def spec(self) -> Spec:
        """``(exec, interactive)`` — capture mode carries the shell wrapper.

        Capture commands are wrapped in ``bash -c`` so pipes, redirects and
        ``head`` work and the output lands in the linkified output screen;
        interactive ones are handed the real terminal verbatim.
        """
        if self.mode == "capture":
            return (f'bash -c "{self.command}"', False)
        return (self.command, True)

    @property
    def terminal(self) -> bool:
        """Does this tool want a real tty?"""
        return self.mode == "interactive"


class ToolCategory(BaseModel):
    """One ``toolkit/*.yaml`` file: a category and the tools inside it."""

    id: str
    label: str
    emoji: str = ""  # the Textual UI's menu glyph (the fb HMI draws `icon`)
    icon: str | None = None  # drawn glyph for the Explore grid tile
    hue: str | None = None  # colour family; the default hue for its tools
    order: int = 100  # sort position in the Explore grid
    tools: list[ToolDef] = []

    @model_validator(mode="after")
    def _check(self) -> ToolCategory:
        seen: set[str] = set()
        for tool in self.tools:
            if tool.id in seen:
                raise ValueError(f"category '{self.id}': duplicate tool id '{tool.id}'")
            seen.add(tool.id)
        return self

    def icon_for(self, tool: ToolDef) -> str | None:
        """The glyph to draw for *tool* — its own, else the category's."""
        return tool.icon or self.icon

    def hue_for(self, tool: ToolDef) -> str | None:
        """The hue to tint *tool*'s glyph — its own, else the category's."""
        return tool.icon_color or self.hue


def toolkit_dir() -> Path:
    """Where the category files live: ``$CYBERDECK_TOOLKIT_DIR`` or ``toolkit/``.

    Resolved against the source tree rather than the working directory so the
    HMI finds its tools whatever it was launched from.
    """
    if env := os.getenv("CYBERDECK_TOOLKIT_DIR"):
        return Path(env)
    return Path(__file__).resolve().parent.parent / "toolkit"


def load_categories(directory: Path | None = None) -> list[ToolCategory]:
    """Every category file, sorted by ``order`` then filename.

    Sorting on a declared ``order`` rather than a hand-kept list is what lets a
    new category be nothing but a new file.
    """
    path = directory or toolkit_dir()
    categories: list[tuple[int, str, ToolCategory]] = []
    seen: set[str] = set()
    for file in sorted(path.glob("*.yaml")):
        data = yaml.safe_load(file.read_text(encoding="utf-8"))
        if not isinstance(data, dict):
            raise ValueError(f"{file}: category YAML must be a mapping")
        category = ToolCategory.model_validate(data)
        if category.id in seen:
            raise ValueError(f"{file}: duplicate category id '{category.id}'")
        seen.add(category.id)
        categories.append((category.order, file.name, category))
    return [c for _, _, c in sorted(categories, key=lambda row: (row[0], row[1]))]


@functools.cache
def categories() -> tuple[ToolCategory, ...]:
    """:func:`load_categories` for the default directory, read once."""
    return tuple(load_categories())
