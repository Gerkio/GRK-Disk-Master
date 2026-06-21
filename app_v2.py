"""
GRK Disk Master Pro v2 — new shell (Phase 1 skeleton).

Layout:
    ┌────────┬──────────────────────────────────────┐
    │ SIDE   │ Section header                       │
    │ BAR    │ Tab bar (per section, empty in P1)   │
    │        ├──────────────────────────────────────┤
    │        │ Content body                         │
    ├────────┴──────────────────────────────────────┤
    │ ACTIVITY DOCK (collapsible, always present)   │
    ├───────────────────────────────────────────────┤
    │ STATUS BAR                                    │
    └───────────────────────────────────────────────┘

The shell, settings persistence, OperationManager event bus, status bar
and activity dock are all functional. Section content is intentionally
placeholder in this phase; phases 2-6 fill it.

Run with `python main.py` for v2 (default) or `python main.py --classic`
for the legacy DiskManagerApp window.
"""
from __future__ import annotations

import customtkinter as ctk
import tkinter as tk
import threading
import time
import uuid
import json
import os
import sys
import ctypes
from typing import Callable

import theme as T
from core import i18n
from core.format import fmt_size as _fmt_size, fmt_duration as _fmt_duration


# =============================================================
#   Settings persistence
# =============================================================

def _settings_dir() -> str:
    base = os.environ.get('APPDATA') or os.path.expanduser('~')
    d = os.path.join(base, 'GRKDataRecovery')
    try:
        os.makedirs(d, exist_ok=True)
    except OSError:
        pass
    return d


SETTINGS_PATH = os.path.join(_settings_dir(), 'settings.json')

DEFAULTS = {
    'theme':             'dark',
    'language':          'es',           # 'es' | 'en'
    'mode':              'beginner',     # 'beginner' | 'advanced'
    'last_section':      'disks',
    'sidebar_collapsed': False,
    'dock_collapsed':    False,
    'window_geometry':   '1320x840',
    'recover_output':    '',
    'bookmarks':         [],
}


class SettingsManager:
    def __init__(self):
        self._data = dict(DEFAULTS)
        self.load()

    def load(self):
        try:
            with open(SETTINGS_PATH, 'r', encoding='utf-8') as f:
                d = json.load(f)
                if isinstance(d, dict):
                    self._data.update(d)
        except (OSError, json.JSONDecodeError):
            pass

    def save(self):
        try:
            with open(SETTINGS_PATH, 'w', encoding='utf-8') as f:
                json.dump(self._data, f, indent=2, ensure_ascii=False)
        except OSError:
            pass

    def get(self, key, default=None):
        return self._data.get(key, default if default is not None else DEFAULTS.get(key))

    def set(self, key, value):
        self._data[key] = value
        self.save()


# =============================================================
#   Operation event bus
# =============================================================

class Operation:
    __slots__ = ('id', 'name', 'kind', 'progress', 'status', 'started',
                 'eta', 'message', 'on_cancel', 'meta')

    def __init__(self, op_id, name, kind='task', on_cancel=None, meta=None):
        self.id = op_id
        self.name = name
        self.kind = kind  # 'task' | 'scan' | 'wipe' | 'image' | 'recover' | 'info'
        self.progress = 0.0
        self.status = 'running'  # 'running' | 'paused' | 'done' | 'error' | 'cancelled'
        self.started = time.time()
        self.eta = 0.0
        self.message = ''
        self.on_cancel = on_cancel
        self.meta = meta or {}


class OperationManager:
    """Thread-safe operation event bus.
    Listeners receive (event_kind, op) where event_kind ∈ {'add','update','remove'}.
    Listeners run on the thread that fires the event — UI listeners must
    marshal to the main thread (we use widget.after(0, ...) in ActivityDock).
    """

    def __init__(self):
        self._ops: dict[str, Operation] = {}
        self._listeners: list[Callable] = []
        self._lock = threading.RLock()

    def add_listener(self, fn):
        with self._lock:
            self._listeners.append(fn)

    def remove_listener(self, fn):
        with self._lock:
            try:
                self._listeners.remove(fn)
            except ValueError:
                pass

    def list(self):
        with self._lock:
            return list(self._ops.values())

    def start(self, name, kind='task', on_cancel=None, meta=None) -> str:
        op_id = uuid.uuid4().hex[:8]
        op = Operation(op_id, name, kind, on_cancel, meta)
        with self._lock:
            self._ops[op_id] = op
            listeners = list(self._listeners)
        for fn in listeners:
            self._safe_call(fn, 'add', op)
        return op_id

    def update(self, op_id, *, progress=None, message=None, eta=None, status=None):
        with self._lock:
            op = self._ops.get(op_id)
            if not op:
                return
            if progress is not None:
                op.progress = max(0.0, min(1.0, progress))
            if message is not None:
                op.message = message
            if eta is not None:
                op.eta = eta
            if status is not None:
                op.status = status
            listeners = list(self._listeners)
        for fn in listeners:
            self._safe_call(fn, 'update', op)

    def finish(self, op_id, status='done', message=None):
        with self._lock:
            op = self._ops.get(op_id)
            if not op:
                return
            op.status = status
            if message is not None:
                op.message = message
            if status == 'done':
                op.progress = 1.0
            listeners = list(self._listeners)
        for fn in listeners:
            self._safe_call(fn, 'update', op)

    def remove(self, op_id):
        with self._lock:
            op = self._ops.pop(op_id, None)
            listeners = list(self._listeners) if op else []
        if op:
            for fn in listeners:
                self._safe_call(fn, 'remove', op)

    def toast(self, message, kind='info'):
        """Fire-and-forget notification.
        Routed to the floating ToastManager when one is registered (Phase 6+);
        falls back to dock entries for backward compatibility.
        """
        if getattr(self, '_toast_manager', None) is not None:
            try:
                self._toast_manager.show(message, kind=kind)
                return None
            except Exception:
                pass
        op_id = self.start(message, kind=kind)
        self.finish(op_id, status='done', message=message)
        return op_id

    def attach_toast_manager(self, manager):
        self._toast_manager = manager

    @staticmethod
    def _safe_call(fn, *args):
        try:
            fn(*args)
        except Exception:
            pass


# =============================================================
#   UI helpers
# =============================================================

def _is_admin() -> bool:
    try:
        return bool(ctypes.windll.shell32.IsUserAnAdmin())
    except Exception:
        return False


