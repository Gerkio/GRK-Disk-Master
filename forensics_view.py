"""
Forensics suite — Phase 3.

Single section with 4 tabs that together cover everything that used to live
across half a dozen Toplevels:
    1. Recuperar archivos — file carving with the parallel engine
    2. Inspector Hex      — sector-level hex dump + structure decoder
    3. Imágenes de disco  — library of saved .img/.dd files + create / restore
    4. Historial          — persistent log of forensic operations

The carving engine itself lives in forensic_engine.py (which wraps the
existing implementation in main.py). This module is purely the new UI.
"""
from __future__ import annotations

import customtkinter as ctk
import tkinter as tk
from tkinter import ttk, filedialog
import threading
import time
import json
import os
import io
import hashlib
from typing import Optional, Callable

import theme as T
import forensic_engine as FE


# =============================================================
#   Helpers
# =============================================================

def _fmt_size(n) -> str:
    try:
        n = int(n or 0)
    except (TypeError, ValueError):
        return '—'
    if n >= 1024 ** 4: return f'{n / 1024 ** 4:.2f} TB'
    if n >= 1024 ** 3: return f'{n / 1024 ** 3:.2f} GB'
    if n >= 1024 ** 2: return f'{n / 1024 ** 2:.1f} MB'
    if n >= 1024:      return f'{n / 1024:.0f} KB'
    return f'{n} B'


def _fmt_duration(s: float) -> str:
    if s <= 0: return '—'
    if s < 60:    return f'{int(s)}s'
    if s < 3600:  return f'{int(s // 60)}m {int(s % 60)}s'
    return f'{int(s // 3600)}h {int((s % 3600) // 60)}m'


def _appdata_dir() -> str:
    base = os.environ.get('APPDATA') or os.path.expanduser('~')
    d = os.path.join(base, 'GRKDataRecovery')
    os.makedirs(d, exist_ok=True)
    return d


# =============================================================
#   Forensic history (JSON-backed log)
# =============================================================

HISTORY_PATH = os.path.join(_appdata_dir(), 'forensic_history.json')


class ForensicHistory:
    """Append-only JSON log of forensic operations.
    Records: timestamp, kind, disk, status, duration_s, summary, output_path.
    """

    def __init__(self):
        self._entries: list[dict] = []
        self.load()

    def load(self):
        try:
            with open(HISTORY_PATH, 'r', encoding='utf-8') as f:
                d = json.load(f)
                if isinstance(d, list):
                    self._entries = d
        except (OSError, json.JSONDecodeError):
            self._entries = []

    def save(self):
        try:
            with open(HISTORY_PATH, 'w', encoding='utf-8') as f:
                json.dump(self._entries[-500:], f, indent=2, ensure_ascii=False)
        except OSError:
            pass

    def append(self, kind: str, disk_index, status: str,
               duration_s: float = 0, summary: str = '', output_path: str = ''):
        self._entries.append({
            'ts': time.time(),
            'kind': kind,
            'disk': disk_index,
            'status': status,
            'duration_s': float(duration_s),
            'summary': summary,
            'output_path': output_path,
        })
        self.save()

    def list(self) -> list[dict]:
        return list(self._entries[::-1])  # newest first

    def clear(self):
        self._entries.clear()
        self.save()


# =============================================================
#   Disk picker — small dropdown reused across tabs
# =============================================================

class DiskPicker(ctk.CTkFrame):
    """Compact disk selector that lazily loads the disk list. on_select(disk_dict)."""

    def __init__(self, parent, on_select: Callable[[dict], None],
                 require_admin_text: bool = True):
        super().__init__(parent, fg_color='transparent')
        self._on_select = on_select
        self._disks: list[dict] = []
        self._lock = threading.Lock()
        self._build()
        threading.Thread(target=self._load, daemon=True).start()

    def _build(self):
        ctk.CTkLabel(self, text='Disco objetivo:',
                     font=T.TYPE['body_bold'],
                     text_color=T.COLORS['on_surface']).pack(side='left', padx=(0, 8))
        self._var = ctk.StringVar(value='Cargando…')
        self._menu = ctk.CTkOptionMenu(self,
                                         values=['Cargando…'],
                                         variable=self._var,
                                         width=380, height=32,
                                         font=T.TYPE['body'],
                                         dropdown_font=T.TYPE['body'],
                                         fg_color=T.COLORS['surface_c'],
                                         button_color=T.COLORS['secondary_container'],
                                         button_hover_color=T.COLORS['secondary'],
                                         text_color=T.COLORS['on_surface'],
                                         dropdown_fg_color=T.COLORS['surface_c_high'],
                                         command=self._on_change)
        self._menu.pack(side='left')

        ctk.CTkButton(self, text='↻', width=32, height=32,
                      fg_color=T.COLORS['surface_c'],
                      hover_color=T.COLORS['surface_c_high'],
                      text_color=T.COLORS['on_surface'],
                      font=T.TYPE['body'],
                      command=lambda: threading.Thread(target=self._load,
                                                         daemon=True).start()).pack(side='left', padx=(6, 0))

    def _load(self):
        try:
            from core.sys_tools import DiskSystem
            disks = DiskSystem().get_physical_disks() or []
        except Exception:
            disks = []
        with self._lock:
            self._disks = disks
        self.after(0, self._populate)

    def _populate(self):
        if not self._disks:
            self._menu.configure(values=['(sin discos)'])
            self._var.set('(sin discos)')
            return
        labels = [self._label_for(d) for d in self._disks]
        self._menu.configure(values=labels)
        # Default selection: first disk
        if self._var.get() in ('Cargando…', '(sin discos)') or self._var.get() not in labels:
            self._var.set(labels[0])
            self._on_change(labels[0])

    def _label_for(self, d: dict) -> str:
        idx = d.get('index', '?')
        model = (d.get('model') or 'Desconocido')[:32]
        size = _fmt_size(d.get('size'))
        return f'Disco {idx}  ·  {model}  ·  {size}'

    def _on_change(self, label: str):
        for d in self._disks:
            if self._label_for(d) == label:
                self._on_select(d)
                return

    def get_selected(self) -> Optional[dict]:
        label = self._var.get()
        for d in self._disks:
            if self._label_for(d) == label:
                return d
        return None


# =============================================================
#   Tab 1 — Recovery / file carving
# =============================================================

