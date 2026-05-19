"""
USB Booteable section — Phase 5.

Three-step horizontal stepper:
    1. Selección       — pick USB drive + ISO file (with quick download links)
    2. Configuración   — partition style + filesystem + Win 11 bypass options
    3. Crear           — start writing + log + dock progress

The actual write worker is a port of the legacy `_start_usb_write` from
main.py, but progress is reported to the OperationManager so a long write
keeps progressing in the dock even if the user navigates to another section.
"""
from __future__ import annotations

import customtkinter as ctk
import threading
import subprocess
import os
import json
import time
import webbrowser
from tkinter import filedialog
from typing import Optional, Callable

import theme as T
from stepper import Stepper


SUBPROCESS_FLAGS = subprocess.CREATE_NO_WINDOW if hasattr(subprocess, 'CREATE_NO_WINDOW') else 0


def _fmt_size(n) -> str:
    try:
        n = int(n or 0)
    except (TypeError, ValueError):
        return '—'
    if n >= 1024 ** 3: return f'{n / 1024 ** 3:.2f} GB'
    if n >= 1024 ** 2: return f'{n / 1024 ** 2:.1f} MB'
    if n >= 1024:      return f'{n / 1024:.0f} KB'
    return f'{n} B'


# Curated list of ISO download targets (icon, name, url, color group)
ISO_LINKS = [
    ('Ubuntu',       'https://ubuntu.com/download/desktop'),
    ('Linux Mint',   'https://linuxmint.com/download.php'),
    ('Fedora',       'https://fedoraproject.org/workstation/download'),
    ('Debian',       'https://www.debian.org/distrib/'),
    ('Pop!_OS',      'https://pop.system76.com/'),
    ('Arch Linux',   'https://archlinux.org/download/'),
    ('Manjaro',      'https://manjaro.org/download/'),
    ('openSUSE',     'https://get.opensuse.org/'),
    ('Kali Linux',   'https://www.kali.org/get-kali/'),
    ('Zorin',        'https://zorin.com/os/download/'),
    ('Windows 11',   'https://www.microsoft.com/software-download/windows11'),
    ('Windows 10',   'https://www.microsoft.com/software-download/windows10'),
]


# =============================================================
#   Section state holder (shared between steps)
# =============================================================

class _UsbState:
    """Plain dataclass-like state passed between steps."""
    def __init__(self):
        self.usb_disks: list[dict] = []       # detected removable drives
        self.usb_index: Optional[int] = None  # selected disk index
        self.iso_path: Optional[str] = None   # selected ISO file path
        self.scheme: str = 'GPT'              # 'GPT' | 'MBR'
        self.fs: str = 'FAT32'                # 'FAT32' | 'NTFS'
        self.bypass_tpm = False
        self.bypass_secureboot = False
        self.bypass_ram = False
        self.bypass_storage = False
        self.bypass_msonline = False
        self.bypass_cpu = False


# =============================================================
#   Step 1 — Selection
# =============================================================

