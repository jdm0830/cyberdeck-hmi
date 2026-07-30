# CyberDeckOS — Core Models

"""Pydantic models for configuration validation."""

from __future__ import annotations

from typing import ClassVar, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator


class _Base(BaseModel):
    """Shared base enabling population by either the Python field name or its alias.

    Pydantic v2 defaults to ``populate_by_name=False``, which means a field
    declared with an ``alias`` can *only* be set via the alias. That silently
    drops values passed by the Python field name (e.g. ``DisplayConfig(width=…)``
    works but ``DisplayConfig(resolution_width=…)`` falls back to the default).
    Enabling it on a shared base keeps YAML aliases working while also letting
    Python callers and tests use the field names.
    """

    model_config = ConfigDict(populate_by_name=True)


class FontConfig(_Base):
    default: str = "ibm-plex-mono"
    size_header: int = 18
    size_body: int = 14
    size_small: int = 12


class ButtonConfig(_Base):
    padding: list[int] = Field(default_factory=lambda: [1, 2])
    min_height: int = 3


class ThemeConfig(_Base):
    primary: str = "#00d4aa"
    secondary: str = "#ffb800"
    background: str = "#1a1924"
    surface: str = "#232130"
    error: str = "#ff3366"
    success: str = "#00ff88"
    text: str = "#cfc9e8"
    muted: str = "#6c6782"
    border: str = "#2e2c3d"
    accent_warm: str = "#ffb800"
    accent_cool: str = "#00d4aa"
    defcon_red: str = "#ff4444"
    defcon_glow: str = "#ffb800"
    font: FontConfig = Field(default_factory=FontConfig)
    border_style: Literal["round", "solid", "none"] = "round"
    button: ButtonConfig = Field(default_factory=ButtonConfig)
    ascii_art: bool = True
    ascii_art_font: Literal["block", "slant", "small"] = "block"
    defcon_mode: bool = True


class DisplayConfig(_Base):
    resolution_width: int = Field(default=480, alias="width")
    resolution_height: int = Field(default=320, alias="height")
    orientation: Literal["landscape", "portrait"] = "landscape"
    font_scale: float = 1.2
    touch_feedback: bool = True
    haptic_feedback: bool = False
    show_scrollbars: bool = False
    auto_hide_cursor: bool = True


class SplashConfig(_Base):
    enabled: bool = True
    duration_ms: int = 2000
    logo_text: str = "CyberDeckOS"
    logo_subtext: str = "v1.0.0"
    spinner: bool = True
    show_boot_log: bool = False
    ascii_art_file: str | None = None


class BootConfig(_Base):
    splash: SplashConfig = Field(default_factory=SplashConfig)


class AuthConfig(_Base):
    enabled: bool = True
    method: Literal["pin", "password", "none"] = "pin"
    max_attempts: int = 3
    lockout_duration_seconds: int = 30
    pin_length: int = 4
    allow_password_fallback: bool = True
    background: str = "default"
    session_timeout_seconds: int = 0
    ascii_art_file: str | None = None


class MenuItem(_Base):
    id: str
    label: str
    icon: str = ""
    color: str = ""
    about: str = ""  # one-line description for the fb tool-detail screen
    type: Literal["submenu", "command", "internal"]
    exec: str | None = None
    working_directory: str | None = None
    env: dict[str, str] | None = None
    confirm: bool = False
    confirm_message: str = "Are you sure?"
    terminal: bool = False
    background: bool = False
    action: str | None = None
    items: list[MenuItem] = Field(default_factory=list)

    # Guard against pathologically deep menu trees: a 320px-tall screen can
    # only show a handful of levels, and unbounded recursion risks stack
    # exhaustion during validation/rendering. Config is author-controlled so
    # this is purely defensive.
    MAX_DEPTH: ClassVar[int] = 10

    @model_validator(mode="after")
    def _check_depth(self) -> MenuItem:
        def depth(item: MenuItem, level: int) -> int:
            if level > MenuItem.MAX_DEPTH:
                raise ValueError(f"Menu nesting exceeds maximum depth of {MenuItem.MAX_DEPTH}")
            return max((depth(child, level + 1) for child in item.items), default=level)

        depth(self, 1)
        return self


class MenuConfig(_Base):
    style: Literal["grid", "list", "sidebar"] = "grid"
    columns: int = 2
    show_icons: bool = True
    show_back_button: bool = True
    back_label: str = "< Back"
    breadcrumb: bool = True
    items: list[MenuItem] = Field(default_factory=list)


class OnLaunchConfig(_Base):
    flash_message: bool = True
    show_terminal: bool = False
    confirm_exit: bool = True


class GlobalConfig(_Base):
    env: dict[str, str] = Field(default_factory=dict)
    working_directory: str | None = None
    on_launch: OnLaunchConfig = Field(default_factory=OnLaunchConfig)


class KeyboardConfig(_Base):
    enabled: bool = True
    layout: Literal["qwerty", "numeric", "compact"] = "qwerty"
    is_floating: bool = Field(default=True, alias="float")
    height_ratio: float = 0.45


class Config(_Base):
    meta: dict = Field(default_factory=dict)
    boot: BootConfig = Field(default_factory=BootConfig)
    login: AuthConfig = Field(default_factory=AuthConfig)
    display: DisplayConfig = Field(default_factory=DisplayConfig)
    theme: ThemeConfig = Field(default_factory=ThemeConfig)
    global_: GlobalConfig = Field(default_factory=GlobalConfig, alias="global")
    keyboard: KeyboardConfig = Field(default_factory=KeyboardConfig)
    menu: MenuConfig = Field(default_factory=MenuConfig)

    def __repr__(self) -> str:
        name = self.meta.get("name", "CyberDeckOS")
        return f"<Config name={name!r} boot={self.boot.splash.enabled} login={self.login.enabled}>"


MenuItem.model_rebuild()