class RecoveryView(ctk.CTkFrame):
    """File carving with the parallel engine, now with disk-selectable target,
    image preview thumbnails (Pillow), JSON+CSV export, and dock progress."""

    def __init__(self, parent, ops, settings, history: ForensicHistory):
        super().__init__(parent, fg_color=T.COLORS['surface'])
        self._ops = ops
        self._settings = settings
        self._history = history

        # State
        self._disk: Optional[dict] = None
        self._found: list[dict] = []
        self._cancel = threading.Event()
        self._pause = threading.Event()
        self._paused = False
        self._running = False
        self._result_queue: "queue.Queue[dict]" = None  # imported lazily
        self._progress = {'bytes': 0, 'files': 0, 'total': 1, 'started': 0.0,
                            'start_byte': 0}
        self._sort_col: Optional[str] = None
        self._sort_reverse = False
        self._format_vars: dict[str, ctk.BooleanVar] = {}
        self._preview_cache: dict[str, ctk.CTkImage] = {}  # md5 -> CTkImage
        self._refresh_handle = None
        self._op_id: Optional[str] = None
        # Phase 7
        self._scan_mode_var: Optional[ctk.StringVar] = None
        self._resume_path: Optional[str] = None  # selected checkpoint for resume
        self._scan_started_ts: float = 0.0
        self._auto_save_handle = None

        self._build()

    # ---------- layout ----------
    def _build(self):
        scroll_outer = ctk.CTkScrollableFrame(self, fg_color=T.COLORS['surface'],
                                                corner_radius=0)
        scroll_outer.pack(fill='both', expand=True, padx=20, pady=12)

        # 1) Disk picker
        ctx = ctk.CTkFrame(scroll_outer, fg_color=T.COLORS['surface_c_low'],
                            corner_radius=T.RADIUS['md'])
        ctx.pack(fill='x', pady=(0, 12))
        DiskPicker(ctx, on_select=self._on_disk_change).pack(fill='x', padx=14, pady=12)

        # 2) Config (collapsible)
        self._cfg_card = ctk.CTkFrame(scroll_outer, fg_color=T.COLORS['surface_c_low'],
                                        corner_radius=T.RADIUS['md'])
        self._cfg_card.pack(fill='x', pady=(0, 12))
        self._build_config(self._cfg_card)

        # 3) Progress
        prog = ctk.CTkFrame(scroll_outer, fg_color=T.COLORS['surface_c_low'],
                              corner_radius=T.RADIUS['md'])
        prog.pack(fill='x', pady=(0, 12))
        self._build_progress(prog)

        # 4) Filter
        flt = ctk.CTkFrame(scroll_outer, fg_color=T.COLORS['surface_c_low'],
                             corner_radius=T.RADIUS['md'])
        flt.pack(fill='x', pady=(0, 12))
        self._build_filter(flt)

        # 5) View toggle (Tabla / Galería)
        toggle = ctk.CTkFrame(scroll_outer, fg_color='transparent')
        toggle.pack(fill='x', pady=(0, 4))
        ctk.CTkLabel(toggle, text='Vista:',
                     font=T.TYPE['caption'],
                     text_color=T.COLORS['on_surface_var']).pack(side='left', padx=(2, 6))
        self._view_mode_var = ctk.StringVar(value='table')
        for label, val in [('Tabla', 'table'), ('Galería', 'gallery')]:
            ctk.CTkRadioButton(toggle, text=label, variable=self._view_mode_var,
                               value=val, font=T.TYPE['caption'],
                               text_color=T.COLORS['on_surface'],
                               radiobutton_width=14, radiobutton_height=14,
                               command=self._switch_view).pack(side='left', padx=4)
        ctk.CTkLabel(toggle,
                     text='💡 Galería sólo muestra previews para tipos de imagen.',
                     font=T.TYPE['caption'],
                     text_color=T.COLORS['outline']).pack(side='left', padx=14)

        # 6) Results: master frame holds either table+preview or gallery.
        self._results_outer = ctk.CTkFrame(scroll_outer, fg_color='transparent')
        self._results_outer.pack(fill='both', expand=True)

        master = ctk.CTkFrame(self._results_outer, fg_color='transparent')
        master.grid_columnconfigure(0, weight=3)
        master.grid_columnconfigure(1, weight=1)
        master.grid_rowconfigure(0, weight=1)
        self._table_master = master

        self._build_table(master)
        self._build_preview(master)

        # Gallery (built lazily)
        self._gallery: Optional[ctk.CTkScrollableFrame] = None
        self._switch_view()

        # 7) Action bar
        act = ctk.CTkFrame(scroll_outer, fg_color=T.COLORS['surface_c_low'],
                            corner_radius=T.RADIUS['md'])
        act.pack(fill='x', pady=(12, 0))
        self._build_actions(act)

    def _build_config(self, parent):
        # Section header (collapsible header)
        hdr = ctk.CTkFrame(parent, fg_color='transparent')
        hdr.pack(fill='x', padx=14, pady=(12, 0))
        ctk.CTkLabel(hdr, text='⚙  Configuración',
                     font=T.TYPE['title'],
                     text_color=T.COLORS['on_surface']).pack(side='left')
        try:
            from async_reader import is_async_available
            badge = '⚡ Async I/O' if is_async_available() else '○ Sync I/O'
            badge_color = T.COLORS['success'] if is_async_available() else T.COLORS['warning']
            ctk.CTkLabel(hdr, text=badge,
                         font=T.TYPE['caption'],
                         text_color=badge_color).pack(side='right', padx=12)
        except Exception:
            pass

        body = ctk.CTkFrame(parent, fg_color='transparent')
        body.pack(fill='x', padx=14, pady=(8, 12))

        # ── Mode selector ───────────────────────────────────────
        mode_row = ctk.CTkFrame(body, fg_color='transparent')
        mode_row.pack(fill='x', pady=(0, 8))
        ctk.CTkLabel(mode_row, text='Modo:', font=T.TYPE['body_bold'],
                     text_color=T.COLORS['on_surface_var']).pack(side='left', padx=(0, 6))
        self._scan_mode_var = ctk.StringVar(value='depth')
        for label, val in [('Profundidad', 'depth'),
                            ('Rango LBA', 'range'),
                            ('Reanudar checkpoint', 'resume')]:
            ctk.CTkRadioButton(mode_row, text=label,
                               variable=self._scan_mode_var, value=val,
                               font=T.TYPE['body'],
                               text_color=T.COLORS['on_surface'],
                               radiobutton_width=14, radiobutton_height=14,
                               command=self._on_mode_change).pack(side='left', padx=6)

        # ── Depth panel (mode='depth') ──────────────────────────
        self._depth_panel = ctk.CTkFrame(body, fg_color='transparent')
        self._depth_panel.pack(fill='x', pady=4)
        r1 = ctk.CTkFrame(self._depth_panel, fg_color='transparent')
        r1.pack(fill='x')

        ctk.CTkLabel(r1, text='Profundidad:', font=T.TYPE['body_bold'],
                     text_color=T.COLORS['on_surface_var']).pack(side='left', padx=(0, 6))
        self._depth_var = ctk.StringVar(value='normal')
        for label, val in [('Rápido (5GB)', 'quick'),
                            ('Normal (25GB)', 'normal'),
                            ('Profundo (100GB)', 'deep'),
                            ('Completo', 'full')]:
            ctk.CTkRadioButton(r1, text=label, variable=self._depth_var,
                               value=val, font=T.TYPE['body'],
                               radiobutton_width=14, radiobutton_height=14,
                               text_color=T.COLORS['on_surface']).pack(side='left', padx=4)

        # ── LBA range panel (mode='range') ──────────────────────
        self._range_panel = ctk.CTkFrame(body, fg_color='transparent')
        rr = ctk.CTkFrame(self._range_panel, fg_color='transparent')
        rr.pack(fill='x', pady=4)
        ctk.CTkLabel(rr, text='LBA inicio:', font=T.TYPE['body_bold'],
                     text_color=T.COLORS['on_surface_var'],
                     width=110, anchor='w').pack(side='left', padx=(0, 4))
        self._lba_start_var = ctk.StringVar(value='0')
        ctk.CTkEntry(rr, textvariable=self._lba_start_var,
                       width=140, height=28, font=T.TYPE['mono'],
                       fg_color=T.COLORS['surface_c'],
                       border_color=T.COLORS['outline_var'],
                       text_color=T.COLORS['on_surface'],
                       placeholder_text='0').pack(side='left', padx=2)
        ctk.CTkLabel(rr, text='LBA fin:', font=T.TYPE['body_bold'],
                     text_color=T.COLORS['on_surface_var']).pack(side='left', padx=(16, 4))
        self._lba_end_var = ctk.StringVar(value='')
        ctk.CTkEntry(rr, textvariable=self._lba_end_var,
                       width=140, height=28, font=T.TYPE['mono'],
                       fg_color=T.COLORS['surface_c'],
                       border_color=T.COLORS['outline_var'],
                       text_color=T.COLORS['on_surface'],
                       placeholder_text='hasta el final').pack(side='left', padx=2)
        self._lba_base_var = ctk.StringVar(value='dec')
        for label, val in [('dec', 'dec'), ('hex', 'hex')]:
            ctk.CTkRadioButton(rr, text=label,
                               variable=self._lba_base_var, value=val,
                               font=T.TYPE['caption'],
                               text_color=T.COLORS['on_surface'],
                               radiobutton_width=14, radiobutton_height=14
                               ).pack(side='left', padx=4)
        ctk.CTkLabel(self._range_panel,
                     text=('💡 1 sector LBA = 512 bytes. Para escanear bytes [a, b) '
                           'usa LBA = byte/512. Deja LBA fin vacío para ir hasta el '
                           'final del disco.'),
                     font=T.TYPE['caption'],
                     text_color=T.COLORS['outline'],
                     wraplength=820, justify='left').pack(anchor='w', pady=(4, 0))

        # ── Resume panel (mode='resume') ────────────────────────
        self._resume_panel = ctk.CTkFrame(body, fg_color='transparent')
        rsv = ctk.CTkFrame(self._resume_panel, fg_color='transparent')
        rsv.pack(fill='x', pady=4)
        ctk.CTkLabel(rsv, text='Checkpoint:', font=T.TYPE['body_bold'],
                     text_color=T.COLORS['on_surface_var'],
                     width=110, anchor='w').pack(side='left', padx=(0, 4))
        self._resume_var = ctk.StringVar(value='(ninguno)')
        self._resume_menu = ctk.CTkOptionMenu(rsv, values=['(ninguno)'],
                                                variable=self._resume_var,
                                                width=480, height=28,
                                                font=T.TYPE['body'],
                                                dropdown_font=T.TYPE['body'],
                                                command=self._on_checkpoint_pick)
        self._resume_menu.pack(side='left', padx=2)
        ctk.CTkButton(rsv, text='↻', width=32, height=28,
                       fg_color=T.COLORS['surface_c'],
                       hover_color=T.COLORS['surface_c_high'],
                       text_color=T.COLORS['on_surface'],
                       command=self._refresh_checkpoints).pack(side='left', padx=4)
        ctk.CTkButton(rsv, text='🗑', width=32, height=28,
                       fg_color=T.COLORS['surface_c'],
                       hover_color=T.COLORS['error_container'],
                       text_color=T.COLORS['on_surface'],
                       command=self._delete_checkpoint).pack(side='left', padx=2)

        self._on_mode_change()
        self._refresh_checkpoints()

        # ── Common row: workers + block (visible in all modes) ──
        r_common = ctk.CTkFrame(body, fg_color='transparent')
        r_common.pack(fill='x', pady=(8, 4))
        cpu = max(1, os.cpu_count() or 4)
        default_workers = min(4, cpu)
        ctk.CTkLabel(r_common, text=f'Workers ({cpu} CPUs):',
                     font=T.TYPE['body_bold'],
                     text_color=T.COLORS['on_surface_var']).pack(side='left', padx=(0, 4))
        self._workers_var = ctk.StringVar(value=str(default_workers))
        ctk.CTkOptionMenu(r_common, values=[str(i) for i in range(1, cpu + 1)],
                          variable=self._workers_var, width=60, height=28,
                          font=T.TYPE['body'],
                          dropdown_font=T.TYPE['body']).pack(side='left', padx=2)

        ctk.CTkLabel(r_common, text='   Bloque:', font=T.TYPE['body_bold'],
                     text_color=T.COLORS['on_surface_var']).pack(side='left', padx=(12, 4))
        self._block_var = ctk.StringVar(value='16')
        ctk.CTkOptionMenu(r_common, values=['4', '8', '16', '32', '64'],
                          variable=self._block_var, width=60, height=28,
                          font=T.TYPE['body'],
                          dropdown_font=T.TYPE['body']).pack(side='left', padx=2)
        ctk.CTkLabel(r_common, text='MB', font=T.TYPE['caption'],
                     text_color=T.COLORS['outline']).pack(side='left')
        ctk.CTkLabel(r_common,
                     text='   ⚡ async I/O mantiene varias lecturas en vuelo',
                     font=T.TYPE['caption'],
                     text_color=T.COLORS['outline']).pack(side='left', padx=12)

        # Row 2: format selection
        r2 = ctk.CTkFrame(body, fg_color='transparent')
        r2.pack(fill='x', pady=(10, 4))
        ctk.CTkLabel(r2, text='Formatos a buscar:',
                     font=T.TYPE['body_bold'],
                     text_color=T.COLORS['on_surface_var']).pack(anchor='w')

        # Group types by category
        types_by_cat = {'audio': [], 'image': [], 'video': [], 'doc': [], 'other': []}
        seen = set()
        for info in FE.FILE_SIGNATURES.values():
            t = info['type']
            if t in seen: continue
            seen.add(t)
            types_by_cat.setdefault(info.get('category', 'other'), []).append(t)
        for extra_t, cat in [('WAV', 'audio'), ('AVI', 'video'), ('WEBP', 'image'),
                              ('RMID', 'audio'), ('M4A', 'audio'), ('M4B', 'audio'),
                              ('M4P', 'audio'), ('MP4', 'video'), ('MOV', 'video'),
                              ('3GP', 'video')]:
            if extra_t not in seen:
                types_by_cat[cat].append(extra_t)
                seen.add(extra_t)
        for cat in types_by_cat:
            types_by_cat[cat].sort()

        # Presets
        presets = ctk.CTkFrame(body, fg_color='transparent')
        presets.pack(fill='x', pady=(4, 8))

        def _preset(only_cat=None):
            for t, v in self._format_vars.items():
                v.set(False)
            if only_cat is None:
                for t, v in self._format_vars.items():
                    v.set(True)
            else:
                for cat, types in types_by_cat.items():
                    if cat == only_cat:
                        for t in types:
                            if t in self._format_vars:
                                self._format_vars[t].set(True)

        for label, cat in [('Todo', None), ('Solo audio', 'audio'),
                            ('Solo imágenes', 'image'), ('Solo vídeo', 'video'),
                            ('Solo docs', 'doc'), ('Nada', '__none__')]:
            def _cb(c=cat):
                if c == '__none__':
                    for v in self._format_vars.values():
                        v.set(False)
                else:
                    _preset(c)

            ctk.CTkButton(presets, text=label, width=100, height=26,
                          fg_color=T.COLORS['surface_c'],
                          hover_color=T.COLORS['surface_c_high'],
                          text_color=T.COLORS['on_surface'],
                          font=T.TYPE['caption'],
                          command=_cb).pack(side='left', padx=2)

        # Per-format checkboxes
        grid = ctk.CTkFrame(body, fg_color=T.COLORS['surface_c_lowest'],
                              corner_radius=T.RADIUS['sm'])
        grid.pack(fill='x', pady=(0, 4))
        cat_meta = {'audio': ('🎵 Audio', T.COLORS['success']),
                     'image': ('🖼  Imágenes', T.COLORS['warning']),
                     'video': ('🎬 Vídeo', T.COLORS['error']),
                     'doc':   ('📄 Documentos', T.COLORS['info']),
                     'other': ('📦 Otros', T.COLORS['on_surface_var'])}
        for col_i, cat in enumerate(['audio', 'image', 'video', 'doc', 'other']):
            col = ctk.CTkFrame(grid, fg_color='transparent')
            col.grid(row=0, column=col_i, sticky='nw', padx=8, pady=8)
            label_text, color = cat_meta[cat]
            ctk.CTkLabel(col, text=label_text, font=T.TYPE['body_bold'],
                         text_color=color).pack(anchor='w')
            for t in types_by_cat.get(cat, []):
                v = ctk.BooleanVar(value=True)
                self._format_vars[t] = v
                ctk.CTkCheckBox(col, text=t, variable=v, font=T.TYPE['caption'],
                                checkbox_width=14, checkbox_height=14,
                                text_color=T.COLORS['on_surface']).pack(anchor='w', pady=1)

        # Output folder
        out_row = ctk.CTkFrame(body, fg_color='transparent')
        out_row.pack(fill='x', pady=(8, 0))
        ctk.CTkLabel(out_row, text='Carpeta de salida:',
                     font=T.TYPE['body_bold'],
                     text_color=T.COLORS['on_surface_var']).pack(side='left', padx=(0, 6))
        self._out_var = ctk.StringVar(value=self._settings.get('recover_output') or '')
        ent = ctk.CTkEntry(out_row, textvariable=self._out_var, height=28,
                            font=T.TYPE['body'],
                            fg_color=T.COLORS['surface_c'],
                            border_color=T.COLORS['outline_var'],
                            text_color=T.COLORS['on_surface'],
                            placeholder_text='se preguntará al recuperar si está vacío')
        ent.pack(side='left', fill='x', expand=True, padx=4)

        def _pick():
            d = filedialog.askdirectory(title='Carpeta de salida')
            if d:
                self._out_var.set(d)
                self._settings.set('recover_output', d)
        ctk.CTkButton(out_row, text='📁', width=32, height=28,
                      fg_color=T.COLORS['surface_c'],
                      hover_color=T.COLORS['surface_c_high'],
                      text_color=T.COLORS['on_surface'],
                      command=_pick).pack(side='left', padx=2)

    def _build_progress(self, parent):
        top = ctk.CTkFrame(parent, fg_color='transparent')
        top.pack(fill='x', padx=14, pady=12)

        self._scan_btn = ctk.CTkButton(top, text='▶  Iniciar escaneo',
                                         width=180, height=36,
                                         font=T.TYPE['body_bold'],
                                         fg_color=T.COLORS['primary_container'],
                                         hover_color=T.COLORS['primary'],
                                         text_color=T.COLORS['on_primary_container'],
                                         command=self._start_scan)
        self._scan_btn.pack(side='left', padx=(0, 6))

        self._pause_btn = ctk.CTkButton(top, text='⏸  Pausar',
                                          width=110, height=36,
                                          font=T.TYPE['body'],
                                          fg_color=T.COLORS['secondary_container'],
                                          hover_color=T.COLORS['secondary'],
                                          text_color=T.COLORS['on_secondary_container'],
                                          state='disabled',
                                          command=self._toggle_pause)
        self._pause_btn.pack(side='left', padx=2)

        self._cancel_btn = ctk.CTkButton(top, text='⏹  Cancelar',
                                           width=110, height=36,
                                           font=T.TYPE['body'],
                                           fg_color=T.COLORS['error_container'],
                                           hover_color=T.COLORS['error'],
                                           text_color=T.COLORS['on_error_container'],
                                           state='disabled',
                                           command=self._cancel_scan)
        self._cancel_btn.pack(side='left')

        self._prog_bar = ctk.CTkProgressBar(top, height=10,
                                              progress_color=T.COLORS['primary'],
                                              fg_color=T.COLORS['surface_c_high'])
        self._prog_bar.pack(side='left', padx=12, fill='x', expand=True)
        self._prog_bar.set(0)

        self._prog_lbl = ctk.CTkLabel(parent, text='Listo para escanear',
                                        font=T.TYPE['mono'],
                                        text_color=T.COLORS['on_surface_var'])
        self._prog_lbl.pack(anchor='w', padx=14, pady=(0, 12))

    def _build_filter(self, parent):
        row = ctk.CTkFrame(parent, fg_color='transparent')
        row.pack(fill='x', padx=14, pady=10)

        ctk.CTkLabel(row, text='🔍', font=(T.FONT_FAMILY, 14)).pack(side='left', padx=(0, 4))
        self._search_var = ctk.StringVar()
        ent = ctk.CTkEntry(row, textvariable=self._search_var, width=200, height=28,
                            font=T.TYPE['body'],
                            fg_color=T.COLORS['surface_c'],
                            border_color=T.COLORS['outline_var'],
                            text_color=T.COLORS['on_surface'],
                            placeholder_text='Tipo / hash / sector…')
        ent.pack(side='left', padx=2)

        ctk.CTkLabel(row, text='  Tipo:', font=T.TYPE['caption'],
                     text_color=T.COLORS['on_surface_var']).pack(side='left', padx=(8, 2))
        self._type_var = ctk.StringVar(value='(todos)')
        self._type_menu = ctk.CTkOptionMenu(row, values=['(todos)'],
                                              variable=self._type_var,
                                              width=120, height=28,
                                              font=T.TYPE['body'],
                                              dropdown_font=T.TYPE['body'])
        self._type_menu.pack(side='left', padx=2)

        ctk.CTkLabel(row, text='  Tamaño:', font=T.TYPE['caption'],
                     text_color=T.COLORS['on_surface_var']).pack(side='left', padx=(8, 2))
        self._smin_var = ctk.StringVar()
        ctk.CTkEntry(row, textvariable=self._smin_var, width=70, height=28,
                     font=T.TYPE['body'],
                     fg_color=T.COLORS['surface_c'],
                     border_color=T.COLORS['outline_var'],
                     text_color=T.COLORS['on_surface'],
                     placeholder_text='min').pack(side='left', padx=2)
        ctk.CTkLabel(row, text='–', font=T.TYPE['caption'],
                     text_color=T.COLORS['on_surface_var']).pack(side='left')
        self._smax_var = ctk.StringVar()
        ctk.CTkEntry(row, textvariable=self._smax_var, width=70, height=28,
                     font=T.TYPE['body'],
                     fg_color=T.COLORS['surface_c'],
                     border_color=T.COLORS['outline_var'],
                     text_color=T.COLORS['on_surface'],
                     placeholder_text='max').pack(side='left', padx=2)
        self._sunit_var = ctk.StringVar(value='KB')
        ctk.CTkOptionMenu(row, values=['B', 'KB', 'MB'],
                          variable=self._sunit_var,
                          width=60, height=28,
                          font=T.TYPE['body'],
                          dropdown_font=T.TYPE['body']).pack(side='left', padx=2)

        self._valid_only = ctk.BooleanVar(value=False)
        ctk.CTkCheckBox(row, text='Solo válidos',
                        variable=self._valid_only,
                        font=T.TYPE['caption'],
                        checkbox_width=14, checkbox_height=14,
                        text_color=T.COLORS['on_surface']).pack(side='left', padx=10)

        self._count_lbl = ctk.CTkLabel(row, text='0/0',
                                        font=T.TYPE['mono'],
                                        text_color=T.COLORS['on_surface_var'])
        self._count_lbl.pack(side='right', padx=4)

        # Wire live filter
        for v in (self._search_var, self._type_var, self._smin_var,
                  self._smax_var, self._sunit_var, self._valid_only):
            v.trace_add('write', lambda *_: self._debounced_refresh())

    def _build_table(self, parent):
        wrap = ctk.CTkFrame(parent, fg_color=T.COLORS['surface_c_lowest'],
                              corner_radius=T.RADIUS['md'])
        wrap.grid(row=0, column=0, sticky='nsew', padx=(0, 8))

        cols = (('type', 'Tipo', 100),
                ('size', 'Tamaño', 90),
                ('size_h', 'Legible', 90),
                ('sector', 'Sector', 110),
                ('offset', 'Offset', 110),
                ('valid', 'Válido', 80),
                ('md5', 'MD5 (16)', 130))
        self._tree = ttk.Treeview(wrap,
                                    columns=[c[0] for c in cols],
                                    show='headings',
                                    style='GRK.Treeview',
                                    selectmode='extended',
                                    height=14)
        for cid, lbl, w in cols:
            self._tree.heading(cid, text=lbl,
                                command=lambda c=cid: self._sort_by(c))
            self._tree.column(cid, width=w, anchor='w', stretch=False)

        self._tree.tag_configure('valid', foreground=T.COLORS['success'])
        self._tree.tag_configure('partial', foreground=T.COLORS['warning'])
        self._tree.tag_configure('odd', background=T.COLORS['surface_c_low'])

        vsb = ttk.Scrollbar(wrap, orient='vertical',
                              command=self._tree.yview,
                              style='GRK.Vertical.TScrollbar')
        self._tree.configure(yscrollcommand=vsb.set)
        self._tree.pack(side='left', fill='both', expand=True, padx=(8, 0), pady=8)
        vsb.pack(side='right', fill='y', pady=8, padx=(0, 8))

        self._tree.bind('<<TreeviewSelect>>', lambda e: self._on_row_select())
        self._tree.bind('<Double-Button-1>', lambda e: self._open_selected())

    def _build_preview(self, parent):
        wrap = ctk.CTkFrame(parent, fg_color=T.COLORS['surface_c_lowest'],
                              corner_radius=T.RADIUS['md'])
        wrap.grid(row=0, column=1, sticky='nsew')
        ctk.CTkLabel(wrap, text='Vista previa',
                     font=T.TYPE['title'],
                     text_color=T.COLORS['on_surface']).pack(anchor='w', padx=14, pady=(12, 4))

        self._preview_label = ctk.CTkLabel(wrap, text='Selecciona un archivo de la lista',
                                              font=T.TYPE['body'],
                                              text_color=T.COLORS['on_surface_var'])
        self._preview_label.pack(expand=True, padx=14, pady=14)

        self._preview_meta = ctk.CTkLabel(wrap, text='', font=T.TYPE['mono_sm'],
                                            text_color=T.COLORS['on_surface_var'],
                                            justify='left', anchor='w')
        self._preview_meta.pack(fill='x', padx=14, pady=(0, 4))

        self._open_ext_btn = ctk.CTkButton(wrap, text='Abrir con sistema',
                                              fg_color=T.COLORS['secondary_container'],
                                              hover_color=T.COLORS['secondary'],
                                              text_color=T.COLORS['on_secondary_container'],
                                              font=T.TYPE['body'],
                                              command=self._open_selected,
                                              state='disabled', height=30)
        self._open_ext_btn.pack(fill='x', padx=14, pady=(0, 14))

    def _build_actions(self, parent):
        row = ctk.CTkFrame(parent, fg_color='transparent')
        row.pack(fill='x', padx=14, pady=10)

        ctk.CTkButton(row, text='Sel. todo', width=110, height=30,
                      fg_color=T.COLORS['surface_c'],
                      hover_color=T.COLORS['surface_c_high'],
                      text_color=T.COLORS['on_surface'],
                      font=T.TYPE['body'],
                      command=self._select_all).pack(side='left', padx=2)
        ctk.CTkButton(row, text='Sel. válidos', width=110, height=30,
                      fg_color=T.COLORS['surface_c'],
                      hover_color=T.COLORS['surface_c_high'],
                      text_color=T.COLORS['on_surface'],
                      font=T.TYPE['body'],
                      command=self._select_valid).pack(side='left', padx=2)
        ctk.CTkButton(row, text='Limpiar', width=90, height=30,
                      fg_color=T.COLORS['surface_c'],
                      hover_color=T.COLORS['surface_c_high'],
                      text_color=T.COLORS['on_surface'],
                      font=T.TYPE['body'],
                      command=self._select_none).pack(side='left', padx=2)

        self._sel_info = ctk.CTkLabel(row, text='Selección: 0 (—)',
                                        font=T.TYPE['caption'],
                                        text_color=T.COLORS['on_surface_var'])
        self._sel_info.pack(side='left', padx=12)

        ctk.CTkButton(row, text='📊 Exportar CSV', width=130, height=30,
                      fg_color=T.COLORS['secondary_container'],
                      hover_color=T.COLORS['secondary'],
                      text_color=T.COLORS['on_secondary_container'],
                      font=T.TYPE['body'],
                      command=lambda: self._export('csv')).pack(side='left', padx=4)
        ctk.CTkButton(row, text='📋 JSON', width=90, height=30,
                      fg_color=T.COLORS['secondary_container'],
                      hover_color=T.COLORS['secondary'],
                      text_color=T.COLORS['on_secondary_container'],
                      font=T.TYPE['body'],
                      command=lambda: self._export('json')).pack(side='left', padx=2)

        ctk.CTkButton(row, text='💾  Recuperar seleccionados',
                      width=220, height=34,
                      fg_color=T.COLORS['primary_container'],
                      hover_color=T.COLORS['primary'],
                      text_color=T.COLORS['on_primary_container'],
                      font=T.TYPE['body_bold'],
                      command=self._recover_selected).pack(side='right', padx=2)

    # ---------- disk change ----------
    def _on_disk_change(self, disk: dict):
        self._disk = disk
        # Refresh checkpoint list filtered by the newly-selected disk
        try:
            self._refresh_checkpoints()
        except Exception:
            pass

    # ---------- scan lifecycle ----------
    # ---------- mode handling (Phase 7) ----------
    def _on_mode_change(self):
        mode = self._scan_mode_var.get() if self._scan_mode_var else 'depth'
        for panel in (getattr(self, '_depth_panel', None),
                       getattr(self, '_range_panel', None),
                       getattr(self, '_resume_panel', None)):
            if panel is not None:
                try: panel.pack_forget()
                except Exception: pass
        if mode == 'depth' and self._depth_panel is not None:
            self._depth_panel.pack(fill='x', pady=4, before=None)
        elif mode == 'range' and self._range_panel is not None:
            self._range_panel.pack(fill='x', pady=4)
        elif mode == 'resume' and self._resume_panel is not None:
            self._resume_panel.pack(fill='x', pady=4)
            self._refresh_checkpoints()

    def _refresh_checkpoints(self):
        try:
            import scan_state
        except Exception:
            return
        idx = self._disk['index'] if self._disk else None
        items = scan_state.list_for_disk(idx)
        if not items:
            self._resume_menu.configure(values=['(sin checkpoints)'])
            self._resume_var.set('(sin checkpoints)')
            self._resume_path = None
            return
        labels = []
        self._resume_lookup: dict[str, dict] = {}
        for it in items:
            ts = time.strftime('%Y-%m-%d %H:%M', time.localtime(it.get('mtime', 0)))
            label = (f'{ts}  ·  Disco {it["disk_index"]}  ·  '
                     f'{it["files_found"]} archivos · '
                     f'{_fmt_size(it["bytes_read"])} escaneados · '
                     f'{it["status"]}')
            labels.append(label)
            self._resume_lookup[label] = it
        self._resume_menu.configure(values=labels)
        self._resume_var.set(labels[0])
        self._resume_path = items[0]['path']

    def _on_checkpoint_pick(self, label):
        it = getattr(self, '_resume_lookup', {}).get(label)
        if not it:
            return
        self._resume_path = it['path']

    def _delete_checkpoint(self):
        if not self._resume_path:
            self._ops.toast('Sin checkpoint seleccionado.', kind='info')
            return
        from disks_view import ConfirmInline
        path = self._resume_path
        ConfirmInline(self,
                       icon='🗑',
                       title='Eliminar checkpoint',
                       message=f'Borra el checkpoint:\n{os.path.basename(path)}',
                       confirm_label='Eliminar',
                       confirm_color=T.COLORS['error'],
                       on_confirm=lambda: self._do_delete_checkpoint(path))

    def _do_delete_checkpoint(self, path):
        try:
            import scan_state
            scan_state.delete(path)
            self._ops.toast('Checkpoint eliminado.', kind='success')
        except Exception:
            self._ops.toast('No se pudo eliminar.', kind='warning')
        self._refresh_checkpoints()

    def _parse_lba(self, text: str) -> Optional[int]:
        if not text or not text.strip():
            return None
        try:
            base = self._lba_base_var.get() if hasattr(self, '_lba_base_var') else 'dec'
            return int(text.strip(), 16 if base == 'hex' else 10)
        except (ValueError, AttributeError):
            return None

    # ---------- scan lifecycle (Phase 7) ----------
    def _start_scan(self):
        if self._running:
            return
        if not self._disk:
            self._ops.toast('Selecciona un disco primero.', kind='info')
            return

        mode = self._scan_mode_var.get() if self._scan_mode_var else 'depth'
        disk_size = int(self._disk.get('size', 0) or 0)

        # Determine allowed types + start_byte + end_byte + preload_found
        preload_found: list[dict] = []
        start_byte = 0
        end_byte = disk_size
        allowed: set = set()

        if mode == 'depth':
            allowed = {t for t, v in self._format_vars.items() if v.get()}
            if not allowed:
                self._ops.toast('Selecciona al menos un formato a buscar.', kind='info')
                return
            depth_map = {'quick': 5*1024**3, 'normal': 25*1024**3,
                          'deep': 100*1024**3, 'full': -1}
            limit = depth_map.get(self._depth_var.get(), 25*1024**3)
            end_byte = disk_size if limit == -1 else min(limit, disk_size)
        elif mode == 'range':
            allowed = {t for t, v in self._format_vars.items() if v.get()}
            if not allowed:
                self._ops.toast('Selecciona al menos un formato a buscar.', kind='info')
                return
            lba_s = self._parse_lba(self._lba_start_var.get()) or 0
            lba_e = self._parse_lba(self._lba_end_var.get())
            start_byte = lba_s * 512
            end_byte = (lba_e * 512) if lba_e is not None else disk_size
            if start_byte >= end_byte or start_byte < 0 or end_byte > disk_size:
                self._ops.toast('Rango LBA inválido para este disco.', kind='warning')
                return
        elif mode == 'resume':
            try:
                import scan_state
            except Exception:
                self._ops.toast('Módulo de checkpoint no disponible.', kind='warning')
                return
            if not self._resume_path:
                self._ops.toast('Selecciona un checkpoint.', kind='info')
                return
            cp = scan_state.load(self._resume_path)
            if not cp:
                self._ops.toast('Checkpoint inválido o corrupto.', kind='warning')
                return
            cfg = cp.get('config', {})
            prog = cp.get('progress', {})
            allowed = set(cfg.get('allowed_types') or [])
            start_byte = int(prog.get('bytes_read', 0))
            end_byte = int(cfg.get('end_byte', disk_size))
            preload_found = list(cp.get('found') or [])
            # Restore the started_ts so the new checkpoint overwrites the old one
            self._scan_started_ts = float(prog.get('started', time.time()))
            # Restore disk + workers config visually if user agrees
            cfg_workers = cfg.get('n_workers')
            cfg_block   = cfg.get('block_mb')
            if cfg_workers and hasattr(self, '_workers_var'):
                self._workers_var.set(str(cfg_workers))
            if cfg_block and hasattr(self, '_block_var'):
                self._block_var.set(str(cfg_block))

        if mode != 'resume':
            self._scan_started_ts = time.time()

        if not allowed:
            self._ops.toast('No hay formatos para escanear.', kind='warning')
            return
        if end_byte <= start_byte:
            self._ops.toast('Rango vacío.', kind='warning')
            return

        try:
            n_workers = int(self._workers_var.get())
        except ValueError:
            n_workers = 4
        try:
            block_mb = int(self._block_var.get())
        except ValueError:
            block_mb = 16

        # Reset state — preserve preloaded results from checkpoint
        import queue as _q
        self._cancel.clear()
        self._pause.clear()
        self._paused = False
        self._running = True
        self._found = list(preload_found)
        self._tree.delete(*self._tree.get_children())
        if self._found:
            self._refresh_type_menu()
            self._refresh_view()
        self._result_queue = _q.Queue()
        self._progress = {'bytes': start_byte, 'files': len(self._found),
                            'total': end_byte, 'started': self._scan_started_ts,
                            'start_byte': start_byte}
        self._scan_config = {
            'allowed_types': sorted(allowed),
            'n_workers': n_workers, 'block_mb': block_mb,
            'start_byte': start_byte, 'end_byte': end_byte,
            'mode': mode,
        }

        self._scan_btn.configure(state='disabled')
        self._cancel_btn.configure(state='normal')
        self._pause_btn.configure(state='normal', text='⏸  Pausar')
        kind = {'depth': 'profundidad', 'range': 'rango LBA',
                  'resume': 'reanudación'}.get(mode, mode)
        self._prog_lbl.configure(
            text=f'Iniciando escaneo ({kind}) — async I/O…',
            text_color=T.COLORS['warning'])

        self._op_id = self._ops.start(
            f'Recuperación · Disco {self._disk["index"]} ({kind})',
            kind='scan', on_cancel=self._cancel_scan)

        def _on_match(file_info):
            self._result_queue.put(file_info)

        def _on_progress(bytes_read, files_found):
            self._progress['bytes'] = bytes_read
            self._progress['files'] = files_found

        def _orchestrate():
            try:
                reader_t, scanner_ts = FE.run_parallel_scan_v2(
                    self._disk['index'],
                    int(start_byte), int(end_byte),
                    allowed,
                    n_workers, block_mb,
                    _on_match, _on_progress,
                    self._cancel, self._pause)
                reader_t.join()
                for t in scanner_ts:
                    t.join()
            except Exception as e:
                self.after(0, lambda: self._ops.update(
                    self._op_id, status='error', message=str(e)[:140]))
            finally:
                self._running = False
                self.after(0, self._on_scan_done)

        threading.Thread(target=_orchestrate, daemon=True,
                          name='grk-orchestrator-v2').start()
        self.after(120, self._drain_queue)
        self.after(250, self._update_progress)
        # Auto-save checkpoint every 10 s
        self._auto_save_handle = self.after(10000, self._tick_autosave)

    def _toggle_pause(self):
        if not self._running:
            return
        if self._paused:
            # Resume
            self._pause.clear()
            self._paused = False
            self._pause_btn.configure(text='⏸  Pausar')
            self._prog_lbl.configure(text='Reanudando…',
                                       text_color=T.COLORS['warning'])
            if self._op_id:
                self._ops.update(self._op_id, status='running',
                                  message='Reanudando…')
        else:
            # Pause + save checkpoint
            self._pause.set()
            self._paused = True
            self._pause_btn.configure(text='▶  Reanudar')
            self._prog_lbl.configure(text='Pausado — checkpoint guardado',
                                       text_color=T.COLORS['warning'])
            if self._op_id:
                self._ops.update(self._op_id, status='paused',
                                  message='Pausado por usuario')
            self._save_checkpoint('paused')

    def _cancel_scan(self):
        if self._running:
            self._cancel.set()
            self._pause.clear()  # so workers waiting in pause exit
            self._prog_lbl.configure(text='Cancelando…',
                                       text_color=T.COLORS['error'])

    def _tick_autosave(self):
        if not self._running:
            return
        if not self._paused and self._cancel.is_set() is False:
            self._save_checkpoint('running')
        self._auto_save_handle = self.after(10000, self._tick_autosave)

    def _save_checkpoint(self, status: str):
        try:
            import scan_state
        except Exception:
            return
        if not self._disk:
            return
        state = {
            'version': 1,
            'disk': {'index': self._disk.get('index'),
                       'model': self._disk.get('model'),
                       'size':  self._disk.get('size')},
            'config': dict(getattr(self, '_scan_config', {})),
            'progress': {
                'bytes_read':  int(self._progress.get('bytes', 0)),
                'files_found': int(self._progress.get('files', 0)),
                'started':     float(self._progress.get('started', time.time())),
                'elapsed_s':   time.time() - float(self._progress.get('started', time.time())),
            },
            'found':  list(self._found),
            'status': status,
        }
        scan_state.save(state)
        scan_state.prune(20)

    def _on_scan_done(self):
        self._drain_queue()
        elapsed = time.time() - self._progress['started']
        cancelled = self._cancel.is_set()
        kind_msg = 'Cancelado' if cancelled else 'Completado'
        files = len(self._found)
        # Cancel autosave loop
        if self._auto_save_handle:
            try: self.after_cancel(self._auto_save_handle)
            except Exception: pass
            self._auto_save_handle = None
        self._scan_btn.configure(state='normal')
        self._cancel_btn.configure(state='disabled')
        self._pause_btn.configure(state='disabled', text='⏸  Pausar')
        self._paused = False
        self._prog_bar.set(1.0 if not cancelled else self._prog_bar.get())
        self._prog_lbl.configure(
            text=f'{kind_msg}: {files} archivos en {_fmt_duration(elapsed)}',
            text_color=(T.COLORS['error'] if cancelled else T.COLORS['success']))
        if self._op_id:
            status = 'cancelled' if cancelled else 'done'
            self._ops.finish(self._op_id, status=status,
                              message=f'{files} archivos en {_fmt_duration(elapsed)}')
            self._op_id = None
        # Final checkpoint
        try:
            self._save_checkpoint('cancelled' if cancelled else 'done')
        except Exception:
            pass
        # Refresh checkpoint list to expose the new file
        try: self._refresh_checkpoints()
        except Exception: pass
        # History
        self._history.append('carve',
                              self._disk['index'] if self._disk else '?',
                              ('cancelled' if cancelled else 'done'),
                              elapsed,
                              f'{files} archivos encontrados',
                              self._out_var.get() or '')

    def _drain_queue(self):
        new_count = 0
        if self._result_queue is not None:
            try:
                while True:
                    item = self._result_queue.get_nowait()
                    self._found.append(item)
                    new_count += 1
            except Exception:
                pass
        if new_count:
            self._refresh_type_menu()
            self._refresh_view()
        if self._running:
            self.after(120, self._drain_queue)

    def _update_progress(self):
        p = self._progress
        elapsed = max(0.001, time.time() - p['started'])
        done = p['bytes']
        total = max(1, p['total'])
        # Speed: only count bytes scanned in THIS session (excluding the
        # checkpoint head-start when resuming) so the rate isn't artificially
        # inflated.
        start_byte = int(p.get('start_byte', 0))
        delta = max(0, done - start_byte)
        speed = delta / elapsed
        pct = min(1.0, done / total)
        eta = (total - done) / speed if speed > 0 else 0
        self._prog_bar.set(pct)
        prefix = '⏸ ' if self._paused else ''
        self._prog_lbl.configure(
            text=(f'{prefix}{_fmt_size(done)} / {_fmt_size(total)}  ·  '
                  f'{_fmt_size(int(speed))}/s  ·  ETA {_fmt_duration(eta)}  ·  '
                  f'{p["files"]} archivos  ·  {pct*100:.1f}%'),
            text_color=(T.COLORS['warning'] if self._paused
                          else T.COLORS['on_surface_var']))
        if self._op_id:
            self._ops.update(self._op_id,
                              progress=pct,
                              message=f'{p["files"]} archivos · {_fmt_size(int(speed))}/s',
                              eta=eta)
        if self._running:
            self.after(250, self._update_progress)

    # ---------- filter & sort ----------
    def _debounced_refresh(self):
        if self._refresh_handle:
            try: self.after_cancel(self._refresh_handle)
            except Exception: pass
        self._refresh_handle = self.after(120, self._refresh_view)

    def _refresh_view(self):
        search = (self._search_var.get() or '').lower().strip()
        type_f = self._type_var.get()
        valid_only = self._valid_only.get()
        unit = self._sunit_var.get()
        try: smin = float(self._smin_var.get()) * {'B': 1, 'KB': 1024, 'MB': 1024**2}[unit]
        except Exception: smin = None
        try: smax = float(self._smax_var.get()) * {'B': 1, 'KB': 1024, 'MB': 1024**2}[unit]
        except Exception: smax = None

        view: list[int] = []
        for i, f in enumerate(self._found):
            if type_f and type_f != '(todos)' and f.get('type') != type_f:
                continue
            if valid_only and not f.get('valid'):
                continue
            if smin is not None and f.get('size', 0) < smin:
                continue
            if smax is not None and f.get('size', 0) > smax:
                continue
            if search:
                hay = f"{f.get('type','')} {f.get('md5','')} {f.get('sector','')} {f.get('offset',0):x}".lower()
                if search not in hay:
                    continue
            view.append(i)

        if self._sort_col:
            keymap = {
                'type':   lambda i: self._found[i].get('type', ''),
                'size':   lambda i: self._found[i].get('size', 0),
                'size_h': lambda i: self._found[i].get('size', 0),
                'sector': lambda i: self._found[i].get('sector', 0),
                'offset': lambda i: self._found[i].get('offset', 0),
                'valid':  lambda i: int(bool(self._found[i].get('valid'))),
                'md5':    lambda i: self._found[i].get('md5', ''),
            }
            view.sort(key=keymap.get(self._sort_col, lambda i: i),
                      reverse=self._sort_reverse)

        # Rebuild treeview
        self._tree.delete(*self._tree.get_children())
        for row_i, idx in enumerate(view):
            f = self._found[idx]
            tag = ('valid', 'odd') if (f.get('valid') and row_i % 2) else (
                ('valid',) if f.get('valid') else
                ('partial', 'odd') if row_i % 2 else ('partial',))
            self._tree.insert('', 'end', iid=str(idx),
                                values=(f.get('type', ''),
                                        f.get('size', 0),
                                        _fmt_size(f.get('size', 0)),
                                        f"{f.get('sector', 0):,}",
                                        f"0x{f.get('offset', 0):X}",
                                        '✓' if f.get('valid') else '?',
                                        (f.get('md5') or '')[:16] + '…'),
                                tags=tag)
        self._count_lbl.configure(text=f'{len(view)}/{len(self._found)}')
        # Keep gallery in sync if it's the active view
        if getattr(self, '_view_mode_var', None) and self._view_mode_var.get() == 'gallery':
            self._render_gallery()

    def _refresh_type_menu(self):
        types = sorted({f.get('type', '') for f in self._found if f.get('type')})
        self._type_menu.configure(values=['(todos)'] + types)

    # ---------- gallery view ----------
    def _switch_view(self):
        mode = self._view_mode_var.get()
        for w in self._results_outer.winfo_children():
            try:
                w.pack_forget()
            except Exception:
                pass
        if mode == 'gallery':
            if self._gallery is None:
                self._gallery = ctk.CTkScrollableFrame(self._results_outer,
                                                          fg_color=T.COLORS['surface_c_lowest'],
                                                          corner_radius=T.RADIUS['md'])
            self._gallery.pack(fill='both', expand=True)
            self._render_gallery()
        else:
            self._table_master.pack(fill='both', expand=True)

    def _render_gallery(self):
        if self._gallery is None:
            return
        for w in self._gallery.winfo_children():
            try: w.destroy()
            except Exception: pass
        # Filter to image types only — gallery has no value for binary blobs
        image_types = {'JPEG', 'JPEG/EXIF', 'PNG', 'GIF', 'BMP', 'WEBP', 'ICO'}
        image_results = [(i, f) for i, f in enumerate(self._found)
                            if f.get('type') in image_types
                            or f.get('category') == 'image']
        if not image_results:
            ctk.CTkLabel(self._gallery,
                         text=('No hay imágenes en los resultados todavía.\n\n'
                               'Lanza un escaneo o cambia los filtros para incluir tipos de imagen.'),
                         font=T.TYPE['body'],
                         text_color=T.COLORS['on_surface_var'],
                         justify='center').pack(pady=40)
            return
        # 5 columns
        cols = 5
        for col in range(cols):
            self._gallery.grid_columnconfigure(col, weight=1, uniform='g')
        for n, (orig_idx, f) in enumerate(image_results[:120]):  # cap at 120
            row, col = divmod(n, cols)
            self._render_gallery_card(row, col, orig_idx, f)

    def _render_gallery_card(self, row, col, orig_idx, f):
        card = ctk.CTkFrame(self._gallery,
                              fg_color=T.COLORS['surface_c'],
                              corner_radius=T.RADIUS['sm'])
        card.grid(row=row, column=col, sticky='nsew', padx=4, pady=4)

        thumb_holder = ctk.CTkLabel(card, text='⏳',
                                       font=(T.FONT_FAMILY, 24),
                                       text_color=T.COLORS['outline'],
                                       width=140, height=140)
        thumb_holder.pack(padx=8, pady=8)

        ctk.CTkLabel(card, text=f.get('type', '?'),
                     font=T.TYPE['caption'],
                     text_color=T.COLORS['on_surface']).pack()
        ctk.CTkLabel(card, text=_fmt_size(f.get('size', 0)),
                     font=T.TYPE['caption'],
                     text_color=T.COLORS['on_surface_var']).pack(pady=(0, 6))

        def _on_click(_e=None):
            # Select in tree (so action bar / preview pane work)
            try:
                self._tree.selection_set(str(orig_idx))
                self._tree.see(str(orig_idx))
            except Exception:
                pass
            self._render_preview(f)

        for w in (card, thumb_holder):
            w.bind('<Button-1>', _on_click)
            w.bind('<Double-Button-1>', lambda e, idx=orig_idx: self._open_recovered(idx))

        # Generate thumbnail in background
        threading.Thread(target=self._gen_thumb,
                            args=(f, thumb_holder), daemon=True).start()

    def _gen_thumb(self, f, label_widget):
        md5 = f.get('md5', '')
        cached = self._preview_cache.get(md5)
        if cached:
            self.after(0, lambda: self._set_thumb(label_widget, cached))
            return
        try:
            with open(f"\\\\.\\PhysicalDrive{self._disk['index']}", 'rb') as disk:
                disk.seek(int(f['offset']))
                data = disk.read(min(int(f['size']), 4 * 1024 * 1024))
            from PIL import Image
            img = Image.open(io.BytesIO(data))
            img.thumbnail((140, 140))
            ctk_img = ctk.CTkImage(light_image=img, dark_image=img, size=img.size)
            self._preview_cache[md5] = ctk_img
            self.after(0, lambda: self._set_thumb(label_widget, ctk_img))
        except Exception:
            self.after(0, lambda: label_widget.configure(text='⚠', font=(T.FONT_FAMILY, 24),
                                                            text_color=T.COLORS['warning']))

    def _set_thumb(self, label, image):
        try:
            label.configure(image=image, text='')
        except Exception:
            pass

    def _open_recovered(self, idx):
        try:
            f = self._found[idx]
            self._tree.selection_set(str(idx))
            self._open_selected()
        except (IndexError, ValueError):
            pass

    def _sort_by(self, col):
        rev = self._sort_col == col and not self._sort_reverse
        self._sort_col = col
        self._sort_reverse = rev
        self._refresh_view()

    # ---------- selection / preview ----------
    def _select_all(self):
        self._tree.selection_set(self._tree.get_children(''))
        self._on_row_select()

    def _select_valid(self):
        ids = [iid for iid in self._tree.get_children('')
                 if 'valid' in self._tree.item(iid, 'tags')]
        self._tree.selection_set(ids)
        self._on_row_select()

    def _select_none(self):
        self._tree.selection_set(())
        self._on_row_select()

    def _on_row_select(self):
        sel = self._tree.selection()
        size_total = 0
        for iid in sel:
            try:
                f = self._found[int(iid)]
                size_total += int(f.get('size', 0) or 0)
            except (ValueError, IndexError):
                pass
        self._sel_info.configure(text=f'Selección: {len(sel)} ({_fmt_size(size_total)})')
        # Preview the first selected item
        if sel:
            try:
                self._render_preview(self._found[int(sel[0])])
            except (ValueError, IndexError):
                pass
        else:
            self._clear_preview()

    def _clear_preview(self):
        self._preview_label.configure(text='Selecciona un archivo de la lista',
                                        image='',  # type: ignore
                                        text_color=T.COLORS['on_surface_var'])
        self._preview_meta.configure(text='')
        self._open_ext_btn.configure(state='disabled')

    def _render_preview(self, f: dict):
        # Metadata
        self._preview_meta.configure(
            text=(f"Tipo: {f.get('type', '—')}\n"
                  f"Tamaño: {_fmt_size(f.get('size', 0))}\n"
                  f"Sector: {f.get('sector', 0):,}\n"
                  f"Offset: 0x{f.get('offset', 0):X}\n"
                  f"MD5: {f.get('md5', '')}"))
        self._open_ext_btn.configure(state='normal')

        # Image thumbnail via Pillow (only for image categories)
        if f.get('category') == 'image' or f.get('type') in (
                'JPEG', 'JPEG/EXIF', 'PNG', 'GIF', 'BMP', 'WEBP'):
            md5 = f.get('md5', '')
            cached = self._preview_cache.get(md5)
            if cached:
                self._preview_label.configure(image=cached, text='')
                return
            # Read first N bytes from disk and ask Pillow for a thumbnail
            try:
                with open(f"\\\\.\\PhysicalDrive{self._disk['index']}", 'rb') as disk:
                    disk.seek(int(f['offset']))
                    data = disk.read(min(int(f['size']), 8 * 1024 * 1024))
                from PIL import Image
                img = Image.open(io.BytesIO(data))
                img.thumbnail((220, 220))
                ctk_img = ctk.CTkImage(light_image=img, dark_image=img,
                                          size=img.size)
                self._preview_cache[md5] = ctk_img
                self._preview_label.configure(image=ctk_img, text='')
            except Exception:
                self._preview_label.configure(image='',  # type: ignore
                                               text='⚠  Vista previa no disponible',
                                               text_color=T.COLORS['warning'])
        else:
            # No inline preview; show icon + format
            kind = f.get('type', 'archivo')
            self._preview_label.configure(image='',  # type: ignore
                                            text=f'📄  {kind}',
                                            text_color=T.COLORS['on_surface'])

    def _open_selected(self):
        sel = self._tree.selection()
        if not sel:
            return
        try:
            f = self._found[int(sel[0])]
        except (ValueError, IndexError):
            return
        # Read & save to a temp file then os.startfile
        try:
            import tempfile
            with open(f"\\\\.\\PhysicalDrive{self._disk['index']}", 'rb') as disk:
                disk.seek(int(f['offset']))
                data = disk.read(int(f['size']))
            tmp = tempfile.NamedTemporaryFile(delete=False,
                                                suffix=f.get('ext', '.bin'),
                                                prefix='grk_preview_')
            tmp.write(data)
            tmp.close()
            os.startfile(tmp.name)
            self._ops.toast(f'Abriendo {os.path.basename(tmp.name)}', kind='info')
        except Exception as e:
            self._ops.toast(f'No se pudo abrir: {str(e)[:100]}', kind='info')

    # ---------- recovery / export ----------
    def _recover_selected(self):
        sel = self._tree.selection()
        if not sel:
            self._ops.toast('Selecciona al menos un archivo.', kind='info')
            return
        files = []
        for iid in sel:
            try:
                files.append(self._found[int(iid)])
            except (ValueError, IndexError):
                pass
        if not files:
            return
        dest = self._out_var.get() or filedialog.askdirectory(title='Carpeta de destino')
        if not dest:
            return
        try:
            os.makedirs(dest, exist_ok=True)
        except OSError:
            self._ops.toast('No se pudo crear la carpeta de destino.', kind='info')
            return
        if not self._out_var.get():
            self._out_var.set(dest)
            self._settings.set('recover_output', dest)

        op_id = self._ops.start(f'Recuperando {len(files)} archivos…',
                                  kind='recover')
        done = [0]
        errors = [0]

        def _worker():
            try:
                with open(f"\\\\.\\PhysicalDrive{self._disk['index']}", 'rb') as disk:
                    for i, f in enumerate(files):
                        try:
                            disk.seek(int(f['offset']))
                            data = disk.read(int(f['size']))
                            md5 = (f.get('md5') or '')[:8]
                            fn = f"recovered_{f['sector']}_{md5}{f.get('ext', '.bin')}"
                            with open(os.path.join(dest, fn), 'wb') as out:
                                out.write(data)
                            done[0] += 1
                        except Exception:
                            errors[0] += 1
                        self._ops.update(op_id,
                                          progress=(i + 1) / len(files),
                                          message=f'{done[0]} OK · {errors[0]} errores')
                # Report
                try:
                    with open(os.path.join(dest, 'recovery_report.csv'), 'w',
                                encoding='utf-8') as fh:
                        fh.write('Sector,Offset_Hex,Type,Size,MD5,Filename,Valid\n')
                        for f in files:
                            md5 = (f.get('md5') or '')[:8]
                            fn = f"recovered_{f['sector']}_{md5}{f.get('ext', '.bin')}"
                            fh.write(f"{f.get('sector', '')},0x{f.get('offset', 0):X},"
                                     f"{f.get('type', '')},{f.get('size', 0)},"
                                     f"{f.get('md5', '')},{fn},{f.get('valid', False)}\n")
                except OSError:
                    pass
                self._ops.finish(op_id, status='done',
                                  message=f'{done[0]} recuperados · destino: {dest}')
                self._history.append('recover', self._disk['index'], 'done',
                                       0, f'{done[0]}/{len(files)} archivos', dest)
            except Exception as e:
                self._ops.finish(op_id, status='error', message=str(e)[:140])

        threading.Thread(target=_worker, daemon=True).start()

    def _export(self, fmt: str):
        if not self._found:
            self._ops.toast('No hay resultados para exportar.', kind='info')
            return
        if fmt == 'csv':
            path = filedialog.asksaveasfilename(defaultextension='.csv',
                                                  filetypes=[('CSV', '*.csv')])
            if not path: return
            with open(path, 'w', encoding='utf-8') as fh:
                fh.write('Sector,Offset_Hex,Type,Ext,Size_Bytes,Valid,MD5\n')
                for f in self._found:
                    fh.write(f"{f.get('sector','')},0x{f.get('offset',0):X},"
                             f"{f.get('type','')},{f.get('ext','')},"
                             f"{f.get('size',0)},{f.get('valid',False)},"
                             f"{f.get('md5','')}\n")
        else:
            path = filedialog.asksaveasfilename(defaultextension='.json',
                                                  filetypes=[('JSON', '*.json')])
            if not path: return
            with open(path, 'w', encoding='utf-8') as fh:
                json.dump(self._found, fh, indent=2, default=str)
        self._ops.toast(f'Exportado: {os.path.basename(path)}', kind='info')


