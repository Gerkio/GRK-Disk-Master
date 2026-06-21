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
    # Bundle the i18n catalogs (loaded at runtime by core.i18n).
    datas=[
        ('core/locales/es.json', 'core/locales'),
        ('core/locales/en.json', 'core/locales'),
    ],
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
        # core/ — pure engine & helpers (sys_tools is lazily imported)
        'core.sys_tools',
        'core.carving_engine',
        'core.format',
        'core.errors',
        'core.results',
        'core.preview',
        'core.ntfs',
        'core.i18n',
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
    # Trim dev/test-only stdlib modules from the bundle to reduce size.
    # (UPX compression is enabled below via upx=True.)
    excludes=[
        'tkinter.test',
        'unittest',
        'doctest',
        'pdb',
        'lib2to3',
        'test',
        'pydoc_data',
        'pytest',
        'ruff',
        'mypy',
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
