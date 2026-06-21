"""
Disks section — master-detail view (Phase 2).

Layout:
    ┌─────────────────────────────────────────────────────────┐
    │ DiskList (left, 300px)  │ Inspector (right, expand)     │
    │ ─────────               │ ──────                        │
    │ 🔍 [filter]              │ [📀 disk header card]         │
    │                         │                               │
    │ ▷ Disco 0               │ [Resumen][Particiones]        │
    │   Samsung NVMe 2TB      │ [S.M.A.R.T.][Estadísticas]    │
    │   ✓ Bueno               │                               │
    │ ▷ Disco 1               │  [tab body]                   │
    │   WD Red 4TB            │                               │
    │ …                       │                               │
    │ [↻ Refrescar]            │                               │
    └─────────────────────────────────────────────────────────┘

Wired actions: format partition, delete partition, initialize disk,
factory reset (clean), clear read-only. Other actions stubbed with a
toast indicating the phase that will migrate them.
"""
from __future__ import annotations

import customtkinter as ctk
import tkinter as tk
from tkinter import ttk
import threading
import time
from typing import Optional, Callable

import theme as T
from core.errors import humanize_error
from core.format import fmt_size as _fmt_size


# =============================================================
#   Async data loader (cancellable)
# =============================================================

class DiskDataLoader:
    """Wrapper that runs DiskSystem calls in background threads.
    A monotonic token is used so a stale fetch's callback is dropped if
    the user clicked another disk before this one completed.
    """

    def __init__(self, sys_tool, root_widget):
        self._sys = sys_tool
        self._root = root_widget
        self._token = 0

    def _ui(self, fn, *args):
        try:
            self._root.after(0, lambda: fn(*args))
        except Exception:
            pass

    def fetch_disks(self, on_done: Callable[[list], None]):
        token = self._next()
        def _work():
            try:
                disks = self._sys.get_physical_disks() or []
            except Exception:
                disks = []
            if token == self._token:
                self._ui(on_done, disks)
        threading.Thread(target=_work, daemon=True).start()

    def fetch_disk_detail(self, disk_index: int,
                          on_health: Callable[[dict], None],
                          on_partitions: Callable[[list], None],
                          on_volumes: Callable[[list], None] = None):
        token = self._next()
        def _work():
            # Health (slow — multiple PowerShell calls + WMI)
            try:
                health = self._sys.get_disk_health_details(disk_index) or {}
            except Exception:
                health = {}
            if token == self._token:
                self._ui(on_health, health)
            # Partitions (faster)
            try:
                partitions = self._sys.get_partitions(disk_index) or []
            except Exception:
                partitions = []
            if token == self._token:
                self._ui(on_partitions, partitions)
            # Volumes (label, fs)
            if on_volumes is not None:
                try:
                    vols = self._sys.get_volumes_info(disk_index) or []
                except Exception:
                    vols = []
                if token == self._token:
                    self._ui(on_volumes, vols)
        threading.Thread(target=_work, daemon=True).start()

    def _next(self):
        self._token += 1
        return self._token


# =============================================================
#   Helpers
# =============================================================

def _health_color(status: str) -> tuple[str, str]:
    """Return (bg_color, text_color) for a health status string."""
    s = (status or '').lower()
    if any(k in s for k in ('healthy', 'ok', 'bueno')):
        return T.COLORS['success'], T.COLORS['surface_dim']
    if any(k in s for k in ('warning', 'atencion', 'atención', 'caution')):
        return T.COLORS['warning'], T.COLORS['surface_dim']
    if any(k in s for k in ('unhealthy', 'critical', 'critico', 'crítico', 'fail')):
        return T.COLORS['error'], T.COLORS['on_error']
    return T.COLORS['outline'], T.COLORS['on_surface']


def _health_label(status: str) -> str:
    s = (status or '').lower()
    if any(k in s for k in ('healthy', 'ok', 'bueno')):    return 'Bueno'
    if any(k in s for k in ('warning', 'atencion', 'atención')): return 'Atención'
    if any(k in s for k in ('unhealthy', 'critical', 'fail')):   return 'Crítico'
    return status or '—'


def _partition_color(p_type: str, selected: bool = False) -> str:
    """Pick a color for a partition slice based on its declared type."""
    t = (p_type or '').lower()
    if selected:
        return T.COLORS['primary']
    if 'efi' in t:                return T.COLORS['tertiary']
    if 'reserved' in t:           return T.COLORS['outline_var']
    if 'recovery' in t:           return T.COLORS['secondary_container']
    if 'system' in t:             return T.COLORS['secondary']
    return T.COLORS['primary_container']  # generic data


# =============================================================
#   DiskCard (left list item)
# =============================================================

class DiskCard(ctk.CTkFrame):
    def __init__(self, parent, disk: dict, on_click: Callable, on_context: Callable):
        super().__init__(parent, fg_color=T.COLORS['surface_c_low'],
                         corner_radius=T.RADIUS['md'], height=92)
        self.pack_propagate(False)
        self.disk = disk
        self._on_click = on_click
        self._on_context = on_context
        self._selected = False
        self._build()
        self._wire_events()

    def _build(self):
        # Top row: model + size
        top = ctk.CTkFrame(self, fg_color='transparent')
        top.pack(fill='x', padx=12, pady=(10, 2))

        idx = self.disk.get('index', '?')
        model = self.disk.get('model') or 'Desconocido'
        if len(model) > 28:
            model = model[:26] + '…'

        self._title_lbl = ctk.CTkLabel(top, text=f'Disco {idx}  ·  {model}',
                                         font=T.TYPE['subtitle'],
                                         text_color=T.COLORS['on_surface'],
                                         anchor='w')
        self._title_lbl.pack(side='left', fill='x', expand=True)

        # Middle row: bus, type, size
        mid = ctk.CTkFrame(self, fg_color='transparent')
        mid.pack(fill='x', padx=12, pady=2)
        bus = self.disk.get('bus') or '—'
        media = self.disk.get('type') or '—'
        size = _fmt_size(self.disk.get('size'))
        self._meta_lbl = ctk.CTkLabel(mid,
                                       text=f'{bus} · {media} · {size}',
                                       font=T.TYPE['caption'],
                                       text_color=T.COLORS['on_surface_var'],
                                       anchor='w')
        self._meta_lbl.pack(side='left')

        # Bottom row: health badge
        bot = ctk.CTkFrame(self, fg_color='transparent')
        bot.pack(fill='x', padx=12, pady=(2, 10))
        bg, fg = _health_color(self.disk.get('health', ''))
        self._badge = ctk.CTkLabel(bot,
                                    text=_health_label(self.disk.get('health', '')),
                                    font=T.TYPE['caption'],
                                    fg_color=bg,
                                    text_color=fg,
                                    corner_radius=T.RADIUS['full'],
                                    padx=10, pady=2)
        self._badge.pack(side='left')

        style_lbl = self.disk.get('style') or '—'
        ctk.CTkLabel(bot, text=style_lbl,
                     font=T.TYPE['caption'],
                     text_color=T.COLORS['on_surface_var']).pack(side='right')

    def _wire_events(self):
        # All children should propagate clicks to the card
        widgets = [self, self._title_lbl, self._meta_lbl, self._badge]
        for w in widgets:
            w.bind('<Button-1>', lambda e: self._on_click(self.disk))
            w.bind('<Button-3>', lambda e: self._on_context(self.disk, e))
            w.bind('<Enter>', self._on_enter, add='+')
            w.bind('<Leave>', self._on_leave, add='+')

    def set_selected(self, selected: bool):
        self._selected = selected
        if selected:
            self.configure(fg_color=T.COLORS['secondary_container'])
            self._title_lbl.configure(text_color=T.COLORS['on_secondary_container'])
        else:
            self.configure(fg_color=T.COLORS['surface_c_low'])
            self._title_lbl.configure(text_color=T.COLORS['on_surface'])

    def _on_enter(self, _e):
        if not self._selected:
            self.configure(fg_color=T.COLORS['surface_c'])

    def _on_leave(self, _e):
        if not self._selected:
            self.configure(fg_color=T.COLORS['surface_c_low'])


# =============================================================
#   DiskList (left panel)
# =============================================================

