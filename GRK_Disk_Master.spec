# -*- mode: python ; coding: utf-8 -*-
"""
PyInstaller spec for GRK Disk Master Pro v2.

Build:
    pyinstaller GRK_Disk_Master.spec --clean --noconfirm

The new shell (`app_v2.GRKApp`) is loaded dynamically by `main.py`, so
PyInstaller's static analysis can miss some deferred imports. List them
explicitly in `hiddenimports` to be safe.
"""

a = Analysis(
    ['main.py'],
    pathex=[],
    binaries=[],
    datas=[],
    hiddenimports=[
        # New v2 shell + sections (deferred imports inside _build_section)
        'app_v2',
        'theme',
        'toasts',
        'palette',
        'stepper',
        'disks_view',
        'disk_ops',
        'forensic_engine',
        'forensics_view',
        'usb_view',
        'linux_view',
        # Phase 7: async I/O reader + checkpoint persistence
        'async_reader',
        'scan_state',
        # Legacy backend
        'core.sys_tools',
        # Pillow used for image previews and gallery thumbnails
        'PIL.Image',
        'PIL.ImageTk',
        # Win32 OVERLAPPED I/O for async reader
        'win32file',
        'win32event',
        'pywintypes',
    ],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[
        'tkinter.test',
        'unittest',
    ],
    noarchive=False,
    optimize=0,
)
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.datas,
    [],
    name='GRK_Disk_Master',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,
    upx_exclude=[],
    runtime_tmpdir=None,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    uac_admin=True,
    icon=None,
)
