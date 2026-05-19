"""
Reusable horizontal stepper widget for wizard-style flows.

Used by:
    - usb_view.py     (3-step USB Booteable creator)
    - linux_view.py   (4-step Linux dual-boot wizard)

Layout:
    ┌─────────────────────────────────────────────────────────┐
    │ ●━━━━━━━━━━ ○━━━━━━━━━━ ○                              │  step indicator
    │ 1. Selección   2. Config   3. Crear                     │
    ├─────────────────────────────────────────────────────────┤
    │                                                         │
    │   <step body>                                           │
    │                                                         │
    ├─────────────────────────────────────────────────────────┤
    │  ← Anterior                              Siguiente →    │  footer
    └─────────────────────────────────────────────────────────┘

Each step is a callable that returns a CTkFrame; the Stepper packs the
returned frame in the body area on demand. Steps may opt-in to a
`validate()` method that is called before allowing forward navigation;
returning False blocks the transition.
"""
from __future__ import annotations

import customtkinter as ctk
from typing import Callable, Optional

import theme as T


class StepIndicator(ctk.CTkFrame):
    """Single circle + label."""

    def __init__(self, parent, number: int, label: str):
        super().__init__(parent, fg_color='transparent')
        self._number = number
        self._label = label
        self._state = 'pending'  # 'pending' | 'active' | 'done'
        self._build()

    def _build(self):
        self._circle = ctk.CTkFrame(self, width=36, height=36,
                                      corner_radius=18,
                                      fg_color=T.COLORS['surface_c_high'])
        self._circle.pack(pady=(0, 6))
        self._circle.pack_propagate(False)
        self._num_lbl = ctk.CTkLabel(self._circle, text=str(self._number),
                                       font=T.TYPE['body_bold'],
                                       text_color=T.COLORS['on_surface_var'])
        self._num_lbl.place(relx=0.5, rely=0.5, anchor='center')

        self._label_lbl = ctk.CTkLabel(self, text=self._label,
                                          font=T.TYPE['caption'],
                                          text_color=T.COLORS['on_surface_var'])
        self._label_lbl.pack()

    def set_state(self, state: str):
        self._state = state
        if state == 'active':
            self._circle.configure(fg_color=T.COLORS['primary_container'])
            self._num_lbl.configure(text_color=T.COLORS['on_primary_container'],
                                      text=str(self._number))
            self._label_lbl.configure(text_color=T.COLORS['on_surface'],
                                        font=T.TYPE['body_bold'])
        elif state == 'done':
            self._circle.configure(fg_color=T.COLORS['primary'])
            self._num_lbl.configure(text_color=T.COLORS['on_primary'], text='✓')
            self._label_lbl.configure(text_color=T.COLORS['on_surface_var'],
                                        font=T.TYPE['caption'])
        else:
            self._circle.configure(fg_color=T.COLORS['surface_c_high'])
            self._num_lbl.configure(text_color=T.COLORS['on_surface_var'],
                                      text=str(self._number))
            self._label_lbl.configure(text_color=T.COLORS['on_surface_var'],
                                        font=T.TYPE['caption'])