class DiskList(ctk.CTkFrame):
    def __init__(self, parent, on_select: Callable, on_context: Callable,
                 on_refresh: Callable):
        super().__init__(parent, fg_color=T.COLORS['surface_dim'],
                         corner_radius=0, width=300)
        self.pack_propagate(False)
        self._on_select = on_select
        self._on_context = on_context
        self._on_refresh = on_refresh
        self._cards: dict = {}  # index -> DiskCard
        self._all_disks: list = []
        self._selected_index = None
        self._build()

    def _build(self):
        # Header
        hdr = ctk.CTkFrame(self, fg_color='transparent')
        hdr.pack(fill='x', padx=14, pady=(14, 6))
        ctk.CTkLabel(hdr, text='Unidades', font=T.TYPE['title'],
                     text_color=T.COLORS['on_surface']).pack(side='left')
        self._count_lbl = ctk.CTkLabel(hdr, text='—',
                                         font=T.TYPE['caption'],
                                         text_color=T.COLORS['on_surface_var'])
        self._count_lbl.pack(side='right')

        # Search
        search_wrap = ctk.CTkFrame(self, fg_color='transparent')
        search_wrap.pack(fill='x', padx=14, pady=(0, 8))
        self._search_var = ctk.StringVar()
        ent = ctk.CTkEntry(search_wrap, textvariable=self._search_var,
                            height=32, font=T.TYPE['body'],
                            fg_color=T.COLORS['surface_c_low'],
                            border_color=T.COLORS['outline_var'],
                            text_color=T.COLORS['on_surface'],
                            placeholder_text='🔍 Filtrar por modelo…')
        ent.pack(fill='x')
        self._search_var.trace_add('write', lambda *_: self._apply_filter())

        # Scrollable list
        self._scroll = ctk.CTkScrollableFrame(self, fg_color='transparent',
                                                corner_radius=0)
        self._scroll.pack(fill='both', expand=True, padx=8, pady=(0, 6))

        # Footer
        foot = ctk.CTkFrame(self, fg_color='transparent', height=44)
        foot.pack(fill='x', padx=14, pady=(0, 10))
        foot.pack_propagate(False)
        self._refresh_btn = ctk.CTkButton(foot, text='↻  Refrescar',
                                            height=32,
                                            fg_color=T.COLORS['surface_c'],
                                            hover_color=T.COLORS['surface_c_high'],
                                            text_color=T.COLORS['on_surface'],
                                            font=T.TYPE['body'],
                                            command=self._on_refresh)
        self._refresh_btn.pack(fill='x')

    def populate(self, disks: list[dict]):
        # Clear
        for c in self._cards.values():
            c.destroy()
        self._cards.clear()
        self._all_disks = list(disks)
        self._count_lbl.configure(text=f'{len(disks)}')
        self._render()

    def _render(self):
        # Apply filter
        q = (self._search_var.get() or '').lower().strip()
        for c in list(self._cards.values()):
            c.destroy()
        self._cards.clear()
        for d in self._all_disks:
            if q and q not in (d.get('model') or '').lower():
                continue
            card = DiskCard(self._scroll, d,
                              on_click=self._handle_click,
                              on_context=self._handle_context)
            card.pack(fill='x', padx=4, pady=4)
            self._cards[d['index']] = card
        # Restore selection
        if self._selected_index in self._cards:
            self._cards[self._selected_index].set_selected(True)

    def _apply_filter(self):
        self._render()

    def _handle_click(self, disk):
        self.select_index(disk['index'])
        self._on_select(disk)

    def _handle_context(self, disk, event):
        self.select_index(disk['index'])
        self._on_context(disk, event)

    def select_index(self, index):
        if self._selected_index in self._cards:
            self._cards[self._selected_index].set_selected(False)
        self._selected_index = index
        if index in self._cards:
            self._cards[index].set_selected(True)


# =============================================================
#   Inspector — small components (used inside tabs)
# =============================================================

class MetricChip(ctk.CTkFrame):
    """Displays a single key metric with icon + value + label."""

    def __init__(self, parent, icon, label, color=None):
        super().__init__(parent, fg_color=T.COLORS['surface_c_low'],
                         corner_radius=T.RADIUS['md'])
        self._color = color or T.COLORS['primary']
        self._build(icon, label)

    def _build(self, icon, label):
        ctk.CTkLabel(self, text=icon, font=(T.FONT_FAMILY, 22),
                     text_color=self._color).pack(padx=18, pady=(12, 0))
        self._value_lbl = ctk.CTkLabel(self, text='—',
                                         font=T.TYPE['title'],
                                         text_color=T.COLORS['on_surface'])
        self._value_lbl.pack()
        ctk.CTkLabel(self, text=label, font=T.TYPE['caption'],
                     text_color=T.COLORS['on_surface_var']).pack(pady=(0, 12))

    def set(self, value: str):
        self._value_lbl.configure(text=value)


class HealthStrip(ctk.CTkFrame):
    """Row of MetricChips: temp, wear, hours, status."""

    def __init__(self, parent):
        super().__init__(parent, fg_color='transparent')
        self.grid_columnconfigure((0, 1, 2, 3), weight=1, uniform='m')
        self._build()

    def _build(self):
        self._temp = MetricChip(self, '🌡', 'Temperatura', color=T.COLORS['tertiary'])
        self._wear = MetricChip(self, '⚙', 'Desgaste', color=T.COLORS['warning'])
        self._hours = MetricChip(self, '⏱', 'Horas encendido', color=T.COLORS['info'])
        self._status = MetricChip(self, '❤', 'Estado', color=T.COLORS['success'])
        self._temp.grid(row=0, column=0, sticky='nsew', padx=(0, 8))
        self._wear.grid(row=0, column=1, sticky='nsew', padx=8)
        self._hours.grid(row=0, column=2, sticky='nsew', padx=8)
        self._status.grid(row=0, column=3, sticky='nsew', padx=(8, 0))

    def set(self, health: dict):
        self._temp.set(health.get('Temperature', '—'))
        self._wear.set(health.get('Wear', '—'))
        poh = health.get('PowerOnHours')
        self._hours.set(f'{poh}h' if poh else '—')
        self._status.set(_health_label(health.get('Status', '')))


# =============================================================
#   PartitionViz (proportional bar with click selection)
# =============================================================

class PartitionViz(tk.Canvas):
    HEIGHT = 56

    def __init__(self, parent, on_select: Callable[[dict], None]):
        super().__init__(parent,
                         height=self.HEIGHT,
                         bg=T.COLORS['surface_dim'],
                         highlightthickness=0,
                         bd=0)
        self._partitions: list[dict] = []
        self._disk_size: int = 0
        self._on_select = on_select
        self._selected_num: Optional[int] = None
        self._slice_rects: list[tuple[int, int, int, dict]] = []  # (x0, x1, rect_id, partition)
        self.bind('<Configure>', lambda e: self._draw())
        self.bind('<Button-1>', self._on_click)

    def set(self, partitions: list[dict], disk_size: int):
        self._partitions = list(partitions)
        self._disk_size = max(1, int(disk_size or 1))
        self._draw()

    def select(self, partition_num):
        self._selected_num = partition_num
        self._draw()

    def _draw(self):
        self.delete('all')
        self._slice_rects.clear()
        if not self._partitions:
            self.create_rectangle(0, 0, self.winfo_width(), self.HEIGHT,
                                   fill=T.COLORS['surface_c_low'], outline='')
            self.create_text(self.winfo_width() // 2, self.HEIGHT // 2,
                              text='Sin particiones detectadas',
                              fill=T.COLORS['on_surface_var'],
                              font=T.TYPE['body'])
            return
        w = max(1, self.winfo_width())
        # Sort by offset
        parts = sorted(self._partitions, key=lambda p: p.get('offset', 0) or 0)
        # Free space at start / between / at end is computed as gaps in offset/size
        prev_end = 0
        slices = []
        for p in parts:
            start = int(p.get('offset', 0) or 0)
            size = int(p.get('size', 0) or 0)
            if start > prev_end:
                slices.append({'_free': True, 'offset': prev_end, 'size': start - prev_end})
            slices.append(p)
            prev_end = start + size
        if prev_end < self._disk_size:
            slices.append({'_free': True, 'offset': prev_end, 'size': self._disk_size - prev_end})

        x = 0
        for s in slices:
            sw = max(2, int(w * (s['size'] / self._disk_size)))
            x1 = min(w, x + sw)
            if s.get('_free'):
                color = T.COLORS['surface_c_low']
            else:
                selected = self._selected_num == s.get('number')
                color = _partition_color(s.get('type', ''), selected=selected)
            rid = self.create_rectangle(x + 1, 4, x1 - 1, self.HEIGHT - 4,
                                         fill=color, outline='', width=0)
            if not s.get('_free'):
                self._slice_rects.append((x, x1, rid, s))
                # Label inside if wide enough
                label_text = s.get('letter') or f'#{s.get("number", "")}'
                if sw > 60:
                    self.create_text((x + x1) // 2, self.HEIGHT // 2 - 6,
                                       text=label_text,
                                       fill=T.COLORS['on_primary_container'],
                                       font=T.TYPE['body_bold'])
                    self.create_text((x + x1) // 2, self.HEIGHT // 2 + 10,
                                       text=_fmt_size(s.get('size', 0)),
                                       fill=T.COLORS['on_primary_container'],
                                       font=T.TYPE['caption'])
            x = x1

    def _on_click(self, event):
        for x0, x1, _rid, part in self._slice_rects:
            if x0 <= event.x <= x1:
                self._selected_num = part.get('number')
                self._draw()
                self._on_select(part)
                return


# =============================================================
#   QuickActions row
# =============================================================