class _SelectStep(ctk.CTkFrame):
    def __init__(self, parent, state: _UsbState, ops):
        super().__init__(parent, fg_color=T.COLORS['surface'])
        self._state = state
        self._ops = ops
        self._build()
        self._refresh_usbs()

    def _build(self):
        scroll = ctk.CTkScrollableFrame(self, fg_color=T.COLORS['surface'],
                                          corner_radius=0)
        scroll.pack(fill='both', expand=True)

        # 1. USB picker card
        card = ctk.CTkFrame(scroll, fg_color=T.COLORS['surface_c_low'],
                              corner_radius=T.RADIUS['md'])
        card.pack(fill='x', pady=(0, 14))
        ctk.CTkLabel(card, text='💾  Dispositivo USB destino',
                     font=T.TYPE['title'],
                     text_color=T.COLORS['on_surface']).pack(anchor='w', padx=18, pady=(14, 4))
        ctk.CTkLabel(card,
                     text=('La operación BORRARÁ el USB completo. Se filtran '
                           'automáticamente los discos USB removibles.'),
                     font=T.TYPE['caption'],
                     text_color=T.COLORS['on_surface_var'],
                     wraplength=720, justify='left').pack(anchor='w', padx=18)

        row = ctk.CTkFrame(card, fg_color='transparent')
        row.pack(fill='x', padx=18, pady=12)
        self._usb_var = ctk.StringVar(value='Detectando…')
        self._usb_menu = ctk.CTkOptionMenu(row, values=['Detectando…'],
                                              variable=self._usb_var,
                                              width=440, height=34,
                                              font=T.TYPE['body'],
                                              dropdown_font=T.TYPE['body'],
                                              fg_color=T.COLORS['surface_c'],
                                              button_color=T.COLORS['secondary_container'],
                                              button_hover_color=T.COLORS['secondary'],
                                              text_color=T.COLORS['on_surface'],
                                              dropdown_fg_color=T.COLORS['surface_c_high'],
                                              command=self._on_usb_change)
        self._usb_menu.pack(side='left')
        ctk.CTkButton(row, text='↻', width=36, height=34,
                      fg_color=T.COLORS['surface_c'],
                      hover_color=T.COLORS['surface_c_high'],
                      text_color=T.COLORS['on_surface'],
                      command=self._refresh_usbs).pack(side='left', padx=(8, 0))

        # 2. ISO file
        iso_card = ctk.CTkFrame(scroll, fg_color=T.COLORS['surface_c_low'],
                                  corner_radius=T.RADIUS['md'])
        iso_card.pack(fill='x', pady=(0, 14))
        ctk.CTkLabel(iso_card, text='📀  Archivo ISO',
                     font=T.TYPE['title'],
                     text_color=T.COLORS['on_surface']).pack(anchor='w', padx=18, pady=(14, 4))

        iso_row = ctk.CTkFrame(iso_card, fg_color='transparent')
        iso_row.pack(fill='x', padx=18, pady=12)
        self._iso_var = ctk.StringVar(value='Ningún archivo seleccionado')
        ctk.CTkEntry(iso_row, textvariable=self._iso_var,
                       height=34, font=T.TYPE['body'],
                       fg_color=T.COLORS['surface_c'],
                       border_color=T.COLORS['outline_var'],
                       text_color=T.COLORS['on_surface'],
                       state='readonly').pack(side='left', fill='x', expand=True)
        ctk.CTkButton(iso_row, text='Examinar…',
                       width=120, height=34,
                       fg_color=T.COLORS['secondary_container'],
                       hover_color=T.COLORS['secondary'],
                       text_color=T.COLORS['on_secondary_container'],
                       command=self._browse_iso).pack(side='left', padx=(8, 0))

        self._iso_info = ctk.CTkLabel(iso_card, text='',
                                        font=T.TYPE['caption'],
                                        text_color=T.COLORS['on_surface_var'])
        self._iso_info.pack(anchor='w', padx=18, pady=(0, 14))

        # 3. Quick downloads
        dl_card = ctk.CTkFrame(scroll, fg_color=T.COLORS['surface_c_low'],
                                 corner_radius=T.RADIUS['md'])
        dl_card.pack(fill='x', pady=(0, 14))
        ctk.CTkLabel(dl_card, text='🔗  Descargar ISOs populares',
                     font=T.TYPE['title'],
                     text_color=T.COLORS['on_surface']).pack(anchor='w', padx=18, pady=(14, 4))
        ctk.CTkLabel(dl_card,
                     text='Abren la página oficial en tu navegador. Descarga la ISO y vuelve aquí para seleccionarla.',
                     font=T.TYPE['caption'],
                     text_color=T.COLORS['on_surface_var']).pack(anchor='w', padx=18)
        grid = ctk.CTkFrame(dl_card, fg_color='transparent')
        grid.pack(fill='x', padx=18, pady=12)
        # 4 columns
        for i in range(4):
            grid.grid_columnconfigure(i, weight=1, uniform='dl')
        for i, (name, url) in enumerate(ISO_LINKS):
            row, col = divmod(i, 4)
            ctk.CTkButton(grid, text=name, height=32,
                          fg_color=T.COLORS['secondary_container'],
                          hover_color=T.COLORS['secondary'],
                          text_color=T.COLORS['on_secondary_container'],
                          font=T.TYPE['body'],
                          command=lambda u=url: webbrowser.open(u)).grid(row=row, column=col,
                                                                            sticky='ew',
                                                                            padx=4, pady=4)

    # ---- handlers ----
    def _refresh_usbs(self):
        self._usb_menu.configure(values=['Detectando…'])
        self._usb_var.set('Detectando…')
        def _w():
            disks = self._detect_usbs()
            self.after(0, lambda: self._populate_usbs(disks))
        threading.Thread(target=_w, daemon=True).start()

    def _detect_usbs(self) -> list[dict]:
        """Use PowerShell to enumerate USB disks."""
        try:
            cmd = ('Get-Disk | Where-Object {$_.BusType -eq \'USB\'} | '
                   'Select-Object Number, FriendlyName, Size | ConvertTo-Json')
            r = subprocess.run(['powershell', '-NoProfile', '-Command', cmd],
                                  capture_output=True, text=True, timeout=20,
                                  creationflags=SUBPROCESS_FLAGS)
            if r.returncode != 0 or not r.stdout.strip():
                return []
            data = json.loads(r.stdout)
            if isinstance(data, dict):
                data = [data]
            return [{'index': int(d['Number']),
                       'model': d.get('FriendlyName') or 'USB',
                       'size': int(d.get('Size') or 0)}
                      for d in data]
        except Exception:
            return []

    def _populate_usbs(self, disks: list[dict]):
        self._state.usb_disks = disks
        if not disks:
            self._usb_menu.configure(values=['(sin USBs detectados)'])
            self._usb_var.set('(sin USBs detectados)')
            self._state.usb_index = None
            return
        labels = [self._label_for(d) for d in disks]
        self._usb_menu.configure(values=labels)
        self._usb_var.set(labels[0])
        self._state.usb_index = disks[0]['index']

    def _label_for(self, d):
        return f'Disco {d["index"]}  ·  {d["model"][:40]}  ·  {_fmt_size(d["size"])}'

    def _on_usb_change(self, label):
        for d in self._state.usb_disks:
            if self._label_for(d) == label:
                self._state.usb_index = d['index']
                return

    def _browse_iso(self):
        path = filedialog.askopenfilename(title='Seleccionar ISO',
                                            filetypes=[('Archivos ISO', '*.iso'),
                                                        ('Todos', '*.*')])
        if not path:
            return
        self._state.iso_path = path
        self._iso_var.set(path)
        size = os.path.getsize(path)
        self._iso_info.configure(text=f'{os.path.basename(path)}  ·  {_fmt_size(size)}')
        # Auto-select NTFS if > 4 GB
        if size > 4 * 1024 ** 3:
            self._state.fs = 'NTFS'

    # ---- stepper hooks ----
    def validate(self) -> bool:
        if self._state.usb_index is None:
            self._ops.toast('Selecciona un USB destino.', kind='info')
            return False
        if not self._state.iso_path or not os.path.exists(self._state.iso_path):
            self._ops.toast('Selecciona un archivo ISO existente.', kind='info')
            return False
        if self._state.usb_index == 0:
            self._ops.toast('No se permite escribir al Disco 0 (sistema).',
                              kind='info')
            return False
        return True