# =============================================================
#   Tab 2 — Hex viewer
# =============================================================

class HexView(ctk.CTkFrame):
    """Sector-level hex dump + structure decoder.
    Phase 6: hex/ASCII pattern search with highlighting + persistent
    per-disk bookmarks (saved to settings.json).
    """

    def __init__(self, parent, ops, settings):
        super().__init__(parent, fg_color=T.COLORS['surface'])
        self._ops = ops
        self._settings = settings
        self._disk: Optional[dict] = None
        self._sector = 0
        self._sys = None
        self._raw_data: bytes = b''
        self._build()
        threading.Thread(target=self._init_backend, daemon=True).start()

    def _build(self):
        outer = ctk.CTkFrame(self, fg_color=T.COLORS['surface'])
        outer.pack(fill='both', expand=True, padx=20, pady=12)

        # Top: disk picker + LBA toolbar
        top = ctk.CTkFrame(outer, fg_color=T.COLORS['surface_c_low'],
                            corner_radius=T.RADIUS['md'])
        top.pack(fill='x', pady=(0, 12))
        DiskPicker(top, on_select=self._on_disk_change).pack(fill='x',
                                                                padx=14, pady=12)

        toolbar = ctk.CTkFrame(outer, fg_color=T.COLORS['surface_c_low'],
                                 corner_radius=T.RADIUS['md'])
        toolbar.pack(fill='x', pady=(0, 12))
        bar = ctk.CTkFrame(toolbar, fg_color='transparent')
        bar.pack(fill='x', padx=14, pady=10)

        ctk.CTkLabel(bar, text='LBA:', font=T.TYPE['body_bold'],
                     text_color=T.COLORS['on_surface']).pack(side='left', padx=(0, 6))
        self._lba_var = ctk.StringVar(value='0')
        ent = ctk.CTkEntry(bar, textvariable=self._lba_var, width=140, height=32,
                            font=T.TYPE['mono'],
                            fg_color=T.COLORS['surface_c'],
                            border_color=T.COLORS['outline_var'],
                            text_color=T.COLORS['on_surface'])
        ent.pack(side='left')
        ent.bind('<Return>', lambda e: self._jump_lba())

        ctk.CTkButton(bar, text='Ir', width=60, height=32,
                      fg_color=T.COLORS['primary_container'],
                      hover_color=T.COLORS['primary'],
                      text_color=T.COLORS['on_primary_container'],
                      font=T.TYPE['body'],
                      command=self._jump_lba).pack(side='left', padx=4)
        ctk.CTkButton(bar, text='◀ Prev', width=70, height=32,
                      fg_color=T.COLORS['surface_c'],
                      hover_color=T.COLORS['surface_c_high'],
                      text_color=T.COLORS['on_surface'],
                      font=T.TYPE['body'],
                      command=lambda: self._nav(-1)).pack(side='left', padx=2)
        ctk.CTkButton(bar, text='Next ▶', width=70, height=32,
                      fg_color=T.COLORS['surface_c'],
                      hover_color=T.COLORS['surface_c_high'],
                      text_color=T.COLORS['on_surface'],
                      font=T.TYPE['body'],
                      command=lambda: self._nav(1)).pack(side='left', padx=2)

        ctk.CTkFrame(bar, width=1, fg_color=T.COLORS['outline_var']).pack(side='left',
                                                                              fill='y',
                                                                              padx=8,
                                                                              pady=4)
        ctk.CTkButton(bar, text='MBR (0)', width=80, height=32,
                      fg_color=T.COLORS['secondary_container'],
                      hover_color=T.COLORS['secondary'],
                      text_color=T.COLORS['on_secondary_container'],
                      font=T.TYPE['body'],
                      command=lambda: self._load(0)).pack(side='left', padx=2)
        ctk.CTkButton(bar, text='GPT (1)', width=80, height=32,
                      fg_color=T.COLORS['secondary_container'],
                      hover_color=T.COLORS['secondary'],
                      text_color=T.COLORS['on_secondary_container'],
                      font=T.TYPE['body'],
                      command=lambda: self._load(1)).pack(side='left', padx=2)

        # Read-only badge
        ctk.CTkLabel(bar, text='🔒  Solo lectura',
                     font=T.TYPE['caption'],
                     text_color=T.COLORS['warning']).pack(side='right', padx=8)

        # Bookmarks bar
        bm_card = ctk.CTkFrame(outer, fg_color=T.COLORS['surface_c_low'],
                                 corner_radius=T.RADIUS['md'])
        bm_card.pack(fill='x', pady=(0, 12))
        bm_row = ctk.CTkFrame(bm_card, fg_color='transparent')
        bm_row.pack(fill='x', padx=14, pady=8)
        ctk.CTkLabel(bm_row, text='⭐ Marcadores:',
                     font=T.TYPE['body_bold'],
                     text_color=T.COLORS['on_surface_var']).pack(side='left', padx=(0, 6))
        self._bm_container = ctk.CTkFrame(bm_row, fg_color='transparent')
        self._bm_container.pack(side='left', fill='x', expand=True)
        ctk.CTkButton(bm_row, text='+ Marcar LBA actual',
                       width=160, height=26,
                       fg_color=T.COLORS['secondary_container'],
                       hover_color=T.COLORS['secondary'],
                       text_color=T.COLORS['on_secondary_container'],
                       font=T.TYPE['caption'],
                       command=self._add_bookmark).pack(side='right', padx=2)

        # Search bar
        search_card = ctk.CTkFrame(outer, fg_color=T.COLORS['surface_c_low'],
                                     corner_radius=T.RADIUS['md'])
        search_card.pack(fill='x', pady=(0, 12))
        srow = ctk.CTkFrame(search_card, fg_color='transparent')
        srow.pack(fill='x', padx=14, pady=8)
        ctk.CTkLabel(srow, text='🔍 Buscar:',
                     font=T.TYPE['body_bold'],
                     text_color=T.COLORS['on_surface_var']).pack(side='left', padx=(0, 6))
        self._search_var = ctk.StringVar()
        ctk.CTkEntry(srow, textvariable=self._search_var, width=240, height=28,
                       font=T.TYPE['mono'],
                       fg_color=T.COLORS['surface_c'],
                       border_color=T.COLORS['outline_var'],
                       text_color=T.COLORS['on_surface'],
                       placeholder_text='hex (FF D8) o texto').pack(side='left', padx=4)
        self._search_mode = ctk.StringVar(value='hex')
        for label, val in [('Hex', 'hex'), ('ASCII', 'ascii')]:
            ctk.CTkRadioButton(srow, text=label, variable=self._search_mode,
                                 value=val, font=T.TYPE['caption'],
                                 text_color=T.COLORS['on_surface'],
                                 radiobutton_width=14, radiobutton_height=14
                                 ).pack(side='left', padx=4)
        ctk.CTkButton(srow, text='Resaltar', width=100, height=28,
                       fg_color=T.COLORS['primary_container'],
                       hover_color=T.COLORS['primary'],
                       text_color=T.COLORS['on_primary_container'],
                       font=T.TYPE['caption'],
                       command=self._do_search).pack(side='left', padx=4)
        self._search_count_lbl = ctk.CTkLabel(srow, text='',
                                                 font=T.TYPE['caption'],
                                                 text_color=T.COLORS['on_surface_var'])
        self._search_count_lbl.pack(side='left', padx=8)

        # Body: split view
        body = ctk.CTkFrame(outer, fg_color='transparent')
        body.pack(fill='both', expand=True)
        body.grid_columnconfigure(0, weight=2)
        body.grid_columnconfigure(1, weight=1)
        body.grid_rowconfigure(0, weight=1)

        # Hex panel
        hex_card = ctk.CTkFrame(body, fg_color=T.COLORS['surface_c_lowest'],
                                  corner_radius=T.RADIUS['md'])
        hex_card.grid(row=0, column=0, sticky='nsew', padx=(0, 8))
        self._hex_text = ctk.CTkTextbox(hex_card, font=T.TYPE['mono'],
                                          fg_color=T.COLORS['surface_c_lowest'],
                                          text_color=T.COLORS['success'],
                                          wrap='none')
        self._hex_text.pack(fill='both', expand=True, padx=8, pady=8)

        # Decoder panel
        dec_card = ctk.CTkFrame(body, fg_color=T.COLORS['surface_c_lowest'],
                                  corner_radius=T.RADIUS['md'])
        dec_card.grid(row=0, column=1, sticky='nsew')
        ctk.CTkLabel(dec_card, text='🔍  Decodificador',
                     font=T.TYPE['title'],
                     text_color=T.COLORS['on_surface']).pack(anchor='w',
                                                                padx=14, pady=(12, 4))
        self._decoder = ctk.CTkScrollableFrame(dec_card,
                                                  fg_color=T.COLORS['surface_c_lowest'],
                                                  corner_radius=0)
        self._decoder.pack(fill='both', expand=True, padx=8, pady=(0, 8))

    def _init_backend(self):
        try:
            from core.sys_tools import DiskSystem
            self._sys = DiskSystem()
        except Exception:
            self._sys = None

    def _on_disk_change(self, disk: dict):
        self._disk = disk
        self._load(0)

    def _jump_lba(self):
        try:
            self._load(int(self._lba_var.get()))
        except ValueError:
            self._ops.toast('LBA inválido.', kind='info')

    def _nav(self, direction: int):
        self._load(self._sector + direction)

    def _load(self, lba: int):
        if not self._disk or not self._sys:
            return
        if lba < 0:
            lba = 0
        self._sector = lba
        self._lba_var.set(str(lba))

        def _w():
            data = self._sys.read_disk_bytes(self._disk['index'], 512, lba * 512)
            self.after(0, lambda: self._render(data or b''))
        threading.Thread(target=_w, daemon=True).start()

    def _render(self, data: bytes):
        self._raw_data = data
        self._hex_text.configure(state='normal')
        self._hex_text.delete('1.0', 'end')

        # Configure highlight tag once (idempotent)
        try:
            self._hex_text.tag_config('match',
                                        background=T.COLORS['primary_container'],
                                        foreground=T.COLORS['on_primary_container'])
        except Exception:
            pass

        if not data:
            self._hex_text.insert('end', '⚠ ERROR: SECTOR ILEGIBLE\n\n'
                                            'Verifica permisos de admin o si el LBA está dentro del rango.')
            self._hex_text.configure(state='disabled')
            self._render_decoder(b'')
            self._search_count_lbl.configure(text='')
            return

        # Hex dump format
        lines = ['OFFSET     | 00 01 02 03 04 05 06 07 08 09 0A 0B 0C 0D 0E 0F | ASCII',
                 '-' * 78]
        for i in range(0, len(data), 16):
            chunk = data[i:i+16]
            hex_s = ' '.join(f'{b:02X}' for b in chunk)
            asc_s = ''.join(chr(b) if 32 <= b < 127 else '.' for b in chunk)
            lines.append(f'{i:08X}   | {hex_s:<47} | {asc_s}')
        self._hex_text.insert('end', '\n'.join(lines))
        self._hex_text.configure(state='disabled')
        self._render_decoder(data)
        self._search_count_lbl.configure(text='')
        self._render_bookmarks()

    def _render_decoder(self, data: bytes):
        for w in self._decoder.winfo_children():
            w.destroy()

        def _info(label, value, color=None):
            f = ctk.CTkFrame(self._decoder, fg_color='transparent')
            f.pack(fill='x', pady=2)
            ctk.CTkLabel(f, text=label, font=T.TYPE['body_bold'],
                         text_color=T.COLORS['on_surface_var'],
                         width=120, anchor='w').pack(side='left')
            ctk.CTkLabel(f, text=value, font=T.TYPE['mono'],
                         text_color=color or T.COLORS['on_surface'],
                         anchor='w').pack(side='left')

        def _sep(text):
            ctk.CTkLabel(self._decoder, text=text,
                         font=T.TYPE['body_bold'],
                         text_color=T.COLORS['primary']).pack(anchor='w', pady=(12, 4))

        _info('Sector LBA', f'{self._sector}  (0x{self._sector*512:X})')

        if not data:
            return

        # MBR analysis
        if self._sector == 0 and len(data) >= 512:
            sig = data[510:512]
            valid = sig == b'\x55\xaa'
            _info('Boot signature',
                   '0x55AA  ' + ('VÁLIDO' if valid else 'INVÁLIDO'),
                   T.COLORS['success'] if valid else T.COLORS['error'])
            _sep('Tabla de particiones MBR')
            for i in range(4):
                offset = 446 + (i * 16)
                entry = data[offset:offset + 16]
                p_type = entry[4]
                if p_type == 0:
                    continue
                bootable = entry[0] == 0x80
                start_lba = int.from_bytes(entry[8:12], 'little')
                size_sec = int.from_bytes(entry[12:16], 'little')
                size_gb = (size_sec * 512) / (1024 ** 3)
                type_name = f'0x{p_type:02X}'
                if p_type == 0x07: type_name = 'NTFS / exFAT'
                if p_type == 0xEE: type_name = 'GPT PROTECTIVE'
                if p_type == 0x83: type_name = 'Linux'
                if p_type == 0x82: type_name = 'Linux swap'
                card = ctk.CTkFrame(self._decoder, fg_color=T.COLORS['surface_c'],
                                     corner_radius=T.RADIUS['sm'])
                card.pack(fill='x', pady=3)
                ctk.CTkLabel(card,
                             text=f'#{i+1}  {type_name}  {"⚡" if bootable else ""}',
                             font=T.TYPE['body_bold'],
                             text_color=T.COLORS['info']).pack(anchor='w', padx=8, pady=(6, 0))
                ctk.CTkLabel(card,
                             text=f'Start LBA: {start_lba}  ·  Size: {size_gb:.2f} GB',
                             font=T.TYPE['mono_sm'],
                             text_color=T.COLORS['on_surface_var']).pack(anchor='w',
                                                                            padx=8, pady=(0, 6))

        elif self._sector == 1 and len(data) >= 32:
            if data[0:8] == b'EFI PART':
                _info('GPT', 'DETECTADO', T.COLORS['success'])
                rev = int.from_bytes(data[8:12], 'little')
                _info('Revisión', f'v{rev >> 16}.{rev & 0xFFFF}')
                _info('Header size', str(int.from_bytes(data[12:16], 'little')))
                _info('Header CRC32', f"0x{int.from_bytes(data[16:20], 'little'):08X}")
                _info('LBA actual', str(int.from_bytes(data[24:32], 'little')))
            else:
                _info('GPT', 'NO ENCONTRADO', T.COLORS['warning'])

        # Raw interpreter
        if len(data) >= 8:
            _sep('Intérprete (primeros 8 bytes)')
            _info('Int32 LE', str(int.from_bytes(data[0:4], 'little')))
            _info('Int64 LE', str(int.from_bytes(data[0:8], 'little')))
            _info('ASCII', repr(bytes(b if 32 <= b < 127 else 0x2e for b in data[:16])))

    # ========== Search ==========
    def _do_search(self):
        query = (self._search_var.get() or '').strip()
        if not query or not self._raw_data:
            self._search_count_lbl.configure(text='')
            self._clear_highlights()
            return
        # Build needle bytes
        if self._search_mode.get() == 'hex':
            try:
                needle = bytes.fromhex(query.replace(' ', ''))
            except ValueError:
                self._ops.toast('Patrón hex inválido (ej. "FF D8 FF").', kind='warning')
                return
        else:
            needle = query.encode('latin-1', errors='replace')

        if not needle or len(needle) > len(self._raw_data):
            self._search_count_lbl.configure(text='0 coincidencias')
            self._clear_highlights()
            return

        positions = []
        start = 0
        while True:
            idx = self._raw_data.find(needle, start)
            if idx < 0: break
            positions.append(idx)
            start = idx + 1

        self._clear_highlights()
        if not positions:
            self._search_count_lbl.configure(text='0 coincidencias')
            return

        self._highlight_positions(positions, len(needle))
        self._search_count_lbl.configure(
            text=f'{len(positions)} coincidencia{"s" if len(positions) != 1 else ""}',
        )

    def _clear_highlights(self):
        try:
            self._hex_text.tag_remove('match', '1.0', 'end')
        except Exception:
            pass

    def _highlight_positions(self, positions: list[int], length: int):
        """Mark matched bytes in the hex column. The hex dump format is:
            row 0: header
            row 1: separator
            row N (N>=2): "OOOOOOOO   | XX XX XX ... | ASCII" — byte i lives
                         on row 2 + i // 16, hex column starts at char index 13.
        """
        for pos in positions:
            for offset in range(length):
                byte_pos = pos + offset
                if byte_pos >= len(self._raw_data):
                    break
                row = 2 + byte_pos // 16
                col_in_chunk = byte_pos % 16
                # Hex column starts at char index 13 (0-based after offset + space + |)
                char_start = 13 + col_in_chunk * 3
                start_idx = f'{row + 1}.{char_start}'
                end_idx   = f'{row + 1}.{char_start + 2}'
                try:
                    self._hex_text.tag_add('match', start_idx, end_idx)
                except Exception:
                    pass

    # ========== Bookmarks ==========
    def _bookmarks(self) -> list:
        bm = self._settings.get('bookmarks', []) or []
        return bm if isinstance(bm, list) else []

    def _save_bookmarks(self, bms: list):
        self._settings.set('bookmarks', bms)

    def _add_bookmark(self):
        if not self._disk:
            self._ops.toast('Selecciona un disco primero.', kind='info')
            return
        idx = self._disk['index']
        lba = self._sector
        label = f'Disco {idx} · LBA {lba}'
        bms = self._bookmarks()
        # De-dupe
        if any(b.get('disk') == idx and b.get('lba') == lba for b in bms):
            self._ops.toast('Marcador ya existente.', kind='info')
            return
        bms.append({'disk': idx, 'lba': lba, 'label': label})
        self._save_bookmarks(bms)
        self._render_bookmarks()
        self._ops.toast(f'Marcador añadido: {label}', kind='success')

    def _render_bookmarks(self):
        for w in self._bm_container.winfo_children():
            w.destroy()
        bms = self._bookmarks()
        # Filter to current disk if known
        if self._disk:
            visible = [b for b in bms if b.get('disk') == self._disk['index']]
        else:
            visible = bms
        if not visible:
            ctk.CTkLabel(self._bm_container,
                         text='(ninguno aún)',
                         font=T.TYPE['caption'],
                         text_color=T.COLORS['outline']).pack(side='left', padx=4)
            return
        for b in visible[-10:]:  # show most recent 10
            chip = ctk.CTkFrame(self._bm_container,
                                  fg_color=T.COLORS['surface_c'],
                                  corner_radius=T.RADIUS['full'])
            chip.pack(side='left', padx=2)
            txt = f'LBA {b.get("lba", 0)}'
            btn = ctk.CTkButton(chip, text=txt, height=22,
                                  fg_color='transparent',
                                  hover_color=T.COLORS['surface_c_high'],
                                  text_color=T.COLORS['on_surface'],
                                  font=T.TYPE['caption'],
                                  command=lambda lba=b.get('lba', 0): self._load(lba))
            btn.pack(side='left', padx=(8, 0))
            ctk.CTkButton(chip, text='×', width=22, height=22,
                            fg_color='transparent',
                            hover_color=T.COLORS['error_container'],
                            text_color=T.COLORS['on_surface_var'],
                            font=T.TYPE['caption'],
                            command=lambda b=b: self._remove_bookmark(b)).pack(side='left')

    def _remove_bookmark(self, target):
        bms = [b for b in self._bookmarks()
                 if not (b.get('disk') == target.get('disk') and
                         b.get('lba') == target.get('lba'))]
        self._save_bookmarks(bms)
        self._render_bookmarks()


