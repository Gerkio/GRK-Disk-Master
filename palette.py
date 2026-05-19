"""
Command Palette — fuzzy-search overlay for actions, sections and settings.

Opens centered at the top of the main window, captures focus, supports
↑↓ navigation, Enter to execute and Esc to close.
"""
from __future__ import annotations

import customtkinter as ctk
import tkinter as tk
from typing import Callable

import theme as T


class Command:
    __slots__ = ('key', 'icon', 'title', 'subtitle', 'category', 'action')

    def __init__(self, key, icon, title, subtitle, category, action):
        self.key = key
        self.icon = icon
        self.title = title
        self.subtitle = subtitle
        self.category = category
        self.action = action


class CommandPalette(ctk.CTkToplevel):
    MAX_RESULTS = 9

    def __init__(self, parent, commands: list[Command]):
        super().__init__(parent)
        self._all = commands
        self._filtered: list[Command] = []
        self._selected = 0
        self._build()
        self._set_geometry(parent)
        self.transient(parent)
        self.grab_set()
        self.bind('<Escape>', lambda e: self.destroy())
        self.bind('<Up>', lambda e: self._move_selection(-1))
        self.bind('<Down>', lambda e: self._move_selection(1))
        self.bind('<Return>', lambda e: self._execute_selected())
        self._search_entry.focus_set()
        self._refresh()

    def _build(self):
        self.overrideredirect(True)
        self.attributes('-topmost', True)
        self.configure(fg_color=T.COLORS['surface_c_high'])

        outer = ctk.CTkFrame(self, fg_color=T.COLORS['surface_c_high'],
                              corner_radius=T.RADIUS['lg'])
        outer.pack(fill='both', expand=True, padx=2, pady=2)

        # Search bar
        sb = ctk.CTkFrame(outer, fg_color='transparent')
        sb.pack(fill='x', padx=14, pady=(14, 6))
        ctk.CTkLabel(sb, text='⌘',
                     font=(T.FONT_FAMILY, 16, 'bold'),
                     text_color=T.COLORS['primary'],
                     width=28).pack(side='left')
        self._search_var = ctk.StringVar()
        self._search_entry = ctk.CTkEntry(sb,
                                            textvariable=self._search_var,
                                            height=36,
                                            font=(T.FONT_FAMILY, 14),
                                            fg_color=T.COLORS['surface_c'],
                                            border_color=T.COLORS['outline_var'],
                                            text_color=T.COLORS['on_surface'],
                                            placeholder_text='Buscar acción, sección o configuración…')
        self._search_entry.pack(side='left', fill='x', expand=True)
        self._search_var.trace_add('write', lambda *_: self._refresh())

        # Hint line
        hint = ctk.CTkLabel(outer,
                              text='↑↓ navegar  ·  ↵ ejecutar  ·  Esc cerrar',
                              font=T.TYPE['caption'],
                              text_color=T.COLORS['outline'])
        hint.pack(anchor='e', padx=14)

        # Results
        self._results_frame = ctk.CTkFrame(outer, fg_color='transparent')
        self._results_frame.pack(fill='both', expand=True, padx=8, pady=(8, 12))

    def _set_geometry(self, parent):
        try:
            parent.update_idletasks()
            pw, ph = parent.winfo_width(), parent.winfo_height()
            px, py = parent.winfo_rootx(), parent.winfo_rooty()
            w, h = 620, 460
            x = px + (pw - w) // 2
            y = py + 80
            self.geometry(f'{w}x{h}+{x}+{y}')
        except Exception:
            self.geometry('620x460')

    # ---- filter & render ----
    def _fuzzy_score(self, query: str, cmd: Command) -> int:
        """Higher = better. Returns 0 if no match."""
        if not query:
            return 1
        q = query.lower()
        title = cmd.title.lower()
        subtitle = cmd.subtitle.lower()
        cat = (cmd.category or '').lower()
        # Substring matches weighted by where they hit
        score = 0
        if q in title:
            score += 100 - title.index(q)
        if q in cat:
            score += 40
        if q in subtitle:
            score += 20
        if not score:
            # Subsequence (each query char appears in order in title)
            ti = 0
            ok = True
            for c in q:
                ti = title.find(c, ti) + 1
                if ti == 0:
                    ok = False
                    break
            if ok:
                score = 5
        return score

    def _refresh(self):
        q = self._search_var.get()
        scored = []
        for c in self._all:
            s = self._fuzzy_score(q, c)
            if s > 0:
                scored.append((s, c))
        scored.sort(key=lambda x: (-x[0], x[1].title))
        self._filtered = [c for _, c in scored[:self.MAX_RESULTS]]
        self._selected = 0 if self._filtered else -1
        self._render()

    def _render(self):
        for w in self._results_frame.winfo_children():
            w.destroy()
        if not self._filtered:
            ctk.CTkLabel(self._results_frame,
                          text='Sin resultados.',
                          font=T.TYPE['body'],
                          text_color=T.COLORS['on_surface_var']).pack(pady=40)
            return
        for i, c in enumerate(self._filtered):
            self._render_row(i, c)

    def _render_row(self, idx: int, cmd: Command):
        selected = (idx == self._selected)
        bg = T.COLORS['secondary_container'] if selected else 'transparent'
        row = ctk.CTkFrame(self._results_frame, fg_color=bg,
                             corner_radius=T.RADIUS['sm'])
        row.pack(fill='x', padx=4, pady=2)
        inner = ctk.CTkFrame(row, fg_color='transparent')
        inner.pack(fill='x', padx=12, pady=6)

        ctk.CTkLabel(inner, text=cmd.icon,
                     font=(T.FONT_FAMILY, 16),
                     text_color=(T.COLORS['on_secondary_container'] if selected
                                 else T.COLORS['primary']),
                     width=28, anchor='w').pack(side='left')
        txt = ctk.CTkFrame(inner, fg_color='transparent')
        txt.pack(side='left', fill='x', expand=True, padx=4)
        ctk.CTkLabel(txt, text=cmd.title,
                     font=T.TYPE['body_bold'],
                     text_color=(T.COLORS['on_secondary_container'] if selected
                                 else T.COLORS['on_surface']),
                     anchor='w').pack(anchor='w')
        if cmd.subtitle:
            ctk.CTkLabel(txt, text=cmd.subtitle,
                         font=T.TYPE['caption'],
                         text_color=T.COLORS['on_surface_var'],
                         anchor='w').pack(anchor='w')
        if cmd.category:
            ctk.CTkLabel(inner, text=cmd.category,
                         font=T.TYPE['caption'],
                         text_color=T.COLORS['outline'],
                         anchor='e').pack(side='right', padx=4)
        # Click executes
        for w in (row, inner, txt):
            w.bind('<Button-1>', lambda e, i=idx: (self._select(i), self._execute_selected()))

    def _select(self, i):
        self._selected = i
        self._render()

    def _move_selection(self, delta):
        if not self._filtered:
            return
        self._selected = (self._selected + delta) % len(self._filtered)
        self._render()

    def _execute_selected(self):
        if 0 <= self._selected < len(self._filtered):
            cmd = self._filtered[self._selected]
            self.destroy()
            try:
                cmd.action()
            except Exception:
                pass