# =============================================================
#   Step 2 — Configuration
# =============================================================

class _ConfigStep(ctk.CTkFrame):
    def __init__(self, parent, state: _UsbState, ops):
        super().__init__(parent, fg_color=T.COLORS['surface'])
        self._state = state
        self._ops = ops
        self._build()

    def _build(self):
        scroll = ctk.CTkScrollableFrame(self, fg_color=T.COLORS['surface'],
                                          corner_radius=0)
        scroll.pack(fill='both', expand=True)

        # Scheme card
        s_card = ctk.CTkFrame(scroll, fg_color=T.COLORS['surface_c_low'],
                                corner_radius=T.RADIUS['md'])
        s_card.pack(fill='x', pady=(0, 14))
        ctk.CTkLabel(s_card, text='📐  Esquema de partición',
                     font=T.TYPE['title'],
                     text_color=T.COLORS['on_surface']).pack(anchor='w', padx=18, pady=(14, 4))
        ctk.CTkLabel(s_card,
                     text=('GPT para sistemas UEFI modernos (recomendado). '
                           'MBR sólo si necesitas arrancar en BIOS legacy.'),
                     font=T.TYPE['caption'],
                     text_color=T.COLORS['on_surface_var']).pack(anchor='w', padx=18)
        srow = ctk.CTkFrame(s_card, fg_color='transparent')
        srow.pack(fill='x', padx=18, pady=12)
        self._scheme_var = ctk.StringVar(value=self._state.scheme)
        for label, val in [('GPT (UEFI moderno)', 'GPT'),
                            ('MBR (BIOS legacy)', 'MBR')]:
            ctk.CTkRadioButton(srow, text=label, variable=self._scheme_var, value=val,
                               font=T.TYPE['body'],
                               text_color=T.COLORS['on_surface'],
                               radiobutton_width=16, radiobutton_height=16,
                               command=self._sync).pack(side='left', padx=12)

        # Filesystem card
        fs_card = ctk.CTkFrame(scroll, fg_color=T.COLORS['surface_c_low'],
                                 corner_radius=T.RADIUS['md'])
        fs_card.pack(fill='x', pady=(0, 14))
        ctk.CTkLabel(fs_card, text='💽  Sistema de archivos',
                     font=T.TYPE['title'],
                     text_color=T.COLORS['on_surface']).pack(anchor='w', padx=18, pady=(14, 4))
        ctk.CTkLabel(fs_card,
                     text=('FAT32 funciona en cualquier firmware pero no acepta '
                           'archivos > 4 GB. Usa NTFS para ISOs grandes.'),
                     font=T.TYPE['caption'],
                     text_color=T.COLORS['on_surface_var']).pack(anchor='w', padx=18)
        frow = ctk.CTkFrame(fs_card, fg_color='transparent')
        frow.pack(fill='x', padx=18, pady=12)
        self._fs_var = ctk.StringVar(value=self._state.fs)
        for label, val in [('FAT32 (recomendado)', 'FAT32'),
                            ('NTFS (ISOs > 4GB)', 'NTFS')]:
            ctk.CTkRadioButton(frow, text=label, variable=self._fs_var, value=val,
                               font=T.TYPE['body'],
                               text_color=T.COLORS['on_surface'],
                               radiobutton_width=16, radiobutton_height=16,
                               command=self._sync).pack(side='left', padx=12)

        # Bypass card (Windows 11)
        bp_card = ctk.CTkFrame(scroll, fg_color=T.COLORS['surface_c_low'],
                                 corner_radius=T.RADIUS['md'])
        bp_card.pack(fill='x')
        ctk.CTkLabel(bp_card, text='🛡  Bypass requisitos Windows 11',
                     font=T.TYPE['title'],
                     text_color=T.COLORS['on_surface']).pack(anchor='w', padx=18, pady=(14, 4))
        ctk.CTkLabel(bp_card,
                     text=('Inyecta autounattend.xml + entradas LabConfig en el '
                           'USB para saltar requisitos en hardware no soportado. '
                           'Estas opciones se aplican solo si la ISO es de Windows 11.'),
                     font=T.TYPE['caption'],
                     text_color=T.COLORS['on_surface_var'],
                     wraplength=720, justify='left').pack(anchor='w', padx=18)

        self._b_tpm = ctk.BooleanVar(value=self._state.bypass_tpm)
        self._b_sb = ctk.BooleanVar(value=self._state.bypass_secureboot)
        self._b_ram = ctk.BooleanVar(value=self._state.bypass_ram)
        self._b_st = ctk.BooleanVar(value=self._state.bypass_storage)
        self._b_ms = ctk.BooleanVar(value=self._state.bypass_msonline)
        self._b_cpu = ctk.BooleanVar(value=self._state.bypass_cpu)

        opts = [
            (self._b_tpm, 'Sin TPM 2.0'),
            (self._b_sb, 'Sin Secure Boot'),
            (self._b_ram, 'Sin RAM mínima'),
            (self._b_st, 'Sin almacenamiento mínimo'),
            (self._b_cpu, 'Sin CPU soportada'),
            (self._b_ms, 'Permitir cuenta local (sin Microsoft)'),
        ]
        grid = ctk.CTkFrame(bp_card, fg_color='transparent')
        grid.pack(fill='x', padx=18, pady=8)
        for i in range(2):
            grid.grid_columnconfigure(i, weight=1, uniform='b')
        for i, (var, label) in enumerate(opts):
            row, col = divmod(i, 2)
            ctk.CTkCheckBox(grid, text=label, variable=var,
                            font=T.TYPE['body'],
                            text_color=T.COLORS['on_surface'],
                            checkbox_width=16, checkbox_height=16,
                            command=self._sync).grid(row=row, column=col,
                                                       sticky='w',
                                                       padx=12, pady=6)

        quick = ctk.CTkFrame(bp_card, fg_color='transparent')
        quick.pack(fill='x', padx=18, pady=(4, 14))
        ctk.CTkButton(quick, text='✓ Marcar todos', width=140, height=28,
                      fg_color=T.COLORS['secondary_container'],
                      hover_color=T.COLORS['secondary'],
                      text_color=T.COLORS['on_secondary_container'],
                      font=T.TYPE['caption'],
                      command=self._set_all).pack(side='left', padx=4)
        ctk.CTkButton(quick, text='✗ Desmarcar', width=120, height=28,
                      fg_color=T.COLORS['surface_c'],
                      hover_color=T.COLORS['surface_c_high'],
                      text_color=T.COLORS['on_surface'],
                      font=T.TYPE['caption'],
                      command=self._clear_all).pack(side='left', padx=4)
        ctk.CTkLabel(quick,
                     text='💡 Marca todo para máxima compatibilidad en hardware antiguo.',
                     font=T.TYPE['caption'],
                     text_color=T.COLORS['on_surface_var']).pack(side='left', padx=12)

    def _sync(self):
        self._state.scheme = self._scheme_var.get()
        self._state.fs = self._fs_var.get()
        self._state.bypass_tpm = self._b_tpm.get()
        self._state.bypass_secureboot = self._b_sb.get()
        self._state.bypass_ram = self._b_ram.get()
        self._state.bypass_storage = self._b_st.get()
        self._state.bypass_msonline = self._b_ms.get()
        self._state.bypass_cpu = self._b_cpu.get()

    def _set_all(self):
        for v in (self._b_tpm, self._b_sb, self._b_ram, self._b_st,
                  self._b_ms, self._b_cpu):
            v.set(True)
        self._sync()

    def _clear_all(self):
        for v in (self._b_tpm, self._b_sb, self._b_ram, self._b_st,
                  self._b_ms, self._b_cpu):
            v.set(False)
        self._sync()

    def validate(self):
        self._sync()
        return True