class Stepper(ctk.CTkFrame):
    """Horizontal stepper container.
    `steps` is a list of tuples (key, label, builder) where builder is a
    callable accepting the body parent and returning a CTkFrame. Builders
    are called lazily on first navigation to that step.
    """

    def __init__(self, parent, steps: list[tuple[str, str, Callable]],
                 *, on_finish: Optional[Callable] = None,
                 finish_label: str = 'Finalizar',
                 prev_label: str = '← Anterior',
                 next_label: str = 'Siguiente →'):
        super().__init__(parent, fg_color=T.COLORS['surface'])
        self._steps = list(steps)
        self._indicators: list[StepIndicator] = []
        self._frames: dict[str, ctk.CTkFrame] = {}
        self._current = 0
        self._on_finish = on_finish
        self._finish_label = finish_label
        self._prev_label = prev_label
        self._next_label = next_label
        self._build()
        self._update_indicators()
        self._show_step(0)

    def _build(self):
        # Top: step indicators
        top = ctk.CTkFrame(self, fg_color=T.COLORS['surface_c_low'],
                            corner_radius=T.RADIUS['md'])
        top.pack(fill='x', padx=20, pady=(16, 8))

        rail = ctk.CTkFrame(top, fg_color='transparent')
        rail.pack(fill='x', padx=24, pady=18)
        rail.grid_columnconfigure(tuple(i for i in range(len(self._steps) * 2 - 1)),
                                    weight=1, uniform='r')

        for i, (key, label, _) in enumerate(self._steps):
            ind = StepIndicator(rail, i + 1, label)
            ind.grid(row=0, column=i * 2, sticky='ew')
            self._indicators.append(ind)
            if i < len(self._steps) - 1:
                bar = ctk.CTkFrame(rail, height=3, fg_color=T.COLORS['surface_c_high'],
                                     corner_radius=2)
                bar.grid(row=0, column=i * 2 + 1, sticky='ew', pady=(16, 0), padx=8)

        # Body
        self._body = ctk.CTkFrame(self, fg_color=T.COLORS['surface'],
                                    corner_radius=0)
        self._body.pack(fill='both', expand=True, padx=20, pady=8)

        # Footer
        foot = ctk.CTkFrame(self, fg_color=T.COLORS['surface_c_low'],
                              corner_radius=T.RADIUS['md'])
        foot.pack(fill='x', padx=20, pady=(8, 16))

        self._prev_btn = ctk.CTkButton(foot, text=self._prev_label,
                                         width=140, height=36,
                                         fg_color=T.COLORS['surface_c'],
                                         hover_color=T.COLORS['surface_c_high'],
                                         text_color=T.COLORS['on_surface'],
                                         font=T.TYPE['body'],
                                         command=self.back)
        self._prev_btn.pack(side='left', padx=12, pady=10)

        self._next_btn = ctk.CTkButton(foot, text=self._next_label,
                                         width=160, height=36,
                                         fg_color=T.COLORS['primary_container'],
                                         hover_color=T.COLORS['primary'],
                                         text_color=T.COLORS['on_primary_container'],
                                         font=T.TYPE['body_bold'],
                                         command=self.forward)
        self._next_btn.pack(side='right', padx=12, pady=10)

    # ---- public ----
    def goto(self, key_or_index):
        if isinstance(key_or_index, str):
            for i, (k, _, _) in enumerate(self._steps):
                if k == key_or_index:
                    self._show_step(i)
                    return
        else:
            self._show_step(int(key_or_index))

    def forward(self):
        # Validate current step if it has validate()
        cur_frame = self._frames.get(self._steps[self._current][0])
        if cur_frame is not None and hasattr(cur_frame, 'validate') and not cur_frame.validate():
            return
        if self._current >= len(self._steps) - 1:
            if self._on_finish:
                self._on_finish()
            return
        self._show_step(self._current + 1)

    def back(self):
        if self._current > 0:
            self._show_step(self._current - 1)

    # ---- internals ----
    def _show_step(self, index: int):
        if index < 0 or index >= len(self._steps):
            return
        key, label, builder = self._steps[index]
        # Build lazily
        if key not in self._frames:
            self._frames[key] = builder(self._body)
        # Hide all
        for f in self._frames.values():
            try:
                f.pack_forget()
            except Exception:
                pass
        # Show
        self._frames[key].pack(fill='both', expand=True)
        # on_enter hook
        if hasattr(self._frames[key], 'on_enter'):
            try:
                self._frames[key].on_enter()
            except Exception:
                pass
        self._current = index
        self._update_indicators()
        self._update_buttons()

    def _update_indicators(self):
        for i, ind in enumerate(self._indicators):
            if i < self._current:
                ind.set_state('done')
            elif i == self._current:
                ind.set_state('active')
            else:
                ind.set_state('pending')

    def _update_buttons(self):
        # First step: hide back
        if self._current == 0:
            self._prev_btn.configure(state='disabled')
        else:
            self._prev_btn.configure(state='normal')
        # Last step: change next label to finish_label
        if self._current == len(self._steps) - 1:
            self._next_btn.configure(text=self._finish_label,
                                       fg_color=T.COLORS['success'],
                                       text_color=T.COLORS['surface_dim'])
        else:
            self._next_btn.configure(text=self._next_label,
                                       fg_color=T.COLORS['primary_container'],
                                       text_color=T.COLORS['on_primary_container'])