class QuickActionButton(ctk.CTkFrame):
    """Card-shaped button with icon, title, subtitle."""

    def __init__(self, parent, icon, title, subtitle, color, on_click,
                 enabled=True):
        super().__init__(parent, fg_color=T.COLORS['surface_c_low'],
                         corner_radius=T.RADIUS['md'])
        self._on_click = on_click
        self._enabled = enabled
        self._build(icon, title, subtitle, color)
        self._wire()

    def _build(self, icon, title, subtitle, color):
        body = ctk.CTkFrame(self, fg_color='transparent')
        body.pack(fill='both', expand=True, padx=14, pady=12)
        ctk.CTkLabel(body, text=icon, font=(T.FONT_FAMILY, 22),
                     text_color=color if self._enabled else T.COLORS['outline']).pack(anchor='w')
        ctk.CTkLabel(body, text=title, font=T.TYPE['subtitle'],
                     text_color=(T.COLORS['on_surface'] if self._enabled
                                 else T.COLORS['outline']),
                     anchor='w').pack(anchor='w', pady=(4, 0))
        ctk.CTkLabel(body, text=subtitle, font=T.TYPE['caption'],
                     text_color=T.COLORS['on_surface_var'],
                     anchor='w', wraplength=180, justify='left').pack(anchor='w')

    def _wire(self):
        if not self._enabled:
            return
        for child in [self] + list(self.winfo_children()):
            child.bind('<Button-1>', lambda e: self._on_click())
            child.bind('<Enter>', self._on_enter, add='+')
            child.bind('<Leave>', self._on_leave, add='+')
            for cc in child.winfo_children():
                cc.bind('<Button-1>', lambda e: self._on_click())
                cc.bind('<Enter>', self._on_enter, add='+')
                cc.bind('<Leave>', self._on_leave, add='+')

    def _on_enter(self, _e):
        if self._enabled:
            self.configure(fg_color=T.COLORS['surface_c'])

    def _on_leave(self, _e):
        if self._enabled:
            self.configure(fg_color=T.COLORS['surface_c_low'])


# =============================================================
#   PartitionTable
# =============================================================

class PartitionTable(ctk.CTkFrame):
    def __init__(self, parent, on_partition_action: Callable[[str, dict], None]):
        super().__init__(parent, fg_color='transparent')
        self._on_action = on_partition_action
        self._partitions: list[dict] = []
        self._volumes_map: dict = {}  # letter -> volume dict
        self._build()

    def _build(self):
        self._tree = ttk.Treeview(self,
                                    columns=('num', 'letter', 'fs', 'label',
                                              'type', 'size', 'used', 'free', 'pct'),
                                    show='headings',
                                    style='GRK.Treeview',
                                    height=12,
                                    selectmode='browse')
        for cid, label, w in [
            ('num',    '#',         40),
            ('letter', 'Letra',      60),
            ('fs',     'FS',         70),
            ('label',  'Etiqueta',  140),
            ('type',   'Tipo',      120),
            ('size',   'Tamaño',     90),
            ('used',   'Usado',      90),
            ('free',   'Libre',      90),
            ('pct',    '% usado',    80),
        ]:
            self._tree.heading(cid, text=label)
            self._tree.column(cid, width=w, anchor='w', stretch=False)

        vsb = ttk.Scrollbar(self, orient='vertical',
                              command=self._tree.yview, style='GRK.Vertical.TScrollbar')
        self._tree.configure(yscrollcommand=vsb.set)
        self._tree.pack(side='left', fill='both', expand=True)
        vsb.pack(side='right', fill='y')

        # Right click context
        self._tree.bind('<Button-3>', self._on_right_click)

    def set(self, partitions: list[dict], volumes: list[dict]):
        self._partitions = list(partitions)
        self._volumes_map = {v.get('letter', '').replace(':', ''): v for v in (volumes or [])}
        self._tree.delete(*self._tree.get_children())
        for p in sorted(self._partitions, key=lambda p: p.get('offset', 0) or 0):
            letter = p.get('letter') or ''
            if isinstance(letter, str) and letter:
                vol = self._volumes_map.get(letter.replace(':', ''), {})
            else:
                vol = {}
            size = int(p.get('size', 0) or 0)
            used = int(p.get('used', 0) or 0)
            free = int(p.get('free', 0) or 0)
            pct = (used / size * 100) if size > 0 else 0
            label = vol.get('label') or '—'
            fs = vol.get('fs') or '—'
            self._tree.insert('', 'end', iid=str(p.get('number', '')),
                                values=(
                                    p.get('number', ''),
                                    f'{letter}:' if letter else '—',
                                    fs,
                                    label,
                                    p.get('type') or '—',
                                    _fmt_size(size),
                                    _fmt_size(used) if letter else '—',
                                    _fmt_size(free) if letter else '—',
                                    f'{pct:.1f}%' if letter else '—',
                                ))

    def select_partition_num(self, num):
        try:
            self._tree.selection_set(str(num))
            self._tree.see(str(num))
        except Exception:
            pass

    def _on_right_click(self, event):
        iid = self._tree.identify_row(event.y)
        if not iid:
            return
        try:
            num = int(iid)
        except ValueError:
            return
        part = next((p for p in self._partitions if p.get('number') == num), None)
        if not part:
            return
        self._tree.selection_set(iid)
        # Build context menu
        menu = tk.Menu(self, tearoff=0,
                        bg=T.COLORS['surface_c_high'],
                        fg=T.COLORS['on_surface'],
                        activebackground=T.COLORS['primary_container'],
                        activeforeground=T.COLORS['on_primary_container'],
                        font=T.TYPE['body'])
        menu.add_command(label='🧹  Formatear partición…',
                          command=lambda: self._on_action('format', part))
        menu.add_command(label='🗑  Borrar partición…',
                          command=lambda: self._on_action('delete', part))
        menu.add_separator()
        menu.add_command(label='↔   Redimensionar  (encoger / extender)…',
                          command=lambda: self._on_action('resize', part))
        menu.add_command(label='🏷  Cambiar etiqueta  (Fase 6)', state='disabled')
        try:
            menu.tk_popup(event.x_root, event.y_root)
        finally:
            menu.grab_release()


# =============================================================
#   SmartTable
# =============================================================

class SmartTable(ctk.CTkFrame):
    def __init__(self, parent):
        super().__init__(parent, fg_color='transparent')
        self._build()

    def _build(self):
        self._tree = ttk.Treeview(self,
                                    columns=('id', 'name', 'current', 'worst', 'raw'),
                                    show='headings',
                                    style='GRK.Treeview',
                                    selectmode='browse')
        for cid, label, w in [
            ('id',      'ID',      50),
            ('name',    'Atributo',  280),
            ('current', 'Actual',  80),
            ('worst',   'Peor',    80),
            ('raw',     'Raw',     180),
        ]:
            self._tree.heading(cid, text=label)
            self._tree.column(cid, width=w, anchor='w', stretch=False)

        vsb = ttk.Scrollbar(self, orient='vertical',
                              command=self._tree.yview, style='GRK.Vertical.TScrollbar')
        self._tree.configure(yscrollcommand=vsb.set)
        self._tree.pack(side='left', fill='both', expand=True)
        vsb.pack(side='right', fill='y')

        self._tree.tag_configure('warn', foreground=T.COLORS['warning'])
        self._tree.tag_configure('crit', foreground=T.COLORS['error'])

    def set(self, smart_table: list[dict]):
        self._tree.delete(*self._tree.get_children())
        if not smart_table:
            return
        critical_ids = {5, 187, 188, 196, 197, 198}  # known critical attrs
        for row in smart_table:
            tags = ()
            if row.get('ID') in critical_ids and isinstance(row.get('Raw'), int) and row['Raw'] > 0:
                tags = ('crit',)
            self._tree.insert('', 'end',
                                values=(row.get('ID', '—'),
                                        row.get('Name', '—'),
                                        row.get('Current', '—'),
                                        row.get('Worst', '—'),
                                        row.get('Raw', '—')),
                                tags=tags)


# =============================================================
#   Sparkline + StatsPanel (live IOPS via psutil)
# =============================================================

class Sparkline(tk.Canvas):
    def __init__(self, parent, color, max_points=60, height=60):
        super().__init__(parent, height=height, bg=T.COLORS['surface_c_low'],
                         highlightthickness=0, bd=0)
        self._color = color
        self._max_points = max_points
        self._values: list[float] = []
        self.bind('<Configure>', lambda e: self._draw())

    def push(self, v: float):
        self._values.append(max(0.0, float(v)))
        if len(self._values) > self._max_points:
            self._values.pop(0)
        self._draw()

    def reset(self):
        self._values.clear()
        self._draw()

    def _draw(self):
        self.delete('all')
        w = max(1, self.winfo_width())
        h = max(1, self.winfo_height())
        if not self._values:
            return
        peak = max(self._values) or 1.0
        n = len(self._values)
        if n < 2:
            return
        step = w / (self._max_points - 1)
        coords = []
        for i, v in enumerate(self._values):
            x = i * step
            y = h - (v / peak) * (h - 8) - 4
            coords.extend((x, y))
        self.create_line(*coords, fill=self._color, width=2, smooth=True)
        # Fill under
        fill_coords = list(coords)
        fill_coords.extend([w, h, 0, h])
        self.create_polygon(*fill_coords, fill=self._color, stipple='gray25',
                              outline='')