# =============================================================
#   Step 3 — Create
# =============================================================

class _CreateStep(ctk.CTkFrame):
    def __init__(self, parent, state: _UsbState, ops):
        super().__init__(parent, fg_color=T.COLORS['surface'])
        self._state = state
        self._ops = ops
        self._running = False
        self._build()

    def _build(self):
        scroll = ctk.CTkScrollableFrame(self, fg_color=T.COLORS['surface'],
                                          corner_radius=0)
        scroll.pack(fill='both', expand=True)

        # Summary card (auto-populated on enter)
        self._summary_card = ctk.CTkFrame(scroll, fg_color=T.COLORS['surface_c_low'],
                                              corner_radius=T.RADIUS['md'])
        self._summary_card.pack(fill='x', pady=(0, 14))
        ctk.CTkLabel(self._summary_card, text='📋  Resumen',
                     font=T.TYPE['title'],
                     text_color=T.COLORS['on_surface']).pack(anchor='w', padx=18, pady=(14, 4))
        self._summary_lbl = ctk.CTkLabel(self._summary_card, text='',
                                            font=T.TYPE['mono_sm'],
                                            text_color=T.COLORS['on_surface_var'],
                                            justify='left', anchor='w',
                                            wraplength=820)
        self._summary_lbl.pack(anchor='w', padx=18, pady=(0, 14))

        # Action card
        act_card = ctk.CTkFrame(scroll, fg_color=T.COLORS['surface_c_low'],
                                 corner_radius=T.RADIUS['md'])
        act_card.pack(fill='x', pady=(0, 14))
        warn = ctk.CTkFrame(act_card, fg_color=T.COLORS['error_container'],
                              corner_radius=T.RADIUS['sm'])
        warn.pack(fill='x', padx=18, pady=14)
        ctk.CTkLabel(warn, text='⚠  Esto BORRARÁ todo el USB.',
                     font=T.TYPE['body_bold'],
                     text_color=T.COLORS['on_error_container']).pack(anchor='w',
                                                                        padx=12, pady=8)

        self._start_btn = ctk.CTkButton(act_card,
                                           text='🔥  Iniciar grabación del USB',
                                           height=44, font=T.TYPE['body_bold'],
                                           fg_color=T.COLORS['primary_container'],
                                           hover_color=T.COLORS['primary'],
                                           text_color=T.COLORS['on_primary_container'],
                                           command=self._confirm_start)
        self._start_btn.pack(fill='x', padx=18, pady=(0, 14))

        # Progress card
        self._prog_card = ctk.CTkFrame(scroll, fg_color=T.COLORS['surface_c_low'],
                                            corner_radius=T.RADIUS['md'])
        self._prog_card.pack(fill='x', pady=(0, 14))
        ctk.CTkLabel(self._prog_card, text='⚡  Progreso',
                     font=T.TYPE['title'],
                     text_color=T.COLORS['on_surface']).pack(anchor='w', padx=18, pady=(14, 4))
        self._prog_bar = ctk.CTkProgressBar(self._prog_card, height=10,
                                                progress_color=T.COLORS['primary'],
                                                fg_color=T.COLORS['surface_c_high'])
        self._prog_bar.pack(fill='x', padx=18, pady=(8, 4))
        self._prog_bar.set(0)
        self._prog_lbl = ctk.CTkLabel(self._prog_card, text='Listo',
                                          font=T.TYPE['mono'],
                                          text_color=T.COLORS['on_surface_var'])
        self._prog_lbl.pack(anchor='w', padx=18, pady=(0, 14))

        # Log
        self._log_card = ctk.CTkFrame(scroll, fg_color=T.COLORS['surface_c_low'],
                                          corner_radius=T.RADIUS['md'])
        self._log_card.pack(fill='x', expand=True)
        ctk.CTkLabel(self._log_card, text='📝  Registro',
                     font=T.TYPE['title'],
                     text_color=T.COLORS['on_surface']).pack(anchor='w', padx=18, pady=(14, 4))
        self._log = ctk.CTkTextbox(self._log_card, height=180,
                                       font=T.TYPE['mono'],
                                       fg_color=T.COLORS['surface_c_lowest'],
                                       text_color=T.COLORS['on_surface'])
        self._log.pack(fill='x', padx=18, pady=(0, 14))

    def on_enter(self):
        self._update_summary()

    def _update_summary(self):
        s = self._state
        usb_label = 'Sin selección'
        for d in s.usb_disks:
            if d['index'] == s.usb_index:
                usb_label = f'Disco {d["index"]} · {d["model"]} · {_fmt_size(d["size"])}'
                break
        iso = (os.path.basename(s.iso_path) +
                f'  ({_fmt_size(os.path.getsize(s.iso_path))})') if s.iso_path else 'Sin selección'
        bp = []
        if s.bypass_tpm: bp.append('TPM')
        if s.bypass_secureboot: bp.append('SecureBoot')
        if s.bypass_ram: bp.append('RAM')
        if s.bypass_storage: bp.append('Storage')
        if s.bypass_cpu: bp.append('CPU')
        if s.bypass_msonline: bp.append('CuentaLocal')
        bp_str = ', '.join(bp) if bp else 'ninguno'
        self._summary_lbl.configure(
            text=(f'USB destino: {usb_label}\n'
                  f'ISO: {iso}\n'
                  f'Esquema: {s.scheme}  ·  Sistema de archivos: {s.fs}\n'
                  f'Bypass Win11: {bp_str}'))

    def validate(self):
        return True  # creating happens via the start button on this step

    # ---- write worker ----
    def _confirm_start(self):
        if self._running:
            self._ops.toast('Ya hay una grabación en curso.', kind='info')
            return
        # In-place ConfirmInline: import lazily to avoid cycles
        from disks_view import ConfirmInline
        ConfirmInline(self,
                       icon='🔥',
                       title='Confirmar grabación',
                       message=(f'Se BORRARÁ todo el contenido del USB seleccionado y se '
                                f'sobrescribirá con la ISO. Esta operación es irreversible.'),
                       confirm_label='Iniciar',
                       confirm_color=T.COLORS['error'],
                       typed_phrase=f'GRABAR-{self._state.usb_index}',
                       on_confirm=self._start_write)

    def _log_line(self, text: str):
        try:
            self._log.configure(state='normal')
            self._log.insert('end', text + '\n')
            self._log.see('end')
            self._log.configure(state='disabled')
        except Exception:
            pass

    def _start_write(self):
        s = self._state
        self._running = True
        self._start_btn.configure(state='disabled', text='Grabando…')
        self._prog_bar.set(0)
        self._log.configure(state='normal')
        self._log.delete('1.0', 'end')
        self._log.configure(state='disabled')

        op_id = self._ops.start(f'USB Booteable · Disco {s.usb_index}',
                                  kind='task')

        def _ui_progress(pct, message):
            self._prog_bar.set(pct)
            self._prog_lbl.configure(text=f'{pct*100:.0f}%  ·  {message}')

        def _ui_log(msg):
            self._log_line(msg)

        def _w():
            try:
                disk_num = s.usb_index
                scheme = s.scheme
                fs = s.fs
                iso_path = s.iso_path

                # --- Step 1: clean + create partition ---
                self.after(0, lambda: _ui_progress(0.05, 'Limpiando disco…'))
                self.after(0, lambda: _ui_log(f'[1/4] Limpiando Disco {disk_num} y creando partición {scheme} {fs}'))
                self._ops.update(op_id, progress=0.05,
                                  message='Limpiando disco')

                script = (f'select disk {disk_num}\n'
                          f'clean\n'
                          f'convert {scheme.lower()}\n'
                          f'create partition primary\n'
                          f'format fs={fs.lower()} quick\n'
                          f'assign\n'
                          f'exit\n')
                tmp = os.path.join(os.environ.get('TEMP', '.'), 'grk_usb_diskpart.txt')
                with open(tmp, 'w') as f:
                    f.write(script)
                r = subprocess.run(['diskpart', '/s', tmp],
                                     capture_output=True, text=True, timeout=180,
                                     creationflags=SUBPROCESS_FLAGS)
                if r.returncode != 0:
                    raise RuntimeError(f'diskpart: {(r.stderr or r.stdout)[-200:]}')

                # --- Step 2: get drive letter assigned ---
                time.sleep(2)
                cmd = (f'Get-Partition -DiskNumber {disk_num} | '
                       'Where-Object {{$_.DriveLetter}} | '
                       'Select-Object -ExpandProperty DriveLetter')
                lr = subprocess.run(['powershell', '-NoProfile', '-Command', cmd],
                                       capture_output=True, text=True,
                                       creationflags=SUBPROCESS_FLAGS)
                usb_letter = lr.stdout.strip()
                if not usb_letter:
                    raise RuntimeError('No se pudo obtener la letra del USB tras formatear.')
                self.after(0, lambda l=usb_letter: _ui_log(f'    Letra asignada: {l}:'))
                self.after(0, lambda: _ui_progress(0.20, 'Montando ISO…'))
                self._ops.update(op_id, progress=0.20, message='Montando ISO')

                # --- Step 3: mount ISO and copy files ---
                self.after(0, lambda: _ui_log('[2/4] Montando imagen ISO'))
                mount_cmd = (f'Mount-DiskImage -ImagePath \'{iso_path}\' -PassThru | '
                             'Get-Volume | Select-Object -ExpandProperty DriveLetter')
                mr = subprocess.run(['powershell', '-NoProfile', '-Command', mount_cmd],
                                       capture_output=True, text=True,
                                       creationflags=SUBPROCESS_FLAGS)
                iso_letter = mr.stdout.strip()
                if not iso_letter:
                    raise RuntimeError('No se pudo montar la ISO.')
                self.after(0, lambda l=iso_letter: _ui_log(f'    ISO montada en {l}:'))

                self.after(0, lambda: _ui_progress(0.30, 'Copiando archivos…'))
                self.after(0, lambda: _ui_log('[3/4] Copiando archivos con robocopy'))
                self._ops.update(op_id, progress=0.30, message='Copiando archivos')
                copy_cmd = f'robocopy {iso_letter}:\\ {usb_letter}:\\ /E /NFL /NDL /NJH /NJS /nc /ns /np'
                subprocess.run(copy_cmd, shell=True, capture_output=True,
                                  creationflags=SUBPROCESS_FLAGS)
                self.after(0, lambda: _ui_progress(0.75, 'Aplicando configuración…'))
                self._ops.update(op_id, progress=0.75, message='Configurando bypass')

                # --- Step 4: bypass options ---
                any_bypass = (s.bypass_tpm or s.bypass_secureboot or s.bypass_ram or
                               s.bypass_storage or s.bypass_msonline or s.bypass_cpu)
                if any_bypass:
                    self.after(0, lambda: _ui_log('[4/4] Inyectando bypass de Win11'))
                    self._inject_bypass(usb_letter)
                else:
                    self.after(0, lambda: _ui_log('[4/4] Sin bypass solicitado'))

                # --- Unmount ISO ---
                subprocess.run(['powershell', '-NoProfile', '-Command',
                                  f'Dismount-DiskImage -ImagePath \'{iso_path}\''],
                                 capture_output=True, creationflags=SUBPROCESS_FLAGS)

                self.after(0, lambda: _ui_progress(1.0, '✅  USB booteable creado'))
                self.after(0, lambda l=usb_letter: _ui_log(f'\n✅  USB listo en {l}:'))
                self._ops.finish(op_id, status='done',
                                  message=f'USB booteable creado en {usb_letter}:')
            except subprocess.TimeoutExpired:
                self.after(0, lambda: _ui_progress(0, '❌ Timeout'))
                self.after(0, lambda: _ui_log('❌  Timeout en diskpart'))
                self._ops.finish(op_id, status='error',
                                  message='Timeout en diskpart.')
            except Exception as e:
                err = str(e)[:160]
                self.after(0, lambda m=err: _ui_progress(0, f'❌ {m[:40]}'))
                self.after(0, lambda m=err: _ui_log(f'❌  {m}'))
                self._ops.finish(op_id, status='error', message=err)
            finally:
                self._running = False
                self.after(0, lambda: self._start_btn.configure(
                    state='normal', text='🔥  Iniciar grabación del USB'))

        threading.Thread(target=_w, daemon=True).start()

    def _inject_bypass(self, usb_letter: str):
        s = self._state
        # bypass.reg under /sources/$OEM$/$$/Panther
        bypass_dir = os.path.join(f'{usb_letter}:', 'sources', '$OEM$', '$$', 'Panther')
        os.makedirs(bypass_dir, exist_ok=True)
        reg = ['Windows Registry Editor Version 5.00', '',
                r'[HKEY_LOCAL_MACHINE\SYSTEM\Setup\LabConfig]']
        if s.bypass_tpm:        reg.append('"BypassTPMCheck"=dword:00000001')
        if s.bypass_secureboot: reg.append('"BypassSecureBootCheck"=dword:00000001')
        if s.bypass_ram:        reg.append('"BypassRAMCheck"=dword:00000001')
        if s.bypass_storage:    reg.append('"BypassStorageCheck"=dword:00000001')
        if s.bypass_cpu:        reg.append('"BypassCPUCheck"=dword:00000001')
        with open(os.path.join(bypass_dir, 'bypass.reg'), 'w', encoding='utf-8') as f:
            f.write('\n'.join(reg))

        # autounattend.xml at USB root
        autounattend = ['<?xml version="1.0" encoding="utf-8"?>',
                         '<unattend xmlns="urn:schemas-microsoft-com:unattend">',
                         '  <settings pass="windowsPE">',
                         '    <component name="Microsoft-Windows-Setup" '
                         'processorArchitecture="amd64" '
                         'publicKeyToken="31bf3856ad364e35" '
                         'language="neutral" versionScope="nonSxS">',
                         '      <RunSynchronous>']
        order = 1
        for var, key in [(s.bypass_tpm, 'BypassTPMCheck'),
                          (s.bypass_secureboot, 'BypassSecureBootCheck'),
                          (s.bypass_ram, 'BypassRAMCheck'),
                          (s.bypass_storage, 'BypassStorageCheck'),
                          (s.bypass_cpu, 'BypassCPUCheck')]:
            if var:
                autounattend.append('        <RunSynchronousCommand wcm:action="add">')
                autounattend.append(f'          <Order>{order}</Order>')
                autounattend.append(f'          <Path>reg add HKLM\\SYSTEM\\Setup\\LabConfig /v {key} /t REG_DWORD /d 1 /f</Path>')
                autounattend.append('        </RunSynchronousCommand>')
                order += 1
        autounattend += ['      </RunSynchronous>',
                          '    </component>',
                          '  </settings>']
        if s.bypass_msonline:
            autounattend += [
                '  <settings pass="oobeSystem">',
                '    <component name="Microsoft-Windows-Shell-Setup" '
                'processorArchitecture="amd64" '
                'publicKeyToken="31bf3856ad364e35" '
                'language="neutral" versionScope="nonSxS">',
                '      <OOBE>',
                '        <HideOnlineAccountScreens>true</HideOnlineAccountScreens>',
                '      </OOBE>',
                '    </component>',
                '  </settings>',
            ]
        autounattend.append('</unattend>')
        with open(os.path.join(f'{usb_letter}:', 'autounattend.xml'), 'w',
                    encoding='utf-8') as f:
            f.write('\n'.join(autounattend))


# =============================================================
#   Section view
# =============================================================

class UsbSectionView(ctk.CTkFrame):
    def __init__(self, parent, ops, settings):
        super().__init__(parent, fg_color=T.COLORS['surface'], corner_radius=0)
        self._ops = ops
        self._settings = settings
        self._state = _UsbState()
        self._build()

    def _build(self):
        steps = [
            ('select',  'Selección',     lambda p: _SelectStep(p, self._state, self._ops)),
            ('config',  'Configuración', lambda p: _ConfigStep(p, self._state, self._ops)),
            ('create',  'Crear',         lambda p: _CreateStep(p, self._state, self._ops)),
        ]
        Stepper(self, steps, finish_label='Cerrar wizard',
                  on_finish=lambda: self._ops.toast('Wizard finalizado.', kind='info')
                  ).pack(fill='both', expand=True)