# =============================================================
#   Tab 3 — Disk images library
# =============================================================

class ImagesView(ctk.CTkFrame):
    """List of saved .img/.dd files in a configured library + create / restore."""

    LIBRARY_DIR = os.path.join(_appdata_dir(), 'images')

    def __init__(self, parent, ops, settings, history: ForensicHistory):
        super().__init__(parent, fg_color=T.COLORS['surface'])
        self._ops = ops
        self._settings = settings
        self._history = history
        self._disk: Optional[dict] = None
        os.makedirs(self.LIBRARY_DIR, exist_ok=True)
        self._build()
        self.after(50, self._refresh_list)

    def _build(self):
        outer = ctk.CTkFrame(self, fg_color=T.COLORS['surface'])
        outer.pack(fill='both', expand=True, padx=20, pady=12)

        # Top toolbar
        top = ctk.CTkFrame(outer, fg_color=T.COLORS['surface_c_low'],
                            corner_radius=T.RADIUS['md'])
        top.pack(fill='x', pady=(0, 12))

        bar = ctk.CTkFrame(top, fg_color='transparent')
        bar.pack(fill='x', padx=14, pady=12)

        DiskPicker(bar, on_select=lambda d: setattr(self, '_disk', d)).pack(side='left',
                                                                                fill='x',
                                                                                expand=True)

        ctk.CTkButton(bar, text='💾  Crear imagen…',
                      width=170, height=34,
                      fg_color=T.COLORS['primary_container'],
                      hover_color=T.COLORS['primary'],
                      text_color=T.COLORS['on_primary_container'],
                      font=T.TYPE['body_bold'],
                      command=self._create_image).pack(side='right', padx=(8, 0))

        # Library card
        lib = ctk.CTkFrame(outer, fg_color=T.COLORS['surface_c_low'],
                            corner_radius=T.RADIUS['md'])
        lib.pack(fill='both', expand=True)

        hdr = ctk.CTkFrame(lib, fg_color='transparent')
        hdr.pack(fill='x', padx=14, pady=(12, 4))
        ctk.CTkLabel(hdr, text=f'📁  Biblioteca de imágenes',
                     font=T.TYPE['title'],
                     text_color=T.COLORS['on_surface']).pack(side='left')
        ctk.CTkLabel(hdr, text=self.LIBRARY_DIR,
                     font=T.TYPE['mono_sm'],
                     text_color=T.COLORS['on_surface_var']).pack(side='left', padx=10)
        ctk.CTkButton(hdr, text='↻', width=32, height=28,
                      fg_color=T.COLORS['surface_c'],
                      hover_color=T.COLORS['surface_c_high'],
                      text_color=T.COLORS['on_surface'],
                      command=self._refresh_list).pack(side='right')

        self._list_frame = ctk.CTkScrollableFrame(lib, fg_color=T.COLORS['surface_c_lowest'],
                                                     corner_radius=0)
        self._list_frame.pack(fill='both', expand=True, padx=8, pady=(8, 12))

    def _refresh_list(self):
        for w in self._list_frame.winfo_children():
            w.destroy()
        try:
            entries = []
            for name in os.listdir(self.LIBRARY_DIR):
                full = os.path.join(self.LIBRARY_DIR, name)
                if os.path.isfile(full) and name.lower().endswith(('.img', '.dd')):
                    st = os.stat(full)
                    entries.append((name, full, st.st_size, st.st_mtime))
        except OSError:
            entries = []
        if not entries:
            ctk.CTkLabel(self._list_frame,
                         text=('Sin imágenes guardadas todavía.\n\n'
                               'Selecciona un disco arriba y pulsa «Crear imagen»\n'
                               f'para guardar un .img bit-a-bit en {self.LIBRARY_DIR}.'),
                         font=T.TYPE['body'],
                         text_color=T.COLORS['on_surface_var'],
                         justify='center').pack(pady=40)
            return
        entries.sort(key=lambda e: e[3], reverse=True)
        for name, full, size, mtime in entries:
            self._render_card(name, full, size, mtime)

    def _render_card(self, name, full, size, mtime):
        card = ctk.CTkFrame(self._list_frame, fg_color=T.COLORS['surface_c'],
                              corner_radius=T.RADIUS['md'])
        card.pack(fill='x', padx=4, pady=4)

        info = ctk.CTkFrame(card, fg_color='transparent')
        info.pack(side='left', fill='x', expand=True, padx=14, pady=12)

        ctk.CTkLabel(info, text=f'💾  {name}',
                     font=T.TYPE['subtitle'],
                     text_color=T.COLORS['on_surface'],
                     anchor='w').pack(anchor='w')
        ctk.CTkLabel(info,
                     text=(f'{_fmt_size(size)}  ·  '
                           f'{time.strftime("%Y-%m-%d %H:%M", time.localtime(mtime))}  ·  '
                           f'{full}'),
                     font=T.TYPE['caption'],
                     text_color=T.COLORS['on_surface_var'],
                     anchor='w').pack(anchor='w')

        actions = ctk.CTkFrame(card, fg_color='transparent')
        actions.pack(side='right', padx=8, pady=8)
        ctk.CTkButton(actions, text='Restaurar…', width=110, height=30,
                      fg_color=T.COLORS['error_container'],
                      hover_color=T.COLORS['error'],
                      text_color=T.COLORS['on_error_container'],
                      font=T.TYPE['body'],
                      command=lambda p=full: self._restore_image(p)).pack(side='left', padx=2)
        ctk.CTkButton(actions, text='Eliminar', width=90, height=30,
                      fg_color=T.COLORS['surface_c_high'],
                      hover_color=T.COLORS['outline_var'],
                      text_color=T.COLORS['on_surface'],
                      font=T.TYPE['body'],
                      command=lambda p=full, n=name: self._delete(p, n)).pack(side='left', padx=2)

    # --- create / restore ---
    def _create_image(self):
        if not self._disk:
            self._ops.toast('Selecciona un disco primero.', kind='info')
            return
        # Default filename
        idx = self._disk['index']
        ts = time.strftime('%Y%m%d_%H%M%S')
        default = f'disk{idx}_{ts}.img'
        path = filedialog.asksaveasfilename(defaultextension='.img',
                                              initialdir=self.LIBRARY_DIR,
                                              initialfile=default,
                                              filetypes=[('Disk Image', '*.img'),
                                                          ('Raw', '*.dd')])
        if not path:
            return

        op_id = self._ops.start(f'Imagen Disco {idx} → {os.path.basename(path)}',
                                  kind='image')
        cancel = threading.Event()

        def _on_cancel():
            cancel.set()

        # Re-register with cancel callback
        self._ops.update(op_id, message='Iniciando…')
        self._ops._ops[op_id].on_cancel = _on_cancel  # type: ignore

        def _w():
            t0 = time.time()
            try:
                disk_size = int(self._disk.get('size', 0) or 0)
                with open(f'\\\\.\\PhysicalDrive{idx}', 'rb') as src, open(path, 'wb') as dst:
                    chunk = 4 * 1024 * 1024  # 4MB
                    copied = 0
                    last_update = 0
                    while True:
                        if cancel.is_set():
                            break
                        data = src.read(chunk)
                        if not data:
                            break
                        dst.write(data)
                        copied += len(data)
                        now = time.time()
                        if now - last_update >= 0.5:
                            pct = copied / disk_size if disk_size else 0
                            speed = copied / max(0.001, now - t0)
                            eta = (disk_size - copied) / speed if speed and disk_size else 0
                            self._ops.update(op_id, progress=pct,
                                              message=f'{_fmt_size(copied)} · {_fmt_size(int(speed))}/s',
                                              eta=eta)
                            last_update = now
                if cancel.is_set():
                    self._ops.finish(op_id, status='cancelled', message='Cancelado')
                    self._history.append('image', idx, 'cancelled',
                                            time.time() - t0,
                                            f'{_fmt_size(copied)} de {_fmt_size(disk_size)}',
                                            path)
                else:
                    self._ops.finish(op_id, status='done',
                                      message=f'{_fmt_size(copied)} guardados')
                    self._history.append('image', idx, 'done',
                                            time.time() - t0,
                                            f'{_fmt_size(copied)} guardados', path)
                    self.after(0, self._refresh_list)
            except Exception as e:
                self._ops.finish(op_id, status='error', message=str(e)[:140])
                self._history.append('image', idx, 'error',
                                        time.time() - t0, str(e)[:140], path)

        threading.Thread(target=_w, daemon=True).start()

    def _restore_image(self, path: str):
        from disks_view import ConfirmInline
        if not self._disk:
            self._ops.toast('Selecciona el disco destino arriba.', kind='info')
            return
        if self._disk['index'] == 0:
            self._ops.toast('No se permite restaurar al Disco 0 (sistema).',
                              kind='info')
            return
        img_size = os.path.getsize(path)
        disk_size = int(self._disk.get('size', 0) or 0)
        if img_size > disk_size:
            self._ops.toast(
                f'La imagen ({_fmt_size(img_size)}) supera el disco ({_fmt_size(disk_size)}).',
                kind='info')
            return

        idx = self._disk['index']
        ConfirmInline(self,
                       icon='⚠',
                       title='Restaurar imagen',
                       message=(f'Sobrescribirá COMPLETAMENTE el Disco {idx} '
                                f'({_fmt_size(disk_size)}) con la imagen '
                                f'{os.path.basename(path)} ({_fmt_size(img_size)}). '
                                f'Esta acción NO se puede deshacer.'),
                       confirm_label='Restaurar',
                       confirm_color=T.COLORS['error'],
                       typed_phrase=f'RESTAURAR-{idx}',
                       on_confirm=lambda: self._do_restore(path, idx, disk_size))

    def _do_restore(self, path, idx, disk_size):
        op_id = self._ops.start(f'Restaurar imagen → Disco {idx}', kind='image')
        cancel = threading.Event()
        self._ops._ops[op_id].on_cancel = cancel.set  # type: ignore

        def _w():
            t0 = time.time()
            try:
                with open(path, 'rb') as src, open(f'\\\\.\\PhysicalDrive{idx}', 'wb') as dst:
                    chunk = 4 * 1024 * 1024
                    copied = 0
                    last = 0
                    img_size = os.path.getsize(path)
                    while not cancel.is_set():
                        data = src.read(chunk)
                        if not data:
                            break
                        dst.write(data)
                        copied += len(data)
                        now = time.time()
                        if now - last >= 0.5:
                            pct = copied / img_size if img_size else 0
                            speed = copied / max(0.001, now - t0)
                            eta = (img_size - copied) / speed if speed and img_size else 0
                            self._ops.update(op_id, progress=pct,
                                              message=f'{_fmt_size(copied)} · {_fmt_size(int(speed))}/s',
                                              eta=eta)
                            last = now
                status = 'cancelled' if cancel.is_set() else 'done'
                msg = 'Cancelado' if cancel.is_set() else f'Restaurados {_fmt_size(copied)}'
                self._ops.finish(op_id, status=status, message=msg)
                self._history.append('restore', idx, status,
                                       time.time() - t0, msg, path)
            except Exception as e:
                self._ops.finish(op_id, status='error', message=str(e)[:140])
                self._history.append('restore', idx, 'error',
                                       time.time() - t0, str(e)[:140], path)

        threading.Thread(target=_w, daemon=True).start()

    def _delete(self, path, name):
        from disks_view import ConfirmInline
        ConfirmInline(self,
                       icon='🗑',
                       title='Eliminar imagen',
                       message=f'Eliminará permanentemente «{name}» del disco.',
                       confirm_label='Eliminar',
                       confirm_color=T.COLORS['error'],
                       on_confirm=lambda: self._do_delete(path))

    def _do_delete(self, path):
        try:
            os.remove(path)
            self._ops.toast('Imagen eliminada', kind='info')
        except OSError as e:
            self._ops.toast(f'No se pudo eliminar: {e}', kind='info')
        self._refresh_list()