class StatsPanel(ctk.CTkFrame):
    """Live IOPS via psutil. Sample 1Hz."""

    def __init__(self, parent):
        super().__init__(parent, fg_color='transparent')
        self._disk_index: Optional[int] = None
        self._last_counters = None
        self._build()
        self._tick()

    def _build(self):
        # Read MB/s
        rcard = ctk.CTkFrame(self, fg_color=T.COLORS['surface_c_low'],
                              corner_radius=T.RADIUS['md'])
        rcard.pack(fill='x', pady=(0, 8))
        rh = ctk.CTkFrame(rcard, fg_color='transparent')
        rh.pack(fill='x', padx=14, pady=(10, 0))
        ctk.CTkLabel(rh, text='⬇  Lectura', font=T.TYPE['subtitle'],
                     text_color=T.COLORS['on_surface']).pack(side='left')
        self._read_lbl = ctk.CTkLabel(rh, text='—', font=T.TYPE['title'],
                                        text_color=T.COLORS['info'])
        self._read_lbl.pack(side='right')
        self._read_spark = Sparkline(rcard, T.COLORS['info'], height=70)
        self._read_spark.pack(fill='x', padx=14, pady=(4, 12))

        # Write MB/s
        wcard = ctk.CTkFrame(self, fg_color=T.COLORS['surface_c_low'],
                              corner_radius=T.RADIUS['md'])
        wcard.pack(fill='x', pady=8)
        wh = ctk.CTkFrame(wcard, fg_color='transparent')
        wh.pack(fill='x', padx=14, pady=(10, 0))
        ctk.CTkLabel(wh, text='⬆  Escritura', font=T.TYPE['subtitle'],
                     text_color=T.COLORS['on_surface']).pack(side='left')
        self._write_lbl = ctk.CTkLabel(wh, text='—', font=T.TYPE['title'],
                                          text_color=T.COLORS['warning'])
        self._write_lbl.pack(side='right')
        self._write_spark = Sparkline(wcard, T.COLORS['warning'], height=70)
        self._write_spark.pack(fill='x', padx=14, pady=(4, 12))

        # Operations counters
        self._ops_lbl = ctk.CTkLabel(self,
                                       text='Sin datos de I/O — espera unos segundos…',
                                       font=T.TYPE['caption'],
                                       text_color=T.COLORS['on_surface_var'])
        self._ops_lbl.pack(anchor='w', padx=4, pady=(8, 0))

    def set_disk(self, disk_index: Optional[int]):
        self._disk_index = disk_index
        self._last_counters = None
        self._read_spark.reset()
        self._write_spark.reset()
        self._read_lbl.configure(text='—')
        self._write_lbl.configure(text='—')

    def _tick(self):
        try:
            import psutil
            if self._disk_index is not None:
                key = f'PhysicalDrive{self._disk_index}'
                counters = psutil.disk_io_counters(perdisk=True) or {}
                cur = counters.get(key)
                if cur and self._last_counters:
                    dt = max(0.1, time.time() - self._last_counters[1])
                    prev = self._last_counters[0]
                    rb = (cur.read_bytes - prev.read_bytes) / dt
                    wb = (cur.write_bytes - prev.write_bytes) / dt
                    self._read_spark.push(rb)
                    self._write_spark.push(wb)
                    self._read_lbl.configure(text=f'{rb / 1024 / 1024:.1f} MB/s')
                    self._write_lbl.configure(text=f'{wb / 1024 / 1024:.1f} MB/s')
                    self._ops_lbl.configure(
                        text=f'Lecturas: {cur.read_count:,}  ·  Escrituras: {cur.write_count:,}')
                if cur:
                    self._last_counters = (cur, time.time())
        except Exception:
            pass
        # Reschedule
        try:
            self.after(1000, self._tick)
        except Exception:
            pass


# =============================================================
#   ConfirmInline overlay (centered card over the inspector)
# =============================================================

class ConfirmInline(ctk.CTkFrame):
    """Modal-style confirmation card that overlays the inspector area.
    Supports optional typed-confirmation (user must retype an exact string).
    """

    def __init__(self, parent, *,
                 icon: str,
                 title: str,
                 message: str,
                 confirm_label: str = 'Confirmar',
                 confirm_color: Optional[str] = None,
                 typed_phrase: Optional[str] = None,
                 on_confirm: Optional[Callable] = None,
                 on_cancel: Optional[Callable] = None):
        super().__init__(parent, fg_color=T.COLORS['scrim'])
        self._on_confirm = on_confirm
        self._on_cancel = on_cancel
        self._typed_phrase = typed_phrase
        self._build(icon, title, message, confirm_label,
                    confirm_color or T.COLORS['error'])
        self.place(relx=0, rely=0, relwidth=1, relheight=1)
        self.lift()

    def _build(self, icon, title, message, confirm_label, confirm_color):
        # Card centered
        card = ctk.CTkFrame(self, fg_color=T.COLORS['surface_c_high'],
                              corner_radius=T.RADIUS['lg'])
        card.place(relx=0.5, rely=0.5, anchor='center')

        ctk.CTkLabel(card, text=icon, font=(T.FONT_FAMILY, 40),
                     text_color=confirm_color).pack(padx=60, pady=(28, 4))
        ctk.CTkLabel(card, text=title, font=T.TYPE['headline'],
                     text_color=T.COLORS['on_surface']).pack(pady=(0, 6))
        ctk.CTkLabel(card, text=message, font=T.TYPE['body'],
                     text_color=T.COLORS['on_surface_var'],
                     wraplength=480, justify='center').pack(padx=40, pady=(0, 14))

        if self._typed_phrase:
            ctk.CTkLabel(card,
                          text=f'Escribe «{self._typed_phrase}» para confirmar:',
                          font=T.TYPE['caption'],
                          text_color=T.COLORS['on_surface_var']).pack(pady=(4, 4))
            self._typed_var = ctk.StringVar()
            ent = ctk.CTkEntry(card, textvariable=self._typed_var,
                                width=320, height=34,
                                font=T.TYPE['mono'],
                                fg_color=T.COLORS['surface_c'],
                                border_color=T.COLORS['outline_var'],
                                text_color=T.COLORS['on_surface'])
            ent.pack(pady=(0, 14))
            ent.focus_set()
            self._typed_var.trace_add('write', lambda *_: self._refresh_button())
        else:
            self._typed_var = None

        btn_row = ctk.CTkFrame(card, fg_color='transparent')
        btn_row.pack(pady=(4, 24), padx=40)
        ctk.CTkButton(btn_row, text='Cancelar',
                      width=130, height=36,
                      fg_color=T.COLORS['surface_c'],
                      hover_color=T.COLORS['surface_c_high'],
                      text_color=T.COLORS['on_surface'],
                      font=T.TYPE['body'],
                      command=self._cancel).pack(side='left', padx=4)
        self._confirm_btn = ctk.CTkButton(btn_row, text=confirm_label,
                                            width=160, height=36,
                                            fg_color=confirm_color,
                                            hover_color=T.COLORS['error_container'],
                                            text_color=T.COLORS['surface_dim'],
                                            font=T.TYPE['body_bold'],
                                            command=self._confirm)
        self._confirm_btn.pack(side='left', padx=4)
        if self._typed_phrase:
            self._confirm_btn.configure(state='disabled')

        # ESC cancels
        self.bind_all('<Escape>', lambda e: self._cancel(), add='+')

    def _refresh_button(self):
        if not self._typed_var or not self._typed_phrase:
            return
        ok = self._typed_var.get().strip() == self._typed_phrase
        self._confirm_btn.configure(state='normal' if ok else 'disabled')

    def _confirm(self):
        if self._on_confirm:
            try:
                self._on_confirm()
            except Exception:
                pass
        self._dismiss()

    def _cancel(self):
        if self._on_cancel:
            try:
                self._on_cancel()
            except Exception:
                pass
        self._dismiss()

    def _dismiss(self):
        try:
            self.unbind_all('<Escape>')
        except Exception:
            pass
        self.destroy()


# =============================================================
#   Action dispatcher (wires actions to OperationManager)
# =============================================================

