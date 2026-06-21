"""
Human-friendly, actionable error messages.

Disk/forensic operations fail with raw OS/WMI/diskpart errors that mean nothing
to a user ("[WinError 5] Access is denied"). This maps the common failure modes
to a short plain-language explanation plus a concrete next step, so the UI can
say *what happened* and *what to do* instead of dumping a stack-trace string.

Pure logic — no GUI imports — so it is unit-tested directly.
"""
from __future__ import annotations

# Each rule: (predicate over lowercased text, message, actionable hint).
# Order matters — the first matching rule wins, so put specific before generic.


def _matches(low: str, *needles: str) -> bool:
    return any(n in low for n in needles)


def humanize_error(err) -> tuple[str, str]:
    """Return ``(message, hint)`` for an exception or error string.

    ``message`` is a short what-happened sentence; ``hint`` is a concrete next
    step (may be empty). Never raises.
    """
    raw = ("" if err is None else str(err)).strip()
    low = raw.lower()

    # --- permissions / administrator -----------------------------------------
    if isinstance(err, PermissionError) or _matches(
            low, "access is denied", "acceso denegado", "denied", "winerror 5",
            "permiso", "privilege", "privilegio", "not elevated", "requires admin",
            "administrador"):
        return ("No hay permisos suficientes para acceder al disco.",
                "Cierra la app y ejecútala como administrador (run_as_admin.bat).")

    # --- device busy / locked ------------------------------------------------
    if _matches(low, "being used", "in use", "en uso", "locked", "bloquead",
                "sharing violation", "winerror 32", "winerror 33"):
        return ("El disco o volumen está en uso por otro proceso.",
                "Cierra los programas que usen la unidad (Explorador, antivirus) "
                "y vuelve a intentarlo.")

    # --- not found / disconnected --------------------------------------------
    if isinstance(err, FileNotFoundError) or _matches(
            low, "not found", "no such", "cannot find", "no existe", "no se encontr",
            "winerror 2", "winerror 3", "the system cannot find"):
        return ("No se encontró el dispositivo o archivo solicitado.",
                "Comprueba que la unidad sigue conectada y refresca la lista.")

    # --- timeout -------------------------------------------------------------
    if isinstance(err, TimeoutError) or _matches(
            low, "timed out", "timeout", "no respondió", "no respondio"):
        return ("La operación tardó demasiado y se canceló.",
                "Reinténtalo; si persiste, el disco puede tener sectores dañados.")

    # --- no space ------------------------------------------------------------
    if _matches(low, "no space", "not enough space", "disk full", "sin espacio",
                "espacio insuficiente", "winerror 112"):
        return ("No hay espacio suficiente en el destino.",
                "Libera espacio o elige otro destino.")

    # --- I/O / bad sectors ---------------------------------------------------
    if _matches(low, "i/o error", "input/output", "bad sector", "sector dañado",
                "cyclic redundancy", "crc", "winerror 1117", "device error"):
        return ("Error de lectura/escritura en el disco (posibles sectores dañados).",
                "Ejecuta un chequeo del disco (chkdsk) y vuelve a intentarlo.")

    # --- Windows disk subsystem (WMI / COM) ----------------------------------
    if _matches(low, "wmi", "pythoncom", "com_error", "0x80",
                "win32com", "invalid class"):
        return ("No se pudo consultar el subsistema de discos de Windows.",
                "Reinicia la app como administrador; si persiste, reinicia el "
                "servicio WMI de Windows.")

    # --- generic fallback ----------------------------------------------------
    if not raw:
        return ("Ocurrió un error inesperado.", "")
    return (raw, "")


def format_error(err, *, prefix: str = "") -> str:
    """One-line friendly string: ``message  →  hint`` (hint omitted if empty)."""
    msg, hint = humanize_error(err)
    head = f"{prefix}{msg}" if prefix else msg
    return f"{head}  →  {hint}" if hint else head