# =============================================================
#   Tab 4 — History
# =============================================================

class HistoryView(ctk.CTkFrame):
    KIND_LABELS = {'carve':   ('🔬', T.COLORS['primary'], 'Recuperación'),
                    'image':   ('💾', T.COLORS['tertiary'], 'Imagen'),
                    'restore': ('🖼', T.COLORS['warning'], 'Restauración'),
                    'recover': ('💾', T.COLORS['success'], 'Archivos recuperados')}

    def __init__(self, parent, ops, settings, history: ForensicHistory):
        super().__init__(parent, fg_color=T.COLORS['surface'])
        self._ops = ops
        self._settings = settings
        self._history = history
        self._build()
        self.after(50, self._refresh)

    def _build(self):
        outer = ctk.CTkFrame(self, fg_color=T.COLORS['surface'])
        outer.pack(fill='both', expand=True, padx=20, pady=12)

        hdr = ctk.CTkFrame(outer, fg_color=T.COLORS['surface_c_low'],
                            corner_radius=T.RADIUS['md'])
        hdr.pack(fill='x', pady=(0, 12))
        bar = ctk.CTkFrame(hdr, fg_color='transparent')
        bar.pack(fill='x', padx=14, pady=12)
        ctk.CTkLabel(bar, text='📜  Historial de operaciones forenses',
                     font=T.TYPE['title'],
                     text_color=T.COLORS['on_surface']).pack(side='left')
        ctk.CTkButton(bar, text='↻', width=32, height=28,
                      fg_color=T.COLORS['surface_c'],
                      hover_color=T.COLORS['surface_c_high'],
                      text_color=T.COLORS['on_surface'],
                      command=self._refresh).pack(side='right', padx=2)
        ctk.CTkButton(bar, text='Limpiar historial',
                      width=140, height=28,
                      fg_color=T.COLORS['surface_c'],
                      hover_color=T.COLORS['error_container'],
                      text_color=T.COLORS['on_surface'],
                      font=T.TYPE['caption'],
                      command=self._confirm_clear).pack(side='right', padx=2)

        self._list = ctk.CTkScrollableFrame(outer,
                                              fg_color=T.COLORS['surface_c_lowest'],
                                              corner_radius=T.RADIUS['md'])
        self._list.pack(fill='both', expand=True)

    def _confirm_clear(self):
        from disks_view import ConfirmInline
        ConfirmInline(self,
                       icon='🗑',
                       title='Limpiar historial',
                       message='Eliminará TODOS los registros del historial forense.',
                       confirm_label='Limpiar',
                       confirm_color=T.COLORS['warning'],
                       on_confirm=self._do_clear)

    def _do_clear(self):
        self._history.clear()
        self._refresh()

    def _refresh(self):
        for w in self._list.winfo_children():
            w.destroy()
        entries = self._history.list()
        if not entries:
            ctk.CTkLabel(self._list,
                         text=('Aún no hay operaciones registradas.\n\n'
                               'Cualquier escaneo de recuperación, imagen creada '
                               'o restauración aparecerá aquí.'),
                         font=T.TYPE['body'],
                         text_color=T.COLORS['on_surface_var'],
                         justify='center').pack(pady=40)
            return
        for e in entries[:200]:
            self._render_entry(e)

    def _render_entry(self, e: dict):
        kind = e.get('kind', '?')
        icon, color, label = self.KIND_LABELS.get(kind, ('?', T.COLORS['on_surface_var'], kind))
        status = e.get('status', '?')
        status_color = {'done': T.COLORS['success'],
                          'error': T.COLORS['error'],
                          'cancelled': T.COLORS['warning']}.get(status, T.COLORS['on_surface_var'])
        status_text = {'done': '✓ OK', 'error': '✗ Error',
                         'cancelled': '⊘ Cancelado'}.get(status, status)

        card = ctk.CTkFrame(self._list, fg_color=T.COLORS['surface_c_low'],
                              corner_radius=T.RADIUS['md'])
        card.pack(fill='x', padx=4, pady=3)

        top = ctk.CTkFrame(card, fg_color='transparent')
        top.pack(fill='x', padx=14, pady=(10, 2))

        ctk.CTkLabel(top, text=icon, font=(T.FONT_FAMILY, 18),
                     text_color=color, width=30).pack(side='left')
        ctk.CTkLabel(top, text=label, font=T.TYPE['body_bold'],
                     text_color=T.COLORS['on_surface']).pack(side='left', padx=4)
        ctk.CTkLabel(top, text=f'  ·  Disco {e.get("disk", "?")}',
                     font=T.TYPE['caption'],
                     text_color=T.COLORS['on_surface_var']).pack(side='left')
        ctk.CTkLabel(top, text=status_text, font=T.TYPE['caption'],
                     fg_color=T.COLORS['surface_c_high'],
                     text_color=status_color,
                     corner_radius=T.RADIUS['full'],
                     padx=10, pady=2).pack(side='right')

        meta = ctk.CTkFrame(card, fg_color='transparent')
        meta.pack(fill='x', padx=14, pady=(0, 10))
        ts = time.strftime('%Y-%m-%d %H:%M:%S', time.localtime(e.get('ts', 0)))
        ctk.CTkLabel(meta,
                     text=(f'{ts}  ·  '
                           f'duración {_fmt_duration(e.get("duration_s", 0))}  ·  '
                           f'{e.get("summary", "")}'),
                     font=T.TYPE['mono_sm'],
                     text_color=T.COLORS['on_surface_var'],
                     anchor='w').pack(anchor='w')
        if e.get('output_path'):
            ctk.CTkLabel(meta, text=f'→ {e["output_path"]}',
                         font=T.TYPE['mono_sm'],
                         text_color=T.COLORS['outline'],
                         anchor='w').pack(anchor='w')