class DiskActions:
    """Bridges UI events to backend ops. Each action runs the backend call
    inside a worker thread and reports lifecycle to the OperationManager."""

    def __init__(self, sys_tool, ops, refresh_cb: Callable):
        self._sys = sys_tool
        self._ops = ops
        self._refresh_cb = refresh_cb

    # ---- partition-level ---
    def format_partition(self, disk: dict, partition: dict):
        letter = partition.get('letter')
        if not letter:
            self._ops.toast('La partición no tiene letra de unidad.', kind='info')
            return
        op_id = self._ops.start(f'Formatear {letter}: (Disco {disk["index"]})',
                                 kind='task')
        def _w():
            try:
                self._sys.format_partition(letter)
                self._ops.finish(op_id, status='done',
                                 message=f'Partición {letter}: formateada.')
            except Exception as e:
                self._ops.finish(op_id, status='error', message=str(e)[:140])
            finally:
                self._refresh_cb()
        threading.Thread(target=_w, daemon=True).start()

    def delete_partition(self, disk: dict, partition: dict):
        op_id = self._ops.start(
            f'Borrar partición #{partition.get("number")} (Disco {disk["index"]})',
            kind='task')
        def _w():
            try:
                self._sys.delete_partition(disk['index'], partition['number'])
                self._ops.finish(op_id, status='done',
                                 message='Partición eliminada.')
            except Exception as e:
                self._ops.finish(op_id, status='error', message=str(e)[:140])
            finally:
                self._refresh_cb()
        threading.Thread(target=_w, daemon=True).start()

    # ---- disk-level ---
    def initialize_disk(self, disk: dict):
        op_id = self._ops.start(f'Inicializar Disco {disk["index"]} (GPT)',
                                 kind='task')
        def _w():
            try:
                self._sys.initialize_disk(disk['index'])
                self._ops.finish(op_id, status='done',
                                 message=f'Disco {disk["index"]} inicializado como GPT.')
            except Exception as e:
                self._ops.finish(op_id, status='error', message=str(e)[:140])
            finally:
                self._refresh_cb()
        threading.Thread(target=_w, daemon=True).start()

    def factory_reset(self, disk: dict):
        op_id = self._ops.start(f'Limpiar Disco {disk["index"]} (clean total)',
                                 kind='task')
        def _w():
            try:
                self._sys.factory_reset_disk(disk['index'])
                self._ops.finish(op_id, status='done',
                                 message=f'Disco {disk["index"]} limpiado.')
            except Exception as e:
                self._ops.finish(op_id, status='error', message=str(e)[:140])
            finally:
                self._refresh_cb()
        threading.Thread(target=_w, daemon=True).start()

    def clear_read_only(self, disk: dict):
        op_id = self._ops.start(f'Quitar read-only Disco {disk["index"]}',
                                 kind='task')
        def _w():
            try:
                self._sys.clear_read_only(disk['index'])
                self._ops.finish(op_id, status='done',
                                 message='Atributo read-only eliminado.')
            except Exception as e:
                self._ops.finish(op_id, status='error', message=str(e)[:140])
            finally:
                self._refresh_cb()
        threading.Thread(target=_w, daemon=True).start()

    # ---- complex operations: open the appropriate overlay ---
    def open_create_partition(self, parent, disk: dict):
        from disk_ops import CreatePartitionOverlay
        CreatePartitionOverlay(parent, disk, self._ops, on_done=self._refresh_cb)

    def open_resize_partition(self, parent, disk: dict, partitions: list):
        from disk_ops import ResizePartitionOverlay
        ResizePartitionOverlay(parent, disk, partitions, self._ops,
                                  on_done=self._refresh_cb)

    def open_migrate_os(self, parent, source_disk: dict, all_disks: list):
        from disk_ops import MigrateOsOverlay
        MigrateOsOverlay(parent, source_disk, all_disks, self._ops,
                            on_done=self._refresh_cb)

    def open_secure_wipe(self, parent, disk: dict):
        from disk_ops import SecureWipeOverlay
        SecureWipeOverlay(parent, disk, self._ops, on_done=self._refresh_cb)

    # ---- stubbed (later phases) ---
    def stub(self, action_name: str, phase: str):
        self._ops.toast(f'«{action_name}» se migra en {phase}. '
                        f'Mientras tanto disponible en `python main.py --classic`.',
                        kind='info')


# =============================================================
#   Inspector — glues tabs together
# =============================================================

