"""Tests for core.errors — actionable error humanization."""
from __future__ import annotations

import pytest

from core.errors import format_error, humanize_error


class TestHumanizeError:
    def test_permission_error_instance(self):
        msg, hint = humanize_error(PermissionError("[WinError 5] Access is denied"))
        assert "permisos" in msg.lower()
        assert "administrador" in hint.lower()

    def test_access_denied_string(self):
        msg, hint = humanize_error("Access is denied")
        assert "permisos" in msg.lower()
        assert hint  # has an actionable step

    def test_device_in_use(self):
        msg, hint = humanize_error("The process cannot access the file because it is being used")
        assert "uso" in msg.lower()
        assert hint

    def test_not_found(self):
        msg, hint = humanize_error(FileNotFoundError("cannot find the path specified"))
        assert "no se encontr" in msg.lower()
        assert hint

    def test_timeout(self):
        msg, hint = humanize_error(TimeoutError("operation timed out"))
        assert "tard" in msg.lower()
        assert hint

    def test_no_space(self):
        msg, hint = humanize_error("There is not enough space on the disk")
        assert "espacio" in msg.lower()
        assert hint

    def test_io_bad_sectors(self):
        msg, hint = humanize_error("data error (cyclic redundancy check)")
        assert "lectura/escritura" in msg.lower() or "sectores" in msg.lower()
        assert "chkdsk" in hint.lower()

    def test_wmi(self):
        msg, hint = humanize_error("WMI query failed: invalid class")
        assert "windows" in msg.lower()
        assert hint

    def test_unknown_passthrough(self):
        msg, hint = humanize_error("Some very specific weird failure 42")
        assert msg == "Some very specific weird failure 42"
        assert hint == ""

    def test_empty_and_none(self):
        assert humanize_error("")[0] == "Ocurrió un error inesperado."
        assert humanize_error(None)[0] == "Ocurrió un error inesperado."

    def test_never_raises_on_weird_input(self):
        # objects whose str() works are fine; just must not raise
        humanize_error(12345)
        humanize_error(ValueError("x"))


class TestFormatError:
    def test_combines_message_and_hint(self):
        out = format_error(PermissionError("denied"))
        assert "→" in out
        assert "administrador" in out.lower()

    def test_no_hint_no_arrow(self):
        out = format_error("totally unknown error")
        assert "→" not in out
        assert out == "totally unknown error"

    def test_prefix(self):
        out = format_error("denied", prefix="No se pudo formatear: ")
        assert out.startswith("No se pudo formatear: ")

    @pytest.mark.parametrize("err", [
        PermissionError("x"), TimeoutError("x"), FileNotFoundError("x"),
        OSError("i/o error"), "WMI fail", "", None,
    ])
    def test_always_returns_str(self, err):
        assert isinstance(format_error(err), str)