# =============================================================
#   Top-level section view (4 tabs)
# =============================================================

class ForensicsSectionView(ctk.CTkFrame):
    TABS = [
        ('recover',  '🔬  Recuperar archivos'),
        ('hex',      '🔍  Inspector Hex'),
        ('images',   '💾  Imágenes de disco'),
        ('history',  '📜  Historial'),
    ]

    def __init__(self, parent, ops, settings):
        super().__init__(parent, fg_color=T.COLORS['surface'], corner_radius=0)
        self._ops = ops
        self._settings = settings
        self._history = ForensicHistory()
        self._tabs: dict = {}
        self._tab_buttons: dict = {}
        self._current = None
        self._build()
        self._show_tab('recover')

    def _build(self):
        # Tab bar
        bar = ctk.CTkFrame(self, fg_color=T.COLORS['surface_c_low'],
                            corner_radius=0, height=52)
        bar.pack(fill='x')
        bar.pack_propagate(False)

        for key, label in self.TABS:
            btn = ctk.CTkButton(bar, text=label,
                                  height=36,
                                  fg_color='transparent',
                                  hover_color=T.COLORS['surface_c_high'],
                                  text_color=T.COLORS['on_surface_var'],
                                  font=T.TYPE['body_bold'],
                                  corner_radius=T.RADIUS['md'],
                                  command=lambda k=key: self._show_tab(k))
            btn.pack(side='left', padx=4, pady=8)
            self._tab_buttons[key] = btn

        # Body container
        self._body = ctk.CTkFrame(self, fg_color=T.COLORS['surface'],
                                    corner_radius=0)
        self._body.pack(fill='both', expand=True)

        # Build all tabs upfront — state survives navigation
        self._tabs['recover'] = RecoveryView(self._body, self._ops, self._settings, self._history)
        self._tabs['hex'] = HexView(self._body, self._ops, self._settings)
        self._tabs['images'] = ImagesView(self._body, self._ops, self._settings, self._history)
        self._tabs['history'] = HistoryView(self._body, self._ops, self._settings, self._history)

    def _show_tab(self, key):
        if key not in self._tabs:
            return
        for k, v in self._tabs.items():
            v.pack_forget()
        self._tabs[key].pack(fill='both', expand=True)

        for k, btn in self._tab_buttons.items():
            if k == key:
                btn.configure(fg_color=T.COLORS['secondary_container'],
                              text_color=T.COLORS['on_secondary_container'])
            else:
                btn.configure(fg_color='transparent',
                              text_color=T.COLORS['on_surface_var'])
        self._current = key
        # Notify history tab so it auto-refreshes when shown
        if key == 'history':
            self._tabs['history']._refresh()