class Inspector(ctk.CTkFrame):
    TABS = [
        ('summary',     'Resumen'),
        ('partitions',  'Particiones'),
        ('smart',       'S.M.A.R.T.'),
        ('stats',       'Estadísticas'),
    ]

    def __init__(self, parent, actions: DiskActions, mode_getter: Callable[[], str]):
        super().__init__(parent, fg_color=T.COLORS['surface'])
        self._actions = actions
        self._mode_getter = mode_getter
        self._current_disk: Optional[dict] = None
        self._current_health: dict = {}
        self._current_partitions: list = []
        self._current_volumes: list = []
        self._current_tab = 'summary'
        self._build()
        self._show_empty_state()

    def _build(self):
        # Disk header
        self._header = ctk.CTkFrame(self, fg_color=T.COLORS['surface_c_low'],
                                      corner_radius=0, height=92)
        self._header.pack(fill='x')
        self._header.pack_propagate(False)
        self._header_inner = ctk.CTkFrame(self._header, fg_color='transparent')
        self._header_inner.pack(fill='both', expand=True, padx=20, pady=14)

        self._title_lbl = ctk.CTkLabel(self._header_inner, text='',
                                         font=T.TYPE['display'],
                                         text_color=T.COLORS['on_surface'],
                                         anchor='w')
        self._title_lbl.pack(anchor='w')
        self._meta_lbl = ctk.CTkLabel(self._header_inner, text='',
                                        font=T.TYPE['body'],
                                        text_color=T.COLORS['on_surface_var'],
                                        anchor='w')
        self._meta_lbl.pack(anchor='w', pady=(4, 0))

        # Tab bar
        tab_bar = ctk.CTkFrame(self, fg_color=T.COLORS['surface'],
                                 corner_radius=0, height=44)
        tab_bar.pack(fill='x')
        tab_bar.pack_propagate(False)
        self._tab_buttons = {}
        for key, label in self.TABS:
            btn = ctk.CTkButton(tab_bar, text=label,
                                  width=120, height=36,
                                  fg_color='transparent',
                                  hover_color=T.COLORS['surface_c_high'],
                                  text_color=T.COLORS['on_surface_var'],
                                  font=T.TYPE['body'],
                                  command=lambda k=key: self._show_tab(k),
                                  corner_radius=T.RADIUS['md'])
            btn.pack(side='left', padx=4, pady=4)
            self._tab_buttons[key] = btn
        # Underline indicator (we'll simulate via fg_color change)

        # Body container
        self._body = ctk.CTkFrame(self, fg_color=T.COLORS['surface'],
                                    corner_radius=0)
        self._body.pack(fill='both', expand=True, padx=20, pady=(0, 16))

        # Pre-build tabs (kept hidden until shown)
        self._tabs = {
            'summary':    self._build_summary_tab(),
            'partitions': self._build_partitions_tab(),
            'smart':      self._build_smart_tab(),
            'stats':      self._build_stats_tab(),
        }

    # ---- tabs ----
    def _build_summary_tab(self):
        f = ctk.CTkScrollableFrame(self._body, fg_color=T.COLORS['surface'],
                                     corner_radius=0)
        # Health strip
        ctk.CTkLabel(f, text='Salud', font=T.TYPE['title'],
                     text_color=T.COLORS['on_surface']).pack(anchor='w', pady=(8, 6))
        self._health_strip = HealthStrip(f)
        self._health_strip.pack(fill='x', pady=(0, 16))

        # Partition viz card
        ctk.CTkLabel(f, text='Distribución de particiones', font=T.TYPE['title'],
                     text_color=T.COLORS['on_surface']).pack(anchor='w', pady=(4, 6))
        viz_card = ctk.CTkFrame(f, fg_color=T.COLORS['surface_c_low'],
                                  corner_radius=T.RADIUS['md'])
        viz_card.pack(fill='x', pady=(0, 16))
        self._summary_viz = PartitionViz(viz_card,
                                            on_select=self._on_viz_partition_click)
        self._summary_viz.pack(fill='x', padx=10, pady=14)

        # Quick actions
        ctk.CTkLabel(f, text='Acciones rápidas', font=T.TYPE['title'],
                     text_color=T.COLORS['on_surface']).pack(anchor='w', pady=(4, 6))
        self._quick_grid = ctk.CTkFrame(f, fg_color='transparent')
        self._quick_grid.pack(fill='x', pady=(0, 16))
        self._quick_grid.grid_columnconfigure((0, 1, 2, 3), weight=1, uniform='qa')

        # Advanced ops (collapsible)
        ctk.CTkLabel(f, text='Operaciones avanzadas', font=T.TYPE['title'],
                     text_color=T.COLORS['on_surface']).pack(anchor='w', pady=(4, 6))
        self._adv_box = ctk.CTkFrame(f, fg_color=T.COLORS['surface_c_low'],
                                       corner_radius=T.RADIUS['md'])
        self._adv_box.pack(fill='x')

        return f

    def _build_partitions_tab(self):
        f = ctk.CTkFrame(self._body, fg_color=T.COLORS['surface'])
        # Viz
        viz_card = ctk.CTkFrame(f, fg_color=T.COLORS['surface_c_low'],
                                  corner_radius=T.RADIUS['md'])
        viz_card.pack(fill='x', pady=(0, 12))
        self._part_viz = PartitionViz(viz_card,
                                        on_select=self._on_viz_partition_click)
        self._part_viz.pack(fill='x', padx=10, pady=14)

        # Table
        self._part_table = PartitionTable(f, on_partition_action=self._handle_partition_action)
        self._part_table.pack(fill='both', expand=True)

        # Footer
        foot = ctk.CTkFrame(f, fg_color='transparent', height=56)
        foot.pack(fill='x', pady=(8, 0))
        foot.pack_propagate(False)
        ctk.CTkButton(foot, text='+  Nueva partición   (Fase 5)',
                      width=200, height=34,
                      fg_color=T.COLORS['surface_c'],
                      hover_color=T.COLORS['surface_c_high'],
                      text_color=T.COLORS['outline'],
                      font=T.TYPE['body'],
                      state='disabled').pack(side='left', padx=4)
        ctk.CTkButton(foot, text='⤢  Inicializar disco',
                      width=180, height=34,
                      fg_color=T.COLORS['secondary_container'],
                      hover_color=T.COLORS['secondary'],
                      text_color=T.COLORS['on_secondary_container'],
                      font=T.TYPE['body'],
                      command=self._confirm_initialize).pack(side='left', padx=4)
        return f

    def _build_smart_tab(self):
        f = ctk.CTkFrame(self._body, fg_color=T.COLORS['surface'])
        # Summary card
        summary = ctk.CTkFrame(f, fg_color=T.COLORS['surface_c_low'],
                                 corner_radius=T.RADIUS['md'])
        summary.pack(fill='x', pady=(0, 12))
        self._smart_summary = ctk.CTkLabel(summary, text='Cargando S.M.A.R.T…',
                                              font=T.TYPE['body'],
                                              text_color=T.COLORS['on_surface_var'])
        self._smart_summary.pack(padx=14, pady=14, anchor='w')

        # Table
        self._smart_table = SmartTable(f)
        self._smart_table.pack(fill='both', expand=True)
        return f

    def _build_stats_tab(self):
        f = ctk.CTkFrame(self._body, fg_color=T.COLORS['surface'])
        self._stats_panel = StatsPanel(f)
        self._stats_panel.pack(fill='both', expand=True)
        return f

    # ---- tab switching ----
    def _show_tab(self, key):
        if key not in self._tabs:
            return
        for w in self._body.winfo_children():
            w.pack_forget()
        self._tabs[key].pack(fill='both', expand=True)
        # Update button styling
        for k, btn in self._tab_buttons.items():
            if k == key:
                btn.configure(fg_color=T.COLORS['secondary_container'],
                              text_color=T.COLORS['on_secondary_container'])
            else:
                btn.configure(fg_color='transparent',
                              text_color=T.COLORS['on_surface_var'])
        self._current_tab = key

    def _show_empty_state(self):
        self._title_lbl.configure(text='Selecciona un disco')
        self._meta_lbl.configure(text='Click en cualquier unidad de la lista de la izquierda.')
        self._show_tab('summary')

    # ---- public API ----
    def show_disk(self, disk: dict):
        self._current_disk = disk
        idx = disk.get('index')
        model = disk.get('model') or 'Desconocido'
        self._title_lbl.configure(text=f'📀  Disco {idx}  ·  {model}')
        bus = disk.get('bus') or '—'
        media = disk.get('type') or '—'
        size = _fmt_size(disk.get('size'))
        style = disk.get('style') or '—'
        self._meta_lbl.configure(
            text=f'{bus}  ·  {media}  ·  {size}  ·  {style}  ·  '
                 f'{_health_label(disk.get("health", ""))}')

        # Reset content
        self._summary_viz.set([], 0)
        self._part_viz.set([], 0)
        self._part_table.set([], [])
        self._smart_table.set([])
        self._smart_summary.configure(text='Cargando S.M.A.R.T…')
        self._health_strip.set({})
        self._stats_panel.set_disk(idx)
        self._render_quick_actions()
        self._render_advanced()
        self._show_tab('summary')

    def update_health(self, health: dict):
        self._current_health = health or {}
        self._health_strip.set(self._current_health)
        # SMART summary
        table = self._current_health.get('Table') or []
        if table and table[0].get('Name') != 'No SMART data available':
            crits = sum(1 for r in table
                          if r.get('ID') in (5, 187, 188, 196, 197, 198)
                          and isinstance(r.get('Raw'), int) and r['Raw'] > 0)
            self._smart_summary.configure(
                text=f'{len(table)} atributos disponibles  ·  '
                     f'{crits} críticos detectados',
                text_color=(T.COLORS['error'] if crits else T.COLORS['on_surface_var']))
        else:
            self._smart_summary.configure(
                text='No hay datos S.M.A.R.T. disponibles para este disco. '
                     'Algunos USB / NVMe no exponen S.M.A.R.T. al sistema.',
                text_color=T.COLORS['on_surface_var'])
        self._smart_table.set(table)

    def update_partitions(self, partitions: list, volumes: list = None):
        self._current_partitions = partitions or []
        self._current_volumes = volumes or self._current_volumes or []
        size = int(self._current_disk.get('size', 0) or 0) if self._current_disk else 0
        self._summary_viz.set(partitions, size)
        self._part_viz.set(partitions, size)
        self._part_table.set(partitions, self._current_volumes)

    def update_volumes(self, volumes: list):
        self._current_volumes = volumes or []
        self._part_table.set(self._current_partitions, self._current_volumes)

    # ---- internal: quick actions / advanced ----
    def _render_quick_actions(self):
        # Clear
        for w in self._quick_grid.winfo_children():
            w.destroy()

        actions = [
            ('🔬', 'Recuperar archivos',
              'File carving forense con motor paralelo',
              T.COLORS['primary'],
              lambda: self._actions._ops.toast(
                  'Abre la sección 🔬 Forense (Ctrl+3) para recuperar.', kind='info')),
            ('🔍', 'Inspector Hex',
              'Vista sector-a-sector con decoders MBR / GPT',
              T.COLORS['info'],
              lambda: self._actions._ops.toast(
                  'Abre la sección 🔬 Forense (Ctrl+3) → Inspector Hex.', kind='info')),
            ('💾', 'Clonar disco',
              'Imagen .img bit-a-bit del disco',
              T.COLORS['tertiary'],
              lambda: self._actions._ops.toast(
                  'Abre 🔬 Forense → Imágenes → Crear imagen.', kind='info')),
            ('🧹', 'Borrado seguro',
              'Sobrescribe todo el disco con ceros',
              T.COLORS['error'],
              lambda: self._actions.open_secure_wipe(self, self._current_disk) if self._current_disk else None),
        ]

        for col, (icon, title, sub, color, cb) in enumerate(actions):
            qa = QuickActionButton(self._quick_grid, icon, title, sub, color, cb,
                                     enabled=True)
            qa.grid(row=0, column=col, padx=4, sticky='nsew')

    def _render_advanced(self):
        for w in self._adv_box.winfo_children():
            w.destroy()
        actions = [
            ('+', 'Crear partición',
              'Borra el disco y crea una partición única (NTFS / exFAT / FAT32).',
              self._open_create_partition, True),
            ('↔', 'Redimensionar partición',
              'Encoge o extiende una partición sin perder datos (NTFS).',
              self._open_resize_partition, True),
            ('⤢', 'Inicializar disco (GPT)',
              'Convierte un disco RAW a GPT vacío.',
              self._confirm_initialize, True),
            ('🔄', 'Limpiar disco (clean total)',
              'Borra TODA la estructura de particiones del disco.',
              self._confirm_factory_reset, True),
            ('🚚', 'Migrar SO a otro disco',
              'Clonado bit-a-bit del disco actual a otro destino.',
              self._open_migrate_os, True),
            ('🧹', 'Borrado seguro (zero-fill)',
              'Sobrescribe el disco con ceros. Irreversible.',
              self._open_secure_wipe, True),
            ('🔓', 'Quitar atributo read-only',
              'Útil cuando un disco USB queda marcado como solo lectura.',
              self._confirm_clear_readonly, True),
            ('🖼', 'Restaurar imagen .img',
              'Disponible en la sección 🔬 Forense → Imágenes.',
              lambda: self._actions._ops.toast(
                  'Abre 🔬 Forense → Imágenes y selecciona una imagen.', kind='info'),
              True),
        ]
        # Filter for beginner mode: hide migrate / wipe / readonly / restore
        mode = self._mode_getter()
        if mode == 'beginner':
            actions = actions[:4]  # create, resize, init, clean total
        for icon, title, desc, cb, enabled in actions:
            row = ctk.CTkFrame(self._adv_box, fg_color='transparent')
            row.pack(fill='x', padx=12, pady=4)
            ctk.CTkLabel(row, text=icon, font=(T.FONT_FAMILY, 18),
                         text_color=(T.COLORS['primary'] if enabled
                                     else T.COLORS['outline']),
                         width=32, anchor='w').pack(side='left')
            txt_box = ctk.CTkFrame(row, fg_color='transparent')
            txt_box.pack(side='left', fill='x', expand=True, padx=8)
            ctk.CTkLabel(txt_box, text=title, font=T.TYPE['body_bold'],
                         text_color=(T.COLORS['on_surface'] if enabled
                                     else T.COLORS['outline']),
                         anchor='w').pack(anchor='w')
            if desc:
                ctk.CTkLabel(txt_box, text=desc, font=T.TYPE['caption'],
                             text_color=T.COLORS['on_surface_var'],
                             anchor='w').pack(anchor='w')
            if enabled:
                ctk.CTkButton(row, text='Ejecutar', width=100, height=28,
                                fg_color=T.COLORS['primary_container'],
                                hover_color=T.COLORS['primary'],
                                text_color=T.COLORS['on_primary_container'],
                                font=T.TYPE['body'],
                                command=cb).pack(side='right')
            else:
                ctk.CTkLabel(row, text='', width=100).pack(side='right')

    # ---- partition viz / table interactions ----
    def _on_viz_partition_click(self, partition: dict):
        if self._current_tab == 'summary':
            self._show_tab('partitions')
        self._part_viz.select(partition.get('number'))
        self._part_table.select_partition_num(partition.get('number'))

    def _handle_partition_action(self, action: str, partition: dict):
        if not self._current_disk:
            return
        if action == 'format':
            ConfirmInline(self,
                            icon='🧹',
                            title='Formatear partición',
                            message=(f'Esto borrará TODOS los datos de '
                                     f'{partition.get("letter") or "esta partición"} y la '
                                     f'reformateará a NTFS rápido. ¿Continuar?'),
                            confirm_label='Formatear',
                            confirm_color=T.COLORS['warning'],
                            on_confirm=lambda: self._actions.format_partition(
                                self._current_disk, partition))
        elif action == 'delete':
            phrase = f'BORRAR-{partition.get("number")}'
            ConfirmInline(self,
                            icon='🗑',
                            title='Borrar partición',
                            message=(f'La partición #{partition.get("number")} y todos '
                                     f'sus datos se eliminarán permanentemente. Esta '
                                     f'acción no se puede deshacer.'),
                            confirm_label='Borrar',
                            confirm_color=T.COLORS['error'],
                            typed_phrase=phrase,
                            on_confirm=lambda: self._actions.delete_partition(
                                self._current_disk, partition))
        elif action == 'resize':
            self._actions.open_resize_partition(self,
                                                  self._current_disk,
                                                  self._current_partitions or [])

    # ---- disk-level confirmations ----
    def _confirm_initialize(self):
        if not self._current_disk:
            return
        idx = self._current_disk['index']
        ConfirmInline(self,
                        icon='⤢',
                        title='Inicializar disco',
                        message=(f'Inicializará el Disco {idx} '
                                 f'como GPT. Si tiene datos existentes, se perderán.'),
                        confirm_label='Inicializar',
                        confirm_color=T.COLORS['warning'],
                        typed_phrase=f'INICIAR-{idx}',
                        on_confirm=lambda: self._actions.initialize_disk(self._current_disk))

    def _confirm_factory_reset(self):
        if not self._current_disk:
            return
        idx = self._current_disk['index']
        ConfirmInline(self,
                        icon='🔄',
                        title='Limpiar disco completo',
                        message=(f'Eliminará TODA la estructura de particiones del '
                                 f'Disco {idx}. Equivale a un disco recién comprado.'),
                        confirm_label='Limpiar',
                        confirm_color=T.COLORS['error'],
                        typed_phrase=f'LIMPIAR-{idx}',
                        on_confirm=lambda: self._actions.factory_reset(self._current_disk))

    def _confirm_clear_readonly(self):
        if not self._current_disk:
            return
        ConfirmInline(self,
                        icon='🔓',
                        title='Quitar atributo read-only',
                        message='Permite escritura en discos marcados como solo lectura.',
                        confirm_label='Aplicar',
                        confirm_color=T.COLORS['info'],
                        on_confirm=lambda: self._actions.clear_read_only(self._current_disk))

    # ---- advanced operation overlays (Phase 4) -----------------
    def _open_create_partition(self):
        if not self._current_disk:
            return
        self._actions.open_create_partition(self, self._current_disk)

    def _open_resize_partition(self):
        if not self._current_disk:
            return
        self._actions.open_resize_partition(self, self._current_disk,
                                              self._current_partitions or [])

    def _open_migrate_os(self):
        if not self._current_disk:
            return
        # Pull the latest disk list from the section (cached in DiskSectionView)
        section = self.master
        all_disks = []
        try:
            all_disks = list(getattr(section, '_list')._all_disks or [])
        except AttributeError:
            pass
        self._actions.open_migrate_os(self, self._current_disk, all_disks)

    def _open_secure_wipe(self):
        if not self._current_disk:
            return
        self._actions.open_secure_wipe(self, self._current_disk)


