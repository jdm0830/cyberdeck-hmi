# CyberDeckOS — Core Models

"""Pydantic models for configuration validation."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field


class ThemeConfig(BaseModel):
    """Color theme definition."""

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
    border_style: Literal["round", "solid", "none"] = "round"


class DisplayConfig(BaseModel):
    """Display and touch settings."""

    resolution_width: int = Field(default=480, alias="width")
    resolution_height: int = Field(default=320, alias="height")
    orientation: Literal["landscape", "portrait"] = "landscape"
    font_scale: float = 1.2
    touch_feedback: bool = True
    auto_hide_cursor: bool = True


class BootConfig(BaseModel):
    """Boot loader settings."""

    enabled: bool = True
    duration_ms: int = 2000
    logo_text: str = "CyberDeckOS"
    logo_subtext: str = "v1.0.0"
    spinner: bool = True
    show_boot_log: bool = False
    ascii_art_file: str | None = None


class AuthConfig(BaseModel):
    """Login / authentication settings."""

    enabled: bool = True
    method: Literal["pin", "password", "none"] = "pin"
    max_attempts: int = 3
    lockout_duration_seconds: int = 30
    pin_length: int = 4
    ascii_art_file: str | None = None


class MenuItem(BaseModel):
    """Single menu item (leaf or branch)."""

    id: str
    label: str
    icon: str = ""
    color: str = ""
    type: Literal["submenu", "command", "internal"]
    exec: str | None = None
    working_directory: str | None = None
    env: dict[str, str] | None = None
    confirm: bool = False
    confirm_message: str = ""
    terminal: bool = False
    background: bool = False
    items: list["MenuItem"] = Field(default_factory=list)


class MenuConfig(BaseModel):
    """Top-level menu configuration."""

    style: Literal["grid", "list", "sidebar"] = "grid"
    columns: int = 2
    show_icons: bool = True
    show_back_button: bool = True
    back_label: str = "< Back"
    breadcrumb: bool = True
    items: list[MenuItem] = Field(default_factory=list)


class Config(BaseModel):
    """Root configuration object loaded from YAML."""

    meta: dict = Field(default_factory=dict)
    boot: BootConfig = Field(default_factory=BootConfig)
    login: AuthConfig = Field(default_factory=AuthConfig)
    display: DisplayConfig = Field(default_factory=DisplayConfig)
    theme: ThemeConfig = Field(default_factory=ThemeConfig)
    menu: MenuConfig = Field(default_factory=MenuConfig)
