"""
GRK DISK MASTER PRO — application entry point.

Launches the Material 3 shell (``app_v2.GRKApp``), which is now the only UI.
The legacy "classic" Tkinter window (``DiskManagerApp``) and the ``--classic``
flag were retired in the Sprint-6 cleanup; the carving engine that used to live
here moved to ``core.carving_engine`` in Sprint 2.

Requires administrator privileges for sector-level disk access — handled by
``run_as_admin.bat`` and the PyInstaller UAC manifest (``uac_admin=True``).
"""
from __future__ import annotations

import sys

__version__ = "2.0.0"


def _fatal(message: str) -> None:
    """Surface a startup failure on stderr and, if possible, a dialog."""
    print(f"[GRK] {message}", file=sys.stderr)
    try:
        from tkinter import messagebox
        messagebox.showerror("GRK Disk Master", message)
    except Exception:
        pass


def main() -> int:
    if "--version" in sys.argv:
        print(f"GRK Disk Master Pro {__version__}")
        return 0
    try:
        from app_v2 import GRKApp
    except Exception as exc:  # pragma: no cover - startup-only path
        _fatal(f"No se pudo iniciar GRK Disk Master:\n{exc}")
        return 1
    GRKApp().mainloop()
    return 0


if __name__ == "__main__":
    sys.exit(main())