# =============================================================
#   DiskSectionView (top-level container)
# =============================================================

class DiskSectionView(ctk.CTkFrame):
    def __init__(self, parent, ops, settings):
        super().__init__(parent, fg_color=T.COLORS['surface'], corner_radius=0)
        self._ops = ops
        self._settings = settings

        # Lazy load DiskSystem
        self._sys = None
        self._loader: Optional[DiskDataLoader] = None
        self._actions: Optional[DiskActions] = None
        self._current_disk_index: Optional[int] = None

        self._build()
        self.after(50, self._init_backend)

    def _build(self):
        self.grid_columnconfigure(0, weight=0, minsize=300)
        self.grid_columnconfigure(1, weight=1)
        self.grid_rowconfigure(0, weight=1)

        self._list = DiskList(self,
                                on_select=self._on_disk_select,
                                on_context=self._on_disk_context,
                                on_refresh=self._refresh_all)
        self._list.grid(row=0, column=0, sticky='nsew')

        # Defer Inspector creation until backend ready (so it has DiskActions)
        self._inspector_placeholder = ctk.CTkFrame(self, fg_color=T.COLORS['surface'])
        self._inspector_placeholder.grid(row=0, column=1, sticky='nsew')
        ctk.CTkLabel(self._inspector_placeholder, text='⏳ Inicializando…',
                     font=T.TYPE['title'],
                     text_color=T.COLORS['on_surface_var']).place(relx=0.5, rely=0.5,
                                                                    anchor='center')

    def _init_backend(self):
        """Lazy-load DiskSystem + create Inspector. Runs in background then UI."""
        def _w():
            try:
                from core.sys_tools import DiskSystem
                sys_tool = DiskSystem()
            except Exception as e:
                self.after(0, lambda e=e: self._on_backend_error(str(e)))
                return
            self.after(0, lambda: self._on_backend_ready(sys_tool))
        threading.Thread(target=_w, daemon=True).start()

    def _on_backend_error(self, msg):
        self._inspector_placeholder.destroy()
        friendly, hint = humanize_error(msg)
        err = ctk.CTkFrame(self, fg_color=T.COLORS['surface'])
        err.grid(row=0, column=1, sticky='nsew')
        ctk.CTkLabel(err, text='❌  Error al cargar el motor de discos',
                     font=T.TYPE['title'],
                     text_color=T.COLORS['error']).place(relx=0.5, rely=0.42, anchor='center')
        ctk.CTkLabel(err, text=friendly[:280],
                     font=T.TYPE['body'],
                     text_color=T.COLORS['on_surface'],
                     wraplength=520).place(relx=0.5, rely=0.52, anchor='center')
        if hint:
            ctk.CTkLabel(err, text='💡  ' + hint,
                         font=T.TYPE['caption'],
                         text_color=T.COLORS['on_surface_var'],
                         wraplength=520).place(relx=0.5, rely=0.60, anchor='center')

    def _on_backend_ready(self, sys_tool):
        self._sys = sys_tool
        self._loader = DiskDataLoader(sys_tool, self)
        self._actions = DiskActions(sys_tool, self._ops,
                                      refresh_cb=self._refresh_after_action)
        # Build inspector now
        self._inspector_placeholder.destroy()
        self._inspector = Inspector(self, self._actions,
                                       mode_getter=lambda: self._settings.get('mode'))
        self._inspector.grid(row=0, column=1, sticky='nsew')
        # Initial fetch
        self._refresh_all()

    # ---- list refresh ----
    def _refresh_all(self):
        if not self._loader:
            return
        op_id = self._ops.start('Enumerando discos…', kind='task')
        def _cb(disks):
            self._list.populate(disks)
            self._ops.finish(op_id, status='done',
                              message=f'{len(disks)} discos detectados.')
            # Auto-select first disk
            if disks and self._current_disk_index is None:
                self._on_disk_select(disks[0])
        self._loader.fetch_disks(_cb)

    def _refresh_after_action(self):
        # Refresh just the current disk's data (partitions/health may have changed)
        if self._current_disk_index is not None and self._loader:
            disks = []  # not needed; we already have model in inspector
            # Re-enumerate (size/style/health may have changed for newly-cleaned disks)
            self._loader.fetch_disks(self._list.populate)
            # Re-fetch current disk's details
            self._loader.fetch_disk_detail(
                self._current_disk_index,
                on_health=self._inspector.update_health,
                on_partitions=self._inspector.update_partitions,
                on_volumes=self._inspector.update_volumes)

    # ---- selection ----
    def _on_disk_select(self, disk: dict):
        if not self._loader:
            return
        self._current_disk_index = disk.get('index')
        self._list.select_index(disk['index'])
        self._inspector.show_disk(disk)
        self._loader.fetch_disk_detail(
            disk['index'],
            on_health=self._inspector.update_health,
            on_partitions=self._inspector.update_partitions,
            on_volumes=self._inspector.update_volumes)

    # ---- right-click menu ----
    def _on_disk_context(self, disk: dict, event):
        if not self._actions:
            return

        def _select_then(method):
            """Helper: ensure disk is selected before invoking inspector method."""
            if disk['index'] != self._current_disk_index:
                self._on_disk_select(disk)
                self.after(120, method)
            else:
                method()

        menu = tk.Menu(self, tearoff=0,
                        bg=T.COLORS['surface_c_high'],
                        fg=T.COLORS['on_surface'],
                        activebackground=T.COLORS['primary_container'],
                        activeforeground=T.COLORS['on_primary_container'],
                        font=T.TYPE['body'])
        menu.add_command(label='👁  Inspeccionar',
                          command=lambda: self._on_disk_select(disk))
        menu.add_command(label='↻  Refrescar lista',
                          command=self._refresh_all)
        menu.add_separator()
        menu.add_command(label='🔬  Recuperar archivos…  → 🔬 Forense', state='disabled')
        menu.add_command(label='🔍  Inspector Hex…  → 🔬 Forense', state='disabled')
        menu.add_command(label='💾  Clonar disco…  → 🔬 Forense', state='disabled')
        menu.add_separator()
        menu.add_command(label='+   Crear partición…',
                          command=lambda: _select_then(self._inspector._open_create_partition))
        menu.add_command(label='↔   Redimensionar partición…',
                          command=lambda: _select_then(self._inspector._open_resize_partition))
        menu.add_command(label='⤢  Inicializar disco (GPT)…',
                          command=lambda: _select_then(self._inspector._confirm_initialize))
        menu.add_command(label='🔄  Limpiar disco completo…',
                          command=lambda: _select_then(self._inspector._confirm_factory_reset))
        menu.add_separator()
        menu.add_command(label='🚚  Migrar SO a otro disco…',
                          command=lambda: _select_then(self._inspector._open_migrate_os))
        menu.add_command(label='🧹  Borrado seguro (zero-fill)…',
                          command=lambda: _select_then(self._inspector._open_secure_wipe))
        menu.add_command(label='🔓  Quitar read-only',
                          command=lambda: _select_then(self._inspector._confirm_clear_readonly))
        try:
            menu.tk_popup(event.x_root, event.y_root)
        finally:
            menu.grab_release()


