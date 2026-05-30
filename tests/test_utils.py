"""Tests for src/utils/paths and src/utils/validators."""

import os
from pathlib import Path

import pytest

from src.utils.paths import get_assets_dir, get_config_dir, get_data_dir, resolve_exec_path
from src.utils.validators import expand_env_vars, is_valid_hex_color, parse_resolution


class TestPaths:
    """Ensure path resolution helpers return correct directories."""

    def test_config_dir_exists(self, tmp_path, monkeypatch):
        monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
        d = get_config_dir()
        assert d.exists()
        assert str(d).endswith("cyberdeck")

    def test_data_dir_exists(self, tmp_path, monkeypatch):
        monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path))
        d = get_data_dir()
        assert d.exists()
        assert str(d).endswith("cyberdeck")

    def test_assets_dir_from_config_path(self, tmp_path):
        config_file = tmp_path / "cyberdeck.yaml"
        d = get_assets_dir(config_path=config_file)
        assert d == tmp_path

    def test_assets_dir_default(self, monkeypatch):
        # Just ensure it does not raise
        d = get_assets_dir()
        assert d is not None

    def test_resolve_exec_path_absolute(self):
        assert resolve_exec_path("/bin/ls") == Path("/bin/ls")

    def test_resolve_exec_path_found(self):
        # `sh` should exist on any POSIX system
        result = resolve_exec_path("sh")
        assert result is not None
        assert isinstance(result, Path)

    def test_resolve_exec_path_not_found(self):
        assert resolve_exec_path("not_a_real_command_12345") is None

    def test_resolve_exec_path_empty(self):
        assert resolve_exec_path("") is None


class TestValidators:
    """Colour and string validators."""

    @pytest.mark.parametrize("color", ["#fff", "#FFF", "#123abc", "#00D4AA"])
    def test_valid_hex_colors(self, color):
        assert is_valid_hex_color(color) is True

    @pytest.mark.parametrize("color", ["fff", "#gggggg", "#1234567", "red", "", "#12g"])
    def test_invalid_hex_colors(self, color):
        assert is_valid_hex_color(color) is False

    def test_expand_env_vars_curly(self, monkeypatch):
        monkeypatch.setenv("MY_VAR", "hello")
        assert expand_env_vars("prefix-${MY_VAR}-suffix") == "prefix-hello-suffix"

    def test_expand_env_vars_plain(self, monkeypatch):
        monkeypatch.setenv("FOO", "bar")
        assert expand_env_vars("$FOO-text") == "bar-text"

    def test_expand_env_vars_missing(self, monkeypatch):
        monkeypatch.delenv("MISSING_VAR", raising=False)
        assert expand_env_vars("${MISSING_VAR}") == ""

    def test_parse_resolution(self):
        assert parse_resolution("480x320") == (480, 320)

    def test_parse_resolution_uppercase(self):
        assert parse_resolution("800X600") == (800, 600)

    @pytest.mark.parametrize("bad", ["480", "480x320x240", "abcxdef", "480 * 320"])
    def test_parse_resolution_invalid(self, bad):
        with pytest.raises(ValueError):
            parse_resolution(bad)