class Tooltip:
    """Lightweight hover tooltip — CTk has no native one."""

    def __init__(self, widget, text: str, delay_ms: int = 350):
        self.widget = widget
        self.text = text
        self.delay_ms = delay_ms
        self.tip = None
        self.after_id = None
        widget.bind('<Enter>', self._on_enter, add='+')
        widget.bind('<Leave>', self._on_leave, add='+')
        widget.bind('<ButtonPress>', self._on_leave, add='+')

    def _on_enter(self, _e):
        self._cancel()
        self.after_id = self.widget.after(self.delay_ms, self._show)

    def _on_leave(self, _e):
        self._cancel()
        if self.tip:
            self.tip.destroy()
            self.tip = None

    def _cancel(self):
        if self.after_id:
            try:
                self.widget.after_cancel(self.after_id)
            except Exception:
                pass
            self.after_id = None

    def _show(self):
        if self.tip or not self.text:
            return
        x = self.widget.winfo_rootx() + self.widget.winfo_width() + 8
        y = self.widget.winfo_rooty() + (self.widget.winfo_height() // 2) - 12
        self.tip = tk.Toplevel(self.widget)
        self.tip.overrideredirect(True)
        self.tip.attributes('-topmost', True)
        self.tip.geometry(f'+{x}+{y}')
        self.tip.configure(bg=T.COLORS['surface_c_highest'])
        lbl = tk.Label(self.tip, text=self.text,
                       bg=T.COLORS['surface_c_highest'],
                       fg=T.COLORS['on_surface'],
                       font=T.TYPE['body'],
                       padx=10, pady=4)
        lbl.pack()


# =============================================================
#   Sidebar
# =============================================================

SECTIONS = [
    ('disks',     '📀', 'Discos',         'Gestión de discos y particiones'),
    ('health',    '❤',  'Salud',          'S.M.A.R.T. y monitoreo'),
    ('forensics', '🔬', 'Forense',        'Recuperación, hex, imágenes'),
    ('usb',       '💿', 'USB Booteable',  'Crear USB de arranque'),
    ('linux',     '🐧', 'Linux Prep',     'Asistente dual-boot'),
]
UTIL_SECTIONS = [
    ('settings', '⚙', 'Configuración', 'Tema, modo, preferencias'),
    ('help',     '❓', 'Ayuda',         'Atajos y acerca de'),
]


class SidebarItem(ctk.CTkFrame):
    def __init__(self, parent, icon, label, on_click, collapsed=False):
        super().__init__(parent, height=44, corner_radius=T.RADIUS['md'],
                         fg_color='transparent')
        self._icon = icon
        self._label_text = label
        self._on_click = on_click
        self._collapsed = collapsed
        self._selected = False
        self._build()

    def _build(self):
        # Selection indicator (left vertical accent bar)
        self._indicator = ctk.CTkFrame(self, width=4, fg_color='transparent',
                                        corner_radius=T.RADIUS['xs'])
        self._indicator.pack(side='left', fill='y', padx=(2, 0), pady=8)

        self._icon_lbl = ctk.CTkLabel(self, text=self._icon,
                                       font=(T.FONT_FAMILY, 18),
                                       text_color=T.COLORS['on_surface_var'],
                                       width=32)
        self._icon_lbl.pack(side='left', padx=(8, 0))

        self._text_lbl = ctk.CTkLabel(self, text=self._label_text,
                                       font=T.TYPE['subtitle'],
                                       text_color=T.COLORS['on_surface_var'],
                                       anchor='w')
        if not self._collapsed:
            self._text_lbl.pack(side='left', fill='x', expand=True, padx=10)

        # Capture clicks/hover from any descendant
        for w in (self, self._indicator, self._icon_lbl, self._text_lbl):
            w.bind('<Button-1>', lambda e: self._on_click())
            w.bind('<Enter>', self._on_enter, add='+')
            w.bind('<Leave>', self._on_leave, add='+')

    def set_collapsed(self, collapsed):
        if self._collapsed == collapsed:
            return
        self._collapsed = collapsed
        if collapsed:
            self._text_lbl.pack_forget()
        else:
            self._text_lbl.pack(side='left', fill='x', expand=True, padx=10)

    def set_selected(self, selected):
        self._selected = selected
        if selected:
            self.configure(fg_color=T.COLORS['secondary_container'])
            self._indicator.configure(fg_color=T.COLORS['primary'])
            self._icon_lbl.configure(text_color=T.COLORS['on_secondary_container'])
            self._text_lbl.configure(text_color=T.COLORS['on_secondary_container'])
        else:
            self.configure(fg_color='transparent')
            self._indicator.configure(fg_color='transparent')
            self._icon_lbl.configure(text_color=T.COLORS['on_surface_var'])
            self._text_lbl.configure(text_color=T.COLORS['on_surface_var'])

    def _on_enter(self, _e):
        if not self._selected:
            self.configure(fg_color=T.COLORS['surface_c_high'])

    def _on_leave(self, _e):
        if not self._selected:
            self.configure(fg_color='transparent')


class Sidebar(ctk.CTkFrame):
    EXPANDED_W  = 240
    COLLAPSED_W = 72

    def __init__(self, parent, on_select, on_collapse_change=None, collapsed=False):
        super().__init__(parent, fg_color=T.COLORS['surface_c_low'], corner_radius=0,
                         width=self.COLLAPSED_W if collapsed else self.EXPANDED_W)
        self.pack_propagate(False)
        self._on_select = on_select
        self._on_collapse_change = on_collapse_change
        self._collapsed = collapsed
        self._items: dict[str, SidebarItem] = {}
        self._current = None
        self._build()

    def _build(self):
        # Brand header
        hdr = ctk.CTkFrame(self, fg_color='transparent', height=80)
        hdr.pack(fill='x', pady=(20, 16))
        hdr.pack_propagate(False)
        self._logo_lbl = ctk.CTkLabel(hdr, text='GRK',
                                       font=(T.FONT_FAMILY, 24, 'bold'),
                                       text_color=T.COLORS['primary'])
        self._logo_lbl.pack(pady=(8, 0))
        self._sub_lbl = ctk.CTkLabel(hdr, text='Disk Master Pro',
                                      font=T.TYPE['caption'],
                                      text_color=T.COLORS['on_surface_var'])
        self._sub_lbl.pack()

        # Primary sections
        for key, icon, label, tooltip in SECTIONS:
            self._add_item(key, icon, i18n.t(label), i18n.t(tooltip))

        # Spacer
        spacer = ctk.CTkFrame(self, fg_color='transparent')
        spacer.pack(fill='both', expand=True)

        # Divider
        div = ctk.CTkFrame(self, height=1, fg_color=T.COLORS['outline_var'])
        div.pack(fill='x', padx=14, pady=8)

        # Utility sections
        for key, icon, label, tooltip in UTIL_SECTIONS:
            self._add_item(key, icon, i18n.t(label), i18n.t(tooltip))

        # Collapse toggle
        self._toggle_btn = ctk.CTkButton(
            self, text='◀' if not self._collapsed else '▶',
            width=32, height=24, fg_color='transparent',
            hover_color=T.COLORS['surface_c_high'],
            text_color=T.COLORS['on_surface_var'],
            font=T.TYPE['body'],
            command=self._toggle)
        self._toggle_btn.pack(side='bottom', pady=14)

    def _add_item(self, key, icon, label, tooltip):
        item = SidebarItem(self, icon, label,
                           lambda k=key: self._on_select(k),
                           collapsed=self._collapsed)
        item.pack(fill='x', padx=10, pady=2)
        Tooltip(item, label if self._collapsed else tooltip)
        self._items[key] = item

    def _toggle(self):
        self._collapsed = not self._collapsed
        w = self.COLLAPSED_W if self._collapsed else self.EXPANDED_W
        self.configure(width=w)
        for item in self._items.values():
            item.set_collapsed(self._collapsed)
        self._toggle_btn.configure(text='◀' if not self._collapsed else '▶')
        if self._collapsed:
            self._logo_lbl.configure(text='G')
            self._sub_lbl.configure(text='')
        else:
            self._logo_lbl.configure(text='GRK')
            self._sub_lbl.configure(text='Disk Master Pro')
        if self._on_collapse_change:
            self._on_collapse_change(self._collapsed)

    def select(self, key):
        if key not in self._items:
            return
        if self._current and self._current in self._items:
            self._items[self._current].set_selected(False)
        self._items[key].set_selected(True)
        self._current = key


# =============================================================
#   Activity Dock
# =============================================================

class OperationCard(ctk.CTkFrame):
    """Single operation row inside the dock."""
    _STATUS_ICONS  = {'running': '▶', 'paused': '⏸', 'done': '✓',
                       'error': '✕', 'cancelled': '⊘'}
    _STATUS_COLORS = {'running': T.COLORS['primary'],
                       'paused':  T.COLORS['warning'],
                       'done':    T.COLORS['success'],
                       'error':   T.COLORS['error'],
                       'cancelled': T.COLORS['on_surface_var']}

    def __init__(self, parent, op: Operation, on_dismiss):
        super().__init__(parent, fg_color=T.COLORS['surface_c'],
                         corner_radius=T.RADIUS['md'])
        self.op = op
        self._on_dismiss = on_dismiss
        self._build()
        self.refresh()

    def _build(self):
        top = ctk.CTkFrame(self, fg_color='transparent')
        top.pack(fill='x', padx=12, pady=(8, 2))

        self._icon_lbl = ctk.CTkLabel(top, text='▶',
                                       font=T.TYPE['subtitle'],
                                       text_color=T.COLORS['primary'],
                                       width=22)
        self._icon_lbl.pack(side='left', padx=(0, 6))

        self._name_lbl = ctk.CTkLabel(top, text=self.op.name,
                                       font=T.TYPE['subtitle'],
                                       text_color=T.COLORS['on_surface'],
                                       anchor='w')
        self._name_lbl.pack(side='left', fill='x', expand=True)

        self._dismiss_btn = ctk.CTkButton(top, text='⌫', width=24, height=22,
                                            fg_color='transparent',
                                            hover_color=T.COLORS['surface_c_high'],
                                            text_color=T.COLORS['on_surface_var'],
                                            font=T.TYPE['body'],
                                            command=self._on_dismiss)
        # packed conditionally in refresh()

        if self.op.on_cancel:
            self._cancel_btn = ctk.CTkButton(top, text='✕', width=24, height=22,
                                               fg_color='transparent',
                                               hover_color=T.COLORS['error_container'],
                                               text_color=T.COLORS['on_surface_var'],
                                               font=T.TYPE['body'],
                                               command=self.op.on_cancel)
            self._cancel_btn.pack(side='right', padx=2)
        else:
            self._cancel_btn = None

        self._progress = ctk.CTkProgressBar(self, height=4,
                                              progress_color=T.COLORS['primary'],
                                              fg_color=T.COLORS['surface_c_high'])
        self._progress.pack(fill='x', padx=12, pady=2)

        self._status_lbl = ctk.CTkLabel(self, text='',
                                          font=T.TYPE['caption'],
                                          text_color=T.COLORS['on_surface_var'],
                                          anchor='w')
        self._status_lbl.pack(fill='x', padx=12, pady=(0, 8))

    def refresh(self):
        op = self.op
        self._icon_lbl.configure(
            text=self._STATUS_ICONS.get(op.status, '?'),
            text_color=self._STATUS_COLORS.get(op.status, T.COLORS['on_surface_var']))
        self._progress.set(op.progress)
        if op.status == 'running':
            pct = int(op.progress * 100)
            eta = f' · ETA {_fmt_duration(op.eta)}' if op.eta else ''
            txt = f'{pct}%  {op.message or ""}{eta}'.strip()
            self._progress.configure(progress_color=T.COLORS['primary'])
        elif op.status == 'paused':
            txt = f'Pausada — {op.message or ""}'
            self._progress.configure(progress_color=T.COLORS['warning'])
        elif op.status == 'done':
            txt = op.message or 'Completado'
            self._progress.configure(progress_color=T.COLORS['success'])
        elif op.status == 'error':
            txt = op.message or 'Error'
            self._progress.configure(progress_color=T.COLORS['error'])
        else:
            txt = op.message or 'Cancelado'
        self._status_lbl.configure(text=txt)
        # Show dismiss only on terminal states
        if op.status in ('done', 'error', 'cancelled'):
            if not self._dismiss_btn.winfo_ismapped():
                self._dismiss_btn.pack(side='right', padx=2, before=self._cancel_btn)
            if self._cancel_btn:
                self._cancel_btn.pack_forget()


class ActivityDock(ctk.CTkFrame):
    COLLAPSED_H = 44
    EXPANDED_H  = 220

    def __init__(self, parent, op_manager: OperationManager, settings: SettingsManager):
        super().__init__(parent, fg_color=T.COLORS['surface_c_low'],
                         corner_radius=0,
                         height=self.COLLAPSED_H if settings.get('dock_collapsed') else self.EXPANDED_H)
        self.pack_propagate(False)
        self._op = op_manager
        self._settings = settings
        self._collapsed = settings.get('dock_collapsed', False)
        self._cards: dict[str, OperationCard] = {}
        self._build()
        self._op.add_listener(self._on_op_event)

    def _build(self):
        # Header
        hdr = ctk.CTkFrame(self, fg_color=T.COLORS['surface_c'],
                            corner_radius=0, height=self.COLLAPSED_H)
        hdr.pack(fill='x', side='top')
        hdr.pack_propagate(False)

        ctk.CTkLabel(hdr, text='⚡ Operaciones',
                     font=T.TYPE['subtitle'],
                     text_color=T.COLORS['on_surface']).pack(side='left', padx=12, pady=10)

        self._count_badge = ctk.CTkLabel(hdr, text='0',
                                          font=T.TYPE['caption'],
                                          text_color=T.COLORS['on_primary_container'],
                                          fg_color=T.COLORS['primary_container'],
                                          corner_radius=T.RADIUS['full'],
                                          width=28, height=20)
        self._count_badge.pack(side='left', padx=(0, 10), pady=10)

        self._toggle_btn = ctk.CTkButton(hdr,
                                          text='▾' if not self._collapsed else '▴',
                                          width=32, height=24,
                                          fg_color='transparent',
                                          hover_color=T.COLORS['surface_c_high'],
                                          text_color=T.COLORS['on_surface_var'],
                                          font=T.TYPE['body'],
                                          command=self._toggle)
        self._toggle_btn.pack(side='right', padx=12)

        clear_btn = ctk.CTkButton(hdr, text='Limpiar completadas',
                                    width=160, height=24,
                                    fg_color='transparent',
                                    hover_color=T.COLORS['surface_c_high'],
                                    text_color=T.COLORS['on_surface_var'],
                                    font=T.TYPE['caption'],
                                    command=self._clear_completed)
        clear_btn.pack(side='right', padx=4)

        # Body (scrollable)
        self._body = ctk.CTkScrollableFrame(self,
                                              fg_color=T.COLORS['surface_c_lowest'],
                                              corner_radius=0)
        self._body.pack(fill='both', expand=True)
        self._empty_lbl = ctk.CTkLabel(self._body,
                                        text='Sin operaciones activas — empieza un escaneo, clonado o borrado para verlo aquí',
                                        font=T.TYPE['caption'],
                                        text_color=T.COLORS['on_surface_var'])
        self._empty_lbl.pack(pady=24)

        if self._collapsed:
            self._body.pack_forget()

    def _toggle(self):
        self._collapsed = not self._collapsed
        self._settings.set('dock_collapsed', self._collapsed)
        self._toggle_btn.configure(text='▾' if not self._collapsed else '▴')
        h = self.COLLAPSED_H if self._collapsed else self.EXPANDED_H
        self.configure(height=h)
        if self._collapsed:
            self._body.pack_forget()
        else:
            self._body.pack(fill='both', expand=True)

    def _on_op_event(self, event, op):
        # Marshal to UI thread
        try:
            self.after(0, lambda: self._handle(event, op))
        except Exception:
            pass

    def _handle(self, event, op):
        if event == 'add':
            self._add_card(op)
        elif event == 'update':
            card = self._cards.get(op.id)
            if card:
                card.refresh()
        elif event == 'remove':
            card = self._cards.pop(op.id, None)
            if card:
                card.destroy()
        self._update_count()
        self._update_empty()

    def _add_card(self, op):
        card = OperationCard(self._body, op, on_dismiss=lambda: self._op.remove(op.id))
        card.pack(fill='x', padx=8, pady=4)
        self._cards[op.id] = card

    def _clear_completed(self):
        for op_id, card in list(self._cards.items()):
            if card.op.status in ('done', 'error', 'cancelled'):
                self._op.remove(op_id)

    def _update_count(self):
        running = sum(1 for c in self._cards.values() if c.op.status == 'running')
        self._count_badge.configure(text=str(running))

    def _update_empty(self):
        if self._cards:
            self._empty_lbl.pack_forget()
        else:
            self._empty_lbl.pack(pady=24)


# =============================================================
#   Status bar
# =============================================================

class StatusBar(ctk.CTkFrame):
    def __init__(self, parent):
        super().__init__(parent, fg_color=T.COLORS['surface_c'],
                         corner_radius=0, height=28)
        self.pack_propagate(False)
        self._build()
        self._update_loop()

    def _build(self):
        self._disks_lbl = ctk.CTkLabel(self, text='⏳ Detectando discos…',
                                         font=T.TYPE['caption'],
                                         text_color=T.COLORS['on_surface_var'])
        self._disks_lbl.pack(side='left', padx=14)

        ctk.CTkFrame(self, width=1, fg_color=T.COLORS['outline_var']).pack(side='left', fill='y', padx=4, pady=4)

        admin = _is_admin()
        admin_text = '🛡 Admin' if admin else '⚠ Sin admin (limitado)'
        admin_color = T.COLORS['success'] if admin else T.COLORS['warning']
        ctk.CTkLabel(self, text=admin_text, font=T.TYPE['caption'],
                     text_color=admin_color).pack(side='left', padx=14)

        # Right side
        py = sys.version_info
        ctk.CTkLabel(self,
                     text=f'Python {py.major}.{py.minor}.{py.micro}',
                     font=T.TYPE['caption'],
                     text_color=T.COLORS['on_surface_var']).pack(side='right', padx=14)

        ctk.CTkFrame(self, width=1, fg_color=T.COLORS['outline_var']).pack(side='right', fill='y', padx=4, pady=4)

        self._mem_lbl = ctk.CTkLabel(self, text='Mem ?',
                                       font=T.TYPE['caption'],
                                       text_color=T.COLORS['on_surface_var'])
        self._mem_lbl.pack(side='right', padx=14)

    def _update_loop(self):
        try:
            import psutil
            mb = psutil.Process().memory_info().rss / (1024 * 1024)
            self._mem_lbl.configure(text=f'Mem {mb:.0f} MB')
        except Exception:
            self._mem_lbl.configure(text='Mem ?')
        self.after(2000, self._update_loop)

    def set_disks(self, count: int, total_bytes: int):
        cap = _fmt_size(total_bytes) if total_bytes else '—'
        self._disks_lbl.configure(text=f'💾 {count} discos · {cap}')


# =============================================================
#   Section header / placeholder content
# =============================================================

class SectionHeader(ctk.CTkFrame):
    def __init__(self, parent):
        super().__init__(parent, fg_color=T.COLORS['surface'], corner_radius=0,
                         height=72)
        self.pack_propagate(False)
        self._build()

    def _build(self):
        wrap = ctk.CTkFrame(self, fg_color='transparent')
        wrap.pack(fill='both', expand=True, padx=24, pady=14)

        self._title = ctk.CTkLabel(wrap, text='', font=T.TYPE['headline'],
                                    text_color=T.COLORS['on_surface'], anchor='w')
        self._title.pack(side='left')
        self._subtitle = ctk.CTkLabel(wrap, text='', font=T.TYPE['body'],
                                       text_color=T.COLORS['on_surface_var'],
                                       anchor='w')
        self._subtitle.pack(side='left', padx=14)

    def set(self, icon, title, subtitle):
        self._title.configure(text=f'{icon}  {title}')
        self._subtitle.configure(text=subtitle)


class PlaceholderView(ctk.CTkFrame):
    """Shown by sections that aren't implemented yet."""

    def __init__(self, parent, *, icon: str, title: str, body: str,
                 phase: str, hint: str = ''):
        super().__init__(parent, fg_color=T.COLORS['surface'], corner_radius=0)
        self._build(icon, title, body, phase, hint)

    def _build(self, icon, title, body, phase, hint):
        # Centered card
        outer = ctk.CTkFrame(self, fg_color='transparent')
        outer.place(relx=0.5, rely=0.5, anchor='center')

        card = ctk.CTkFrame(outer, fg_color=T.COLORS['surface_c_low'],
                              corner_radius=T.RADIUS['lg'])
        card.pack(padx=40, pady=40)

        ctk.CTkLabel(card, text=icon,
                     font=(T.FONT_FAMILY, 48),
                     text_color=T.COLORS['primary']).pack(padx=80, pady=(40, 8))
        ctk.CTkLabel(card, text=title,
                     font=T.TYPE['display'],
                     text_color=T.COLORS['on_surface']).pack(pady=(0, 12))

        # Phase badge
        badge = ctk.CTkLabel(card, text=phase,
                              font=T.TYPE['label'],
                              text_color=T.COLORS['on_primary_container'],
                              fg_color=T.COLORS['primary_container'],
                              corner_radius=T.RADIUS['full'],
                              padx=14, pady=4)
        badge.pack(pady=(0, 18))

        ctk.CTkLabel(card, text=body,
                     font=T.TYPE['body'],
                     text_color=T.COLORS['on_surface_var'],
                     wraplength=520, justify='center').pack(padx=60, pady=(0, 18))

        if hint:
            ctk.CTkFrame(card, height=1, fg_color=T.COLORS['outline_var']).pack(fill='x', padx=40, pady=12)
            ctk.CTkLabel(card, text=hint,
                         font=T.TYPE['caption'],
                         text_color=T.COLORS['on_surface_var'],
                         wraplength=520, justify='center').pack(padx=60, pady=(0, 36))


# =============================================================
#   Settings & Help section views (real, even in P1)
# =============================================================

class SettingsView(ctk.CTkFrame):
    def __init__(self, parent, settings: SettingsManager, op_manager: OperationManager):
        super().__init__(parent, fg_color=T.COLORS['surface'], corner_radius=0)
        self._settings = settings
        self._op = op_manager
        self._build()

    def _build(self):
        scroll = ctk.CTkScrollableFrame(self, fg_color=T.COLORS['surface'],
                                          corner_radius=0)
        scroll.pack(fill='both', expand=True, padx=24, pady=16)

        # Mode card
        mode_card = self._card(scroll, 'Modo de uso',
                                'Principiante muestra solo las acciones más comunes. '
                                'Avanzado expone todo.')
        mode_var = ctk.StringVar(value=self._settings.get('mode'))

        def _on_mode():
            self._settings.set('mode', mode_var.get())
            self._op.toast(f'Modo cambiado: {mode_var.get()}', kind='info')

        rb_row = ctk.CTkFrame(mode_card, fg_color='transparent')
        rb_row.pack(anchor='w', padx=16, pady=(0, 16))
        for v, lbl in [('beginner', '🌱 Principiante'), ('advanced', '⚡ Avanzado')]:
            ctk.CTkRadioButton(rb_row, text=lbl, variable=mode_var, value=v,
                               font=T.TYPE['body'],
                               text_color=T.COLORS['on_surface'],
                               command=_on_mode).pack(side='left', padx=8)

        # Theme picker
        theme_card = self._card(scroll, 'Tema',
                                 'Se aplica al instante; reinicia para un repintado '
                                 'completo. Material 3 con tres variantes.')
        theme_var = ctk.StringVar(value=self._settings.get('theme', 'dark'))

        def _on_theme():
            new = theme_var.get()
            cur = self._settings.get('theme', 'dark')
            self._settings.set('theme', new)
            if new != cur:
                T.apply_theme_live(new, self.winfo_toplevel())
                self._op.toast(
                    f'Tema {new} aplicado · reinicia para un repintado completo.',
                    kind='info')

        opts = [('dark',          '🌙  Oscuro'),
                ('light',         '☀  Claro'),
                ('high_contrast', '◐  Alto contraste')]
        rb_row = ctk.CTkFrame(theme_card, fg_color='transparent')
        rb_row.pack(anchor='w', padx=16, pady=(0, 16))
        for v, lbl in opts:
            ctk.CTkRadioButton(rb_row, text=lbl, variable=theme_var, value=v,
                               font=T.TYPE['body'],
                               text_color=T.COLORS['on_surface'],
                               radiobutton_width=14, radiobutton_height=14,
                               command=_on_theme).pack(side='left', padx=8)
        ctk.CTkLabel(theme_card,
                     text=f'Tema activo en esta sesión: {T.ACTIVE_THEME}',
                     font=T.TYPE['caption'],
                     text_color=T.COLORS['outline']).pack(anchor='w',
                                                             padx=16, pady=(0, 16))

        # Language picker
        lang_card = self._card(scroll, i18n.t('Idioma'),
                                'Se aplica al reiniciar la app.')
        lang_var = ctk.StringVar(value=self._settings.get('language', 'es'))

        def _on_lang():
            new = lang_var.get()
            cur = self._settings.get('language', 'es')
            self._settings.set('language', new)
            if new != cur:
                self._op.toast(
                    f'Idioma «{new}» guardado · reinicia para aplicarlo.',
                    kind='info')

        lrow = ctk.CTkFrame(lang_card, fg_color='transparent')
        lrow.pack(anchor='w', padx=16, pady=(0, 16))
        for v, lbl in [('es', '🇪🇸  Español'), ('en', '🇬🇧  English')]:
            ctk.CTkRadioButton(lrow, text=lbl, variable=lang_var, value=v,
                               font=T.TYPE['body'],
                               text_color=T.COLORS['on_surface'],
                               radiobutton_width=14, radiobutton_height=14,
                               command=_on_lang).pack(side='left', padx=8)

        # Storage card
        store_card = self._card(scroll, 'Almacenamiento de configuración', '')
        ctk.CTkLabel(store_card, text=SETTINGS_PATH,
                     font=T.TYPE['mono'],
                     text_color=T.COLORS['on_surface_var']).pack(anchor='w', padx=16, pady=(0, 16))

        # Reset
        reset_card = self._card(scroll, 'Restablecer', '')
        ctk.CTkButton(reset_card, text='Restablecer ajustes a valores por defecto',
                      width=280, height=32,
                      fg_color=T.COLORS['error_container'],
                      hover_color=T.COLORS['error'],
                      text_color=T.COLORS['on_error_container'],
                      font=T.TYPE['body'],
                      command=self._reset).pack(anchor='w', padx=16, pady=(0, 16))

    def _card(self, parent, title, body):
        c = ctk.CTkFrame(parent, fg_color=T.COLORS['surface_c_low'],
                          corner_radius=T.RADIUS['lg'])
        c.pack(fill='x', pady=8)
        ctk.CTkLabel(c, text=title, font=T.TYPE['title'],
                     text_color=T.COLORS['on_surface']).pack(anchor='w', padx=16, pady=(14, 4))
        if body:
            ctk.CTkLabel(c, text=body, font=T.TYPE['body'],
                         text_color=T.COLORS['on_surface_var'],
                         wraplength=720, justify='left').pack(anchor='w', padx=16, pady=(0, 12))
        return c

    def _reset(self):
        for k, v in DEFAULTS.items():
            self._settings.set(k, v)
        self._op.toast('Ajustes restablecidos. Reinicia para aplicar todos los cambios.', kind='info')


class HelpView(ctk.CTkFrame):
    SHORTCUTS = [
        ('Ctrl+1 .. Ctrl+5', 'Saltar a sección (Discos, Salud, Forense, USB, Linux)'),
        ('Ctrl+,',           'Configuración'),
        ('F1',               'Esta pantalla de ayuda'),
        ('Ctrl+K',           'Command Palette'),
        ('Ctrl+R',           'Refrescar discos'),
        ('Esc',              'Cerrar panel actual'),
        ('Ctrl+W / Ctrl+Q',  'Cerrar la app (cancela operaciones activas primero)'),
        ('Alt+F4',           'Cerrar (mismo flujo que Ctrl+W)'),
    ]

    def __init__(self, parent):
        super().__init__(parent, fg_color=T.COLORS['surface'], corner_radius=0)
        self._build()

    def _build(self):
        scroll = ctk.CTkScrollableFrame(self, fg_color=T.COLORS['surface'],
                                          corner_radius=0)
        scroll.pack(fill='both', expand=True, padx=24, pady=16)

        # Shortcuts card
        sc_card = ctk.CTkFrame(scroll, fg_color=T.COLORS['surface_c_low'],
                                 corner_radius=T.RADIUS['lg'])
        sc_card.pack(fill='x', pady=8)
        ctk.CTkLabel(sc_card, text='⌨ Atajos de teclado', font=T.TYPE['title'],
                     text_color=T.COLORS['on_surface']).pack(anchor='w', padx=16, pady=(14, 8))
        for keys, desc in self.SHORTCUTS:
            row = ctk.CTkFrame(sc_card, fg_color='transparent')
            row.pack(fill='x', padx=16, pady=2)
            ctk.CTkLabel(row, text=keys, font=T.TYPE['mono'],
                         text_color=T.COLORS['primary'],
                         width=160, anchor='w').pack(side='left')
            ctk.CTkLabel(row, text=desc, font=T.TYPE['body'],
                         text_color=T.COLORS['on_surface_var'],
                         anchor='w').pack(side='left', fill='x', expand=True)
        ctk.CTkLabel(sc_card, text='', height=8).pack()

        # Phase status
        ph_card = ctk.CTkFrame(scroll, fg_color=T.COLORS['surface_c_low'],
                                 corner_radius=T.RADIUS['lg'])
        ph_card.pack(fill='x', pady=8)
        ctk.CTkLabel(ph_card, text='🛣  Roadmap del rediseño', font=T.TYPE['title'],
                     text_color=T.COLORS['on_surface']).pack(anchor='w', padx=16, pady=(14, 8))
        roadmap = [
            ('✓', 'Fase 1', 'Esqueleto: shell, sidebar M3, dock, status bar, persistencia'),
            ('✓', 'Fase 2', 'Discos: master-detail con Inspector y particiones'),
            ('✓', 'Fase 3', 'Forense unificado: Carving + Hex + Imágenes + Historial'),
            ('✓', 'Fase 4', 'Operaciones avanzadas (wipe, migrate, create/resize partition)'),
            ('✓', 'Fase 5', 'USB Booteable + Linux Prep como steppers horizontales'),
            ('✓', 'Fase 6', 'Pulido: Command Palette, toasts flotantes, 3 temas, galería, hex search/bookmarks'),
        ]
        for mark, ph, desc in roadmap:
            row = ctk.CTkFrame(ph_card, fg_color='transparent')
            row.pack(fill='x', padx=16, pady=2)
            color = T.COLORS['success'] if mark == '✓' else T.COLORS['on_surface_var']
            ctk.CTkLabel(row, text=mark, font=T.TYPE['body_bold'],
                         text_color=color, width=24, anchor='w').pack(side='left')
            ctk.CTkLabel(row, text=ph, font=T.TYPE['body_bold'],
                         text_color=T.COLORS['on_surface'],
                         width=80, anchor='w').pack(side='left')
            ctk.CTkLabel(row, text=desc, font=T.TYPE['body'],
                         text_color=T.COLORS['on_surface_var'],
                         anchor='w').pack(side='left', fill='x', expand=True)
        ctk.CTkLabel(ph_card, text='', height=8).pack()

        # Classic mode hint
        legacy_card = ctk.CTkFrame(scroll, fg_color=T.COLORS['surface_c_low'],
                                    corner_radius=T.RADIUS['lg'])
        legacy_card.pack(fill='x', pady=8)
        ctk.CTkLabel(legacy_card, text='💼  Vista clásica',
                     font=T.TYPE['title'],
                     text_color=T.COLORS['on_surface']).pack(anchor='w', padx=16, pady=(14, 4))
        ctk.CTkLabel(legacy_card,
                     text=('Mientras completamos las fases puedes usar la UI v1 con todas '
                           'las funciones operativas. Lánzala desde una terminal con:'),
                     font=T.TYPE['body'],
                     text_color=T.COLORS['on_surface_var'],
                     wraplength=720, justify='left').pack(anchor='w', padx=16, pady=(0, 8))
        ctk.CTkLabel(legacy_card, text='python main.py --classic',
                     font=T.TYPE['mono'],
                     text_color=T.COLORS['primary'],
                     fg_color=T.COLORS['surface_c'],
                     corner_radius=T.RADIUS['sm'],
                     padx=12, pady=6).pack(anchor='w', padx=16, pady=(0, 12))
        ctk.CTkLabel(legacy_card,
                     text=('o `run_as_admin.bat --classic` para lanzarla con privilegios.\n'
                           'Las funciones se irán migrando al nuevo shell en fases futuras '
                           'sin perder ninguna.'),
                     font=T.TYPE['caption'],
                     text_color=T.COLORS['on_surface_var'],
                     wraplength=720, justify='left').pack(anchor='w', padx=16, pady=(0, 14))


# =============================================================
#   Command Palette stub
# =============================================================

class CommandPaletteStub(ctk.CTkToplevel):
    def __init__(self, parent):
        super().__init__(parent)
        self.title('Command Palette')
        self.geometry('560x320+%d+%d' % (parent.winfo_rootx() + 200, parent.winfo_rooty() + 120))
        self.configure(fg_color=T.COLORS['surface_c_high'])
        self.transient(parent)
        self.grab_set()
        self.bind('<Escape>', lambda e: self.destroy())

        ctk.CTkLabel(self, text='⌘  Command Palette',
                     font=T.TYPE['headline'],
                     text_color=T.COLORS['on_surface']).pack(pady=(28, 8))
        ctk.CTkLabel(self, text='Buscador global de acciones, discos y configuración.',
                     font=T.TYPE['body'],
                     text_color=T.COLORS['on_surface_var']).pack(pady=(0, 16))
        ctk.CTkLabel(self, text='Próximamente — Fase 6',
                     font=T.TYPE['label'],
                     text_color=T.COLORS['on_primary_container'],
                     fg_color=T.COLORS['primary_container'],
                     corner_radius=T.RADIUS['full'],
                     padx=14, pady=4).pack(pady=8)
        ctk.CTkLabel(self,
                     text='Por ahora usa los atajos:\nCtrl+1..5 para secciones · F1 para ayuda · Esc para cerrar.',
                     font=T.TYPE['body'],
                     text_color=T.COLORS['on_surface_var'],
                     justify='center').pack(pady=24)
        ctk.CTkButton(self, text='Cerrar',
                      width=120, height=32,
                      fg_color=T.COLORS['primary_container'],
                      text_color=T.COLORS['on_primary_container'],
                      hover_color=T.COLORS['primary'],
                      command=self.destroy).pack(pady=12)


# =============================================================
#   Main app
# =============================================================

# Section metadata for headers / placeholders
SECTION_META = {
    'disks': dict(
        icon='📀', title='Discos y particiones',
        subtitle='Selecciona una unidad para ver Resumen · Particiones · S.M.A.R.T. · Estadísticas',
        body='', phase=''),
    'health': dict(
        icon='❤', title='Salud — S.M.A.R.T.',
        subtitle='Resumen agregado y métricas por disco',
        body='', phase=''),
    'forensics': dict(
        icon='🔬', title='Forense',
        subtitle='Recuperación · Inspector Hex · Imágenes de disco · Historial',
        body='', phase=''),
    'usb': dict(
        icon='💿', title='USB Booteable',
        subtitle='Selecciona ISO + USB · Configura · Graba',
        body='', phase=''),
    'linux': dict(
        icon='🐧', title='Linux Prep',
        subtitle='Distro · Sistema · Particiones · Instalación',
        body='', phase=''),
}


class GRKApp(ctk.CTk):
    def __init__(self):
        super().__init__()

        # Pre-init plumbing
        self.settings = SettingsManager()
        # Apply theme BEFORE anything is built — CTk widgets capture colors at
        # construction so live re-themeing is not possible.
        i18n.set_language(self.settings.get('language', 'es'))
        T.apply_theme(self.settings.get('theme', 'dark'))
        self.ops = OperationManager()

        # Window setup
        self.title('GRK Disk Master Pro')
        self.geometry(self.settings.get('window_geometry'))
        self.minsize(1100, 720)
        self.configure(fg_color=T.COLORS['surface'])
        try:
            T.apply_ttk_theme(self)
        except Exception:
            pass

        # Layout grid
        self.grid_columnconfigure(0, weight=0)  # sidebar
        self.grid_columnconfigure(1, weight=1)  # content
        self.grid_rowconfigure(0, weight=1)     # main area
        self.grid_rowconfigure(1, weight=0)     # dock
        self.grid_rowconfigure(2, weight=0)     # status bar

        # Sidebar
        self.sidebar = Sidebar(self,
                                on_select=self._show_section,
                                on_collapse_change=self._on_sidebar_collapse,
                                collapsed=self.settings.get('sidebar_collapsed'))
        self.sidebar.grid(row=0, column=0, sticky='nsew')

        # Content area (header + body)
        self.content_outer = ctk.CTkFrame(self, fg_color=T.COLORS['surface'],
                                            corner_radius=0)
        self.content_outer.grid(row=0, column=1, sticky='nsew')
        self.content_outer.grid_columnconfigure(0, weight=1)
        self.content_outer.grid_rowconfigure(1, weight=1)

        self.section_header = SectionHeader(self.content_outer)
        self.section_header.grid(row=0, column=0, sticky='ew')

        self.body = ctk.CTkFrame(self.content_outer, fg_color=T.COLORS['surface'],
                                  corner_radius=0)
        self.body.grid(row=1, column=0, sticky='nsew')
        self.body.grid_columnconfigure(0, weight=1)
        self.body.grid_rowconfigure(0, weight=1)

        # Activity dock
        self.dock = ActivityDock(self, self.ops, self.settings)
        self.dock.grid(row=1, column=0, columnspan=2, sticky='ew')

        # Status bar
        self.status = StatusBar(self)
        self.status.grid(row=2, column=0, columnspan=2, sticky='ew')

        # Floating toast manager (Phase 6) — routed via OperationManager.toast()
        try:
            from toasts import ToastManager
            self.toasts = ToastManager(self)
            self.ops.attach_toast_manager(self.toasts)
        except Exception:
            self.toasts = None

        # Shortcuts
        self._bind_shortcuts()

        # Initial section
        last = self.settings.get('last_section')
        self._show_section(last if last in SECTION_META or last in ('settings', 'help') else 'disks')

        # Welcome event
        self.after(400, lambda: self.ops.toast(
            '👋 Bienvenido a GRK Disk Master Pro v2 — Fase 1 (esqueleto)', kind='info'))

        # Async disk count for status bar
        threading.Thread(target=self._refresh_disks_status, daemon=True).start()

        # Save geometry on close
        self.protocol('WM_DELETE_WINDOW', self._on_close)

    # ---- shortcuts -----
    def _bind_shortcuts(self):
        sec_keys = ['disks', 'health', 'forensics', 'usb', 'linux']
        for i, key in enumerate(sec_keys, start=1):
            self.bind_all(f'<Control-Key-{i}>', lambda e, k=key: self._show_section(k))
        self.bind_all('<Control-comma>', lambda e: self._show_section('settings'))
        self.bind_all('<F1>',             lambda e: self._show_section('help'))
        self.bind_all('<Control-k>',      lambda e: self._open_palette())
        self.bind_all('<Control-K>',      lambda e: self._open_palette())
        self.bind_all('<Control-r>',      lambda e: self._refresh())
        self.bind_all('<Escape>',         lambda e: self._on_escape())
        # Close shortcuts — both route through the graceful shutdown path
        self.bind_all('<Control-w>',      self._on_close)
        self.bind_all('<Control-q>',      self._on_close)

    def _on_escape(self):
        # Reserved for closing in-section panels in future phases.
        pass

    def _open_palette(self):
        try:
            from palette import CommandPalette
            CommandPalette(self, self._build_command_index())
        except Exception:
            CommandPaletteStub(self)

    def _build_command_index(self):
        """Build the searchable list shown in the Command Palette."""
        from palette import Command
        cmds = []
        # Sections
        for key, icon, label, sub in SECTIONS:
            cmds.append(Command(key=f'goto:{key}', icon=icon,
                                  title=f'Ir a: {label}',
                                  subtitle=sub, category='Navegación',
                                  action=lambda k=key: self._show_section(k)))
        for key, icon, label, sub in UTIL_SECTIONS:
            cmds.append(Command(key=f'goto:{key}', icon=icon,
                                  title=f'Abrir {label}',
                                  subtitle=sub, category='Navegación',
                                  action=lambda k=key: self._show_section(k)))
        # Quick goto for forensics tabs
        forensics_tabs = [('recover',  '🔬', 'Recuperar archivos', 'Forense'),
                            ('hex',      '🔍', 'Inspector Hex', 'Forense'),
                            ('images',   '💾', 'Imágenes de disco', 'Forense'),
                            ('history',  '📜', 'Historial forense', 'Forense')]
        for tab_key, icon, title, cat in forensics_tabs:
            cmds.append(Command(key=f'forense:{tab_key}', icon=icon,
                                  title=title,
                                  subtitle=f'Sección Forense → {title}',
                                  category=cat,
                                  action=lambda tk=tab_key: self._goto_forensics_tab(tk)))
        # Theme switches
        for theme_key, theme_label in [('dark', 'Tema oscuro'),
                                          ('light', 'Tema claro'),
                                          ('high_contrast', 'Alto contraste')]:
            cmds.append(Command(key=f'theme:{theme_key}', icon='🎨',
                                  title=theme_label,
                                  subtitle='Persistente · requiere reiniciar',
                                  category='Configuración',
                                  action=lambda t=theme_key: self._set_theme(t)))
        # Mode toggle
        cmds.append(Command(key='mode:beginner', icon='🌱',
                              title='Modo Principiante',
                              subtitle='Solo acciones comunes',
                              category='Configuración',
                              action=lambda: (self.settings.set('mode', 'beginner'),
                                                self.ops.toast('Modo: Principiante', kind='success'))))
        cmds.append(Command(key='mode:advanced', icon='⚡',
                              title='Modo Avanzado',
                              subtitle='Todas las acciones',
                              category='Configuración',
                              action=lambda: (self.settings.set('mode', 'advanced'),
                                                self.ops.toast('Modo: Avanzado', kind='success'))))
        # Global actions
        cmds.append(Command(key='action:refresh', icon='↻',
                              title='Refrescar discos',
                              subtitle='Re-enumerar y actualizar el status bar',
                              category='Acción', action=self._refresh))
        cmds.append(Command(key='action:open_settings_dir', icon='📁',
                              title='Abrir carpeta de configuración',
                              subtitle=os.path.dirname(SETTINGS_PATH),
                              category='Acción',
                              action=lambda: self._open_path(os.path.dirname(SETTINGS_PATH))))
        return cmds

    def _goto_forensics_tab(self, tab_key):
        self._show_section('forensics')
        # The forensics view exposes its tab keys; navigate after a tick to
        # ensure the section is built.
        def _go():
            view = self._section_cache.get('forensics')
            if view and hasattr(view, '_show_tab'):
                view._show_tab(tab_key)
        self.after(80, _go)

    def _set_theme(self, theme_key):
        prev = self.settings.get('theme', 'dark')
        self.settings.set('theme', theme_key)
        if prev == theme_key:
            self.ops.toast(f'Tema ya activo: {theme_key}', kind='info')
            return
        T.apply_theme_live(theme_key, self)
        self.ops.toast(
            f'Tema {theme_key} aplicado · reinicia para un repintado completo.',
            kind='info')

    def _open_path(self, path):
        try:
            os.startfile(path)
        except Exception:
            self.ops.toast(f'No se pudo abrir: {path}', kind='warning')

    def _refresh(self):
        self.ops.toast('Refrescando estado del sistema…', kind='info')
        threading.Thread(target=self._refresh_disks_status, daemon=True).start()

    # ---- section dispatch -----
    def _show_section(self, key: str):
        # Section views are cached so state (in-progress scans, selections,
        # cached disk data) survives navigation. We just hide the previous
        # view and show the requested one. Placeholder sections are recreated
        # each time since they're cheap.

        if not hasattr(self, '_section_cache'):
            self._section_cache: dict = {}

        # Build (or reuse) the view
        if key not in self._section_cache:
            view = self._build_section(key)
            if view is None:
                return
            self._section_cache[key] = view

        # Update header
        meta = self._section_meta(key)
        self.section_header.set(meta['icon'], meta['title'], meta['subtitle'])

        # Hide all cached views, show the chosen one
        for v in self._section_cache.values():
            try:
                v.grid_forget()
            except Exception:
                pass
        self._section_cache[key].grid(row=0, column=0, sticky='nsew')

        self.sidebar.select(key)
        self.settings.set('last_section', key)

    def _section_meta(self, key: str) -> dict:
        if key in SECTION_META:
            return SECTION_META[key]
        if key == 'settings':
            return dict(icon='⚙', title='Configuración',
                        subtitle='Tema · modo · preferencias persistentes')
        if key == 'help':
            return dict(icon='❓', title='Ayuda',
                        subtitle='Atajos de teclado · roadmap · vista clásica')
        return dict(icon='', title='', subtitle='')

    def _build_section(self, key: str):
        """Lazily create a section view. Heavy imports happen here, not at startup."""
        if key == 'disks':
            from disks_view import DiskSectionView
            return DiskSectionView(self.body, self.ops, self.settings)
        if key == 'health':
            from disks_view import HealthSectionView
            return HealthSectionView(self.body, self.ops, self.settings)
        if key == 'forensics':
            from forensics_view import ForensicsSectionView
            return ForensicsSectionView(self.body, self.ops, self.settings)
        if key == 'usb':
            from usb_view import UsbSectionView
            return UsbSectionView(self.body, self.ops, self.settings)
        if key == 'linux':
            from linux_view import LinuxSectionView
            return LinuxSectionView(self.body, self.ops, self.settings,
                                       navigate_to=self._show_section)
        if key in SECTION_META:
            meta = SECTION_META[key]
            return PlaceholderView(self.body,
                                    icon=meta['icon'],
                                    title=meta['title'],
                                    body=meta['body'] or '',
                                    phase=meta['phase'] or '')
        if key == 'settings':
            return SettingsView(self.body, self.settings, self.ops)
        if key == 'help':
            return HelpView(self.body)
        return None

    def _on_sidebar_collapse(self, collapsed):
        self.settings.set('sidebar_collapsed', collapsed)

    # ---- async helpers -----
    def _refresh_disks_status(self):
        """Enumerate disks via core.sys_tools and update the status bar."""
        try:
            # Import lazily so a partial install doesn't break shell launch
            from core.sys_tools import DiskSystem
            disks = DiskSystem().get_physical_disks()
            count = len(disks)
            total = sum(int(d.get('size', 0) or 0) for d in disks)
        except Exception:
            count, total = 0, 0
        self.after(0, lambda: self.status.set_disks(count, total))

    # ---- close handler -----
    def _on_close(self, _event=None):
        """Graceful shutdown: cancel any in-flight operations, give worker
        threads a brief grace period to notice the cancel flag and release
        their file handles, then destroy the root.

        Triggers:
          - Window close button (WM_DELETE_WINDOW protocol)
          - Alt+F4 (handled by Tk → WM_DELETE_WINDOW)
          - Ctrl+W (bound below)
        """
        # Re-entry guard — Ctrl+W can fire repeatedly
        if getattr(self, '_shutting_down', False):
            return
        self._shutting_down = True

        # 1. Persist window geometry
        try:
            self.settings.set('window_geometry', self.geometry())
        except Exception:
            pass

        # 2. Signal cancellation to every running operation. The on_cancel
        #    callbacks set per-worker threading.Event flags; workers check
        #    them between chunks and exit cleanly.
        running = []
        try:
            for op in self.ops.list():
                if op.status == 'running':
                    running.append(op)
                    if op.on_cancel:
                        try:
                            op.on_cancel()
                        except Exception:
                            pass
                    # Mirror the cancellation in our model so dock cards reflect it
                    try:
                        self.ops.update(op.id, status='cancelled',
                                          message='Cerrando aplicación…')
                    except Exception:
                        pass
        except Exception:
            pass

        # 3. If we cancelled something, give workers ~800ms to release file
        #    handles before tearing down. Otherwise close immediately.
        if running:
            try:
                self.title('GRK Disk Master Pro — cerrando…')
            except Exception:
                pass
            self.after(800, self._final_destroy)
        else:
            self._final_destroy()

    def _final_destroy(self):
        try:
            self.destroy()
        except Exception:
            pass
        # All worker threads are daemon=True so they die with the process,
        # but explicit os._exit guarantees no thread keeps the process alive
        # if some library spawned a non-daemon helper.
        try:
            import os as _os
            _os._exit(0)
        except Exception:
            pass