# =============================================================
#   HealthSectionView (Salud)
# =============================================================

class HealthSectionView(ctk.CTkFrame):
    """Read-only dashboard summarizing health of all disks."""

    def __init__(self, parent, ops, settings):
        super().__init__(parent, fg_color=T.COLORS['surface'], corner_radius=0)
        self._ops = ops
        self._settings = settings
        self._sys = None
        self._build()
        self.after(50, self._init_backend)

    def _build(self):
        self._scroll = ctk.CTkScrollableFrame(self, fg_color=T.COLORS['surface'],
                                                 corner_radius=0)
        self._scroll.pack(fill='both', expand=True, padx=24, pady=16)
        self._loading_lbl = ctk.CTkLabel(self._scroll, text='⏳ Cargando salud…',
                                            font=T.TYPE['title'],
                                            text_color=T.COLORS['on_surface_var'])
        self._loading_lbl.pack(pady=40)

    def _init_backend(self):
        def _w():
            try:
                from core.sys_tools import DiskSystem
                self._sys = DiskSystem()
                disks = self._sys.get_physical_disks() or []
                healths = []
                for d in disks:
                    try:
                        h = self._sys.get_disk_health_details(d['index']) or {}
                    except Exception:
                        h = {}
                    healths.append((d, h))
                self.after(0, lambda: self._render(healths))
            except Exception as e:
                self.after(0, lambda e=e: self._render_error(str(e)))
        threading.Thread(target=_w, daemon=True).start()

    def _render_error(self, msg):
        for w in self._scroll.winfo_children():
            w.destroy()
        friendly, hint = humanize_error(msg)
        ctk.CTkLabel(self._scroll, text='❌  Error',
                     font=T.TYPE['title'],
                     text_color=T.COLORS['error']).pack(anchor='w', pady=(20, 4))
        ctk.CTkLabel(self._scroll, text=friendly,
                     font=T.TYPE['body'],
                     text_color=T.COLORS['on_surface'],
                     wraplength=720).pack(anchor='w')
        if hint:
            ctk.CTkLabel(self._scroll, text='💡  ' + hint,
                         font=T.TYPE['caption'],
                         text_color=T.COLORS['on_surface_var'],
                         wraplength=720).pack(anchor='w', pady=(6, 0))

    def _render(self, healths: list):
        for w in self._scroll.winfo_children():
            w.destroy()
        # Aggregate
        total_disks = len(healths)
        max_temp = 0
        critical = 0
        ok = 0
        for d, h in healths:
            try:
                t = h.get('Temperature', '')
                if isinstance(t, str) and '°C' in t:
                    val = int(t.replace('°C', '').strip())
                    max_temp = max(max_temp, val)
            except Exception:
                pass
            status = (h.get('Status') or d.get('health') or '').lower()
            if 'critical' in status or 'fail' in status or 'unhealthy' in status:
                critical += 1
            elif 'healthy' in status or 'ok' in status:
                ok += 1
        # Aggregate card
        agg = ctk.CTkFrame(self._scroll, fg_color=T.COLORS['surface_c_low'],
                              corner_radius=T.RADIUS['lg'])
        agg.pack(fill='x', pady=(0, 16))
        ctk.CTkLabel(agg, text='Resumen agregado', font=T.TYPE['title'],
                     text_color=T.COLORS['on_surface']).pack(anchor='w', padx=18, pady=(14, 4))
        line = (f'{total_disks} discos  ·  '
                f'{ok} saludables  ·  '
                f'{critical} críticos  ·  '
                f'Temperatura máx {max_temp}°C' if max_temp > 0
                else f'{total_disks} discos  ·  {ok} saludables  ·  {critical} críticos')
        ctk.CTkLabel(agg, text=line, font=T.TYPE['body'],
                     text_color=T.COLORS['on_surface_var']).pack(anchor='w',
                                                                    padx=18, pady=(0, 14))

        # Per-disk cards
        for d, h in healths:
            self._render_disk_card(d, h)

    def _render_disk_card(self, disk: dict, health: dict):
        card = ctk.CTkFrame(self._scroll, fg_color=T.COLORS['surface_c_low'],
                              corner_radius=T.RADIUS['lg'])
        card.pack(fill='x', pady=8)

        hdr = ctk.CTkFrame(card, fg_color='transparent')
        hdr.pack(fill='x', padx=18, pady=(14, 6))
        ctk.CTkLabel(hdr,
                     text=f'Disco {disk.get("index")}  ·  {(disk.get("model") or "—")[:50]}',
                     font=T.TYPE['title'],
                     text_color=T.COLORS['on_surface']).pack(side='left')
        bg, fg = _health_color(health.get('Status') or disk.get('health') or '')
        ctk.CTkLabel(hdr, text=_health_label(health.get('Status') or disk.get('health') or ''),
                     font=T.TYPE['caption'],
                     fg_color=bg, text_color=fg,
                     corner_radius=T.RADIUS['full'],
                     padx=12, pady=2).pack(side='right')

        # Metrics row
        m = ctk.CTkFrame(card, fg_color='transparent')
        m.pack(fill='x', padx=18, pady=(0, 16))

        def _metric(label, value, color):
            box = ctk.CTkFrame(m, fg_color=T.COLORS['surface_c'],
                                corner_radius=T.RADIUS['md'])
            box.pack(side='left', padx=4, fill='both', expand=True)
            ctk.CTkLabel(box, text=value, font=T.TYPE['title'],
                         text_color=color).pack(padx=14, pady=(10, 0))
            ctk.CTkLabel(box, text=label, font=T.TYPE['caption'],
                         text_color=T.COLORS['on_surface_var']).pack(padx=14, pady=(0, 10))

        _metric('Temperatura', health.get('Temperature', '—'), T.COLORS['tertiary'])
        _metric('Desgaste', health.get('Wear', '—'), T.COLORS['warning'])
        poh = health.get('PowerOnHours')
        _metric('Horas encendido', f'{poh}h' if poh else '—', T.COLORS['info'])
        _metric('Errores lectura', health.get('ReadErrors', '0'), T.COLORS['error'])
