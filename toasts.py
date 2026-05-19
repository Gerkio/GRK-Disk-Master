"""
Floating toast notifications.

Distinct from the Activity Dock: toasts are short, transient (auto-dismiss)
messages that float in a corner of the main window. They don't pollute the
operations log. Used for "saved", "copied", "switched mode", etc.

Usage:
    tm = ToastManager(root)
    tm.show('Configuración guardada', kind='success')
"""
from __future__ import annotations

import customtkinter as ctk
import tkinter as tk
import time
from typing import Optional

import theme as T


class _Toast(ctk.CTkFrame):
    KIND_ICONS = {
        'info':    'ℹ',
        'success': '✓',
        'warning': '⚠',
        'error':   '✕',
    }

    def __init__(self, root, message: str, kind: str):
        # Color the left border by kind
        bg = T.COLORS['surface_c_high']
        border = {
            'success': T.COLORS['success'],
            'error':   T.COLORS['error'],
            'warning': T.COLORS['warning'],
        }.get(kind, T.COLORS['primary'])
        super().__init__(root, fg_color=bg, corner_radius=T.RADIUS['md'],
                         border_width=2, border_color=border)
        self._build(message, kind, border)

    def _build(self, message, kind, border):
        inner = ctk.CTkFrame(self, fg_color='transparent')
        inner.pack(fill='both', padx=14, pady=10)
        ctk.CTkLabel(inner,
                     text=self.KIND_ICONS.get(kind, 'ℹ'),
                     font=(T.FONT_FAMILY, 16, 'bold'),
                     text_color=border, width=24).pack(side='left', padx=(0, 8))
        ctk.CTkLabel(inner,
                     text=message,
                     font=T.TYPE['body'],
                     text_color=T.COLORS['on_surface'],
                     wraplength=320, justify='left',
                     anchor='w').pack(side='left', fill='x', expand=True)


class ToastManager:
    """Floating toast container anchored to the bottom-right of `root`."""
    GAP = 8
    MARGIN_RIGHT = 24
    # Sit above the Activity Dock + Status Bar (≈ 40 + 28 + breathing room)
    MARGIN_BOTTOM = 92

    def __init__(self, root: tk.Misc):
        self._root = root
        self._toasts: list[_Toast] = []

    def show(self, message: str, kind: str = 'info', duration_ms: int = 3500):
        try:
            t = _Toast(self._root, message, kind)
            self._toasts.append(t)
            self._reflow()
            self._root.after(duration_ms, lambda: self._dismiss(t))
        except Exception:
            pass

    def _dismiss(self, toast):
        if toast not in self._toasts:
            return
        try:
            toast.place_forget()
            toast.destroy()
        except Exception:
            pass
        self._toasts.remove(toast)
        self._reflow()

    def _reflow(self):
        # Stack from bottom-up. Newest at the top of the stack.
        try:
            self._root.update_idletasks()
        except Exception:
            pass
        y_offset = self.MARGIN_BOTTOM
        for t in reversed(self._toasts):
            try:
                t.place(relx=1.0, rely=1.0,
                        x=-self.MARGIN_RIGHT, y=-y_offset,
                        anchor='se')
                t.lift()
                # Estimate height for stacking; CTk widgets need a render to
                # know their actual height, so request and read.
                t.update_idletasks()
                h = t.winfo_height() or 56
                y_offset += h + self.GAP
            except Exception:
                pass
