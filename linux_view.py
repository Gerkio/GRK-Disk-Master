"""
Linux Prep section — Phase 5.

Four-step horizontal stepper:
    1. Distribución / Tipo  — distro selector + install type
    2. Sistema             — auto-detected RAM, SWAP, firmware, Secure Boot
    3. Particionado        — recommended scheme + Windows shrink with viz
    4. Instalación         — guide + GRUB troubleshooting + USB section pointer

The shrink step uses the existing `shrink_partition` backend; the operation
reports to OperationManager so progress is visible from the dock.
"""
from __future__ import annotations

import customtkinter as ctk
import threading
import subprocess
import json
import webbrowser
from typing import Optional

import theme as T
from stepper import Stepper

SUBPROCESS_FLAGS = subprocess.CREATE_NO_WINDOW if hasattr(subprocess, 'CREATE_NO_WINDOW') else 0


# Distros with home pages (for quick links)
DISTROS = [
    ('Ubuntu',      'https://ubuntu.com/download/desktop'),
    ('Linux Mint',  'https://linuxmint.com/download.php'),
    ('Fedora',      'https://fedoraproject.org/workstation/download'),
    ('Debian',      'https://www.debian.org/distrib/'),
    ('Arch Linux',  'https://archlinux.org/download/'),
    ('Pop!_OS',     'https://pop.system76.com/'),
]

INSTALL_TYPES = [
    ('dual',     '🪟🐧',  'Dual-Boot',
      'Linux junto a Windows en el mismo disco — el bootloader te dejará elegir al arrancar.'),
    ('separate', '💽',   'Disco separado',
      'Linux instalado en otro disco físico — independencia total respecto a Windows.'),
    ('replace',  '🔄',   'Reemplazar Windows',
      'Borra Windows por completo y deja sólo Linux. Operación destructiva.'),
]


class _LinuxState:
    def __init__(self):
        self.distro: str = 'Ubuntu'
        self.install_type: str = 'dual'
        self.ram_gb: Optional[int] = None
        self.swap_gb: int = 4
        self.firmware: str = 'Detectando…'
        self.secure_boot: str = 'Detectando…'
        self.shrink_letter: str = ''
        self.shrink_gb: int = 60


# =============================================================
#   Step 1 — Distro + install type
# =============================================================

class _DistroStep(ctk.CTkFrame):
    def __init__(self, parent, state: _LinuxState, ops):
        super().__init__(parent, fg_color=T.COLORS['surface'])
        self._state = state
        self._ops = ops
        self._build()

    def _build(self):
        scroll = ctk.CTkScrollableFrame(self, fg_color=T.COLORS['surface'],
                                          corner_radius=0)
        scroll.pack(fill='both', expand=True)

        # Distro card
        d_card = ctk.CTkFrame(scroll, fg_color=T.COLORS['surface_c_low'],
                                corner_radius=T.RADIUS['md'])
        d_card.pack(fill='x', pady=(0, 14))
        ctk.CTkLabel(d_card, text='🎯  Distribución Linux',
                     font=T.TYPE['title'],
                     text_color=T.COLORS['on_surface']).pack(anchor='w', padx=18, pady=(14, 4))
        ctk.CTkLabel(d_card,
                     text='Elige la distro que vas a instalar. Click en el nombre abre la página de descarga oficial.',
                     font=T.TYPE['caption'],
                     text_color=T.COLORS['on_surface_var']).pack(anchor='w', padx=18)

        self._distro_var = ctk.StringVar(value=self._state.distro)
        grid = ctk.CTkFrame(d_card, fg_color='transparent')
        grid.pack(fill='x', padx=18, pady=12)
        for i in range(3):
            grid.grid_columnconfigure(i, weight=1, uniform='d')
        for idx, (name, url) in enumerate(DISTROS):
            row, col = divmod(idx, 3)
            box = ctk.CTkFrame(grid, fg_color=T.COLORS['surface_c'],
                                 corner_radius=T.RADIUS['sm'])
            box.grid(row=row, column=col, sticky='ew', padx=4, pady=4)
            ctk.CTkRadioButton(box, text=name, variable=self._distro_var, value=name,
                               font=T.TYPE['body_bold'],
                               text_color=T.COLORS['on_surface'],
                               radiobutton_width=16, radiobutton_height=16,
                               command=self._sync).pack(side='left', padx=12, pady=10)
            ctk.CTkButton(box, text='↗', width=32, height=24,
                          fg_color='transparent',
                          hover_color=T.COLORS['surface_c_high'],
                          text_color=T.COLORS['on_surface_var'],
                          font=T.TYPE['caption'],
                          command=lambda u=url: webbrowser.open(u)).pack(side='right', padx=8)

        # Install type card
        t_card = ctk.CTkFrame(scroll, fg_color=T.COLORS['surface_c_low'],
                                corner_radius=T.RADIUS['md'])
        t_card.pack(fill='x')
        ctk.CTkLabel(t_card, text='💿  Tipo de instalación',
                     font=T.TYPE['title'],
                     text_color=T.COLORS['on_surface']).pack(anchor='w', padx=18, pady=(14, 4))

        self._type_var = ctk.StringVar(value=self._state.install_type)
        for value, icon, label, desc in INSTALL_TYPES:
            row = ctk.CTkFrame(t_card, fg_color=T.COLORS['surface_c'],
                                 corner_radius=T.RADIUS['sm'])
            row.pack(fill='x', padx=18, pady=4)
            inner = ctk.CTkFrame(row, fg_color='transparent')
            inner.pack(fill='x', padx=12, pady=8)
            ctk.CTkLabel(inner, text=icon, font=(T.FONT_FAMILY, 20),
                         text_color=T.COLORS['primary'],
                         width=44).pack(side='left')
            txt = ctk.CTkFrame(inner, fg_color='transparent')
            txt.pack(side='left', fill='x', expand=True, padx=4)
            ctk.CTkRadioButton(txt, text=label, variable=self._type_var, value=value,
                               font=T.TYPE['body_bold'],
                               text_color=T.COLORS['on_surface'],
                               radiobutton_width=16, radiobutton_height=16,
                               command=self._sync).pack(anchor='w')
            ctk.CTkLabel(txt, text=desc, font=T.TYPE['caption'],
                         text_color=T.COLORS['on_surface_var'],
                         wraplength=720, justify='left').pack(anchor='w', pady=(2, 0))
        # Padding bottom
        ctk.CTkFrame(t_card, height=14, fg_color='transparent').pack()

    def _sync(self):
        self._state.distro = self._distro_var.get()
        self._state.install_type = self._type_var.get()

    def validate(self):
        self._sync()
        return True


# =============================================================
#   Step 2 — System detection
# =============================================================

class _SystemStep(ctk.CTkFrame):
    def __init__(self, parent, state: _LinuxState, ops):
        super().__init__(parent, fg_color=T.COLORS['surface'])
        self._state = state
        self._ops = ops
        self._build()

    def _build(self):
        scroll = ctk.CTkScrollableFrame(self, fg_color=T.COLORS['surface'],
                                          corner_radius=0)
        scroll.pack(fill='both', expand=True)

        card = ctk.CTkFrame(scroll, fg_color=T.COLORS['surface_c_low'],
                              corner_radius=T.RADIUS['md'])
        card.pack(fill='x', pady=(0, 14))
        ctk.CTkLabel(card, text='⚙  Análisis del sistema',
                     font=T.TYPE['title'],
                     text_color=T.COLORS['on_surface']).pack(anchor='w', padx=18, pady=(14, 4))
        ctk.CTkLabel(card,
                     text=('Detectamos los datos relevantes para tu instalación de Linux. '
                           'Si Secure Boot está activado, tendrás que decidir si lo desactivas '
                           'o instalas una distro firmada.'),
                     font=T.TYPE['caption'],
                     text_color=T.COLORS['on_surface_var'],
                     wraplength=720, justify='left').pack(anchor='w', padx=18)

        # Metric grid
        self._grid = ctk.CTkFrame(card, fg_color='transparent')
        self._grid.pack(fill='x', padx=18, pady=14)
        self._grid.grid_columnconfigure((0, 1), weight=1, uniform='m')

        # Filled by on_enter
        self._metric_widgets = {}

    def _row(self, row, col, label, value, color):
        box = ctk.CTkFrame(self._grid, fg_color=T.COLORS['surface_c'],
                            corner_radius=T.RADIUS['sm'])
        box.grid(row=row, column=col, sticky='ew', padx=4, pady=4)
        ctk.CTkLabel(box, text=label, font=T.TYPE['caption'],
                     text_color=T.COLORS['on_surface_var']).pack(anchor='w', padx=14, pady=(10, 2))
        lbl = ctk.CTkLabel(box, text=value, font=T.TYPE['title'],
                            text_color=color)
        lbl.pack(anchor='w', padx=14, pady=(0, 12))
        return lbl

    def on_enter(self):
        # Clear and rebuild grid
        for w in self._grid.winfo_children():
            w.destroy()
        ctk.CTkLabel(self._grid, text='⏳  Analizando…',
                     font=T.TYPE['body'],
                     text_color=T.COLORS['on_surface_var']).grid(row=0, column=0, columnspan=2,
                                                                    pady=20)
        threading.Thread(target=self._detect, daemon=True).start()

    def _detect(self):
        # RAM
        try:
            r = subprocess.run(['powershell', '-NoProfile', '-Command',
                                  '(Get-CimInstance Win32_PhysicalMemory | '
                                  'Measure-Object -Property capacity -Sum).Sum / 1GB'],
                                  capture_output=True, text=True, timeout=10,
                                  creationflags=SUBPROCESS_FLAGS)
            ram_gb = int(float((r.stdout or '0').strip() or 0))
        except Exception:
            ram_gb = 0
        # Firmware
        try:
            r = subprocess.run(['powershell', '-NoProfile', '-Command',
                                  "if (Test-Path 'HKLM:\\System\\CurrentControlSet\\Control\\SecureBoot\\State') {'UEFI'} else {'BIOS'}"],
                                  capture_output=True, text=True, timeout=5,
                                  creationflags=SUBPROCESS_FLAGS)
            firmware = (r.stdout or 'UEFI').strip() or 'UEFI'
        except Exception:
            firmware = 'Desconocido'
        # Secure Boot
        try:
            r = subprocess.run(['powershell', '-NoProfile', '-Command', 'Confirm-SecureBootUEFI'],
                                  capture_output=True, text=True, timeout=5,
                                  creationflags=SUBPROCESS_FLAGS)
            if 'True' in (r.stdout or ''):
                secboot = 'Activado'
            elif 'False' in (r.stdout or ''):
                secboot = 'Desactivado'
            else:
                secboot = 'No aplicable'
        except Exception:
            secboot = 'No aplicable'

        swap_gb = min(ram_gb if ram_gb > 0 else 4, 8)

        # Save to state
        self._state.ram_gb = ram_gb
        self._state.swap_gb = swap_gb
        self._state.firmware = firmware
        self._state.secure_boot = secboot

        self.after(0, self._populate)

    def _populate(self):
        for w in self._grid.winfo_children():
            w.destroy()
        ram = f'{self._state.ram_gb} GB' if self._state.ram_gb else '—'
        ram_color = (T.COLORS['success'] if self._state.ram_gb and self._state.ram_gb >= 4
                      else T.COLORS['warning'])
        self._row(0, 0, 'RAM detectada', ram, ram_color)
        self._row(0, 1, 'SWAP recomendado', f'{self._state.swap_gb} GB',
                   T.COLORS['info'])
        fw_color = T.COLORS['success'] if self._state.firmware == 'UEFI' else T.COLORS['warning']
        self._row(1, 0, 'Firmware', self._state.firmware, fw_color)
        sb_color = (T.COLORS['warning'] if self._state.secure_boot == 'Activado'
                     else T.COLORS['success'] if self._state.secure_boot == 'Desactivado'
                     else T.COLORS['on_surface_var'])
        self._row(1, 1, 'Secure Boot', self._state.secure_boot, sb_color)

        # Selected config recap
        recap = ctk.CTkFrame(self._grid, fg_color=T.COLORS['secondary_container'],
                                corner_radius=T.RADIUS['sm'])
        recap.grid(row=2, column=0, columnspan=2, sticky='ew', padx=4, pady=(8, 4))
        type_label = next((it[2] for it in INSTALL_TYPES
                              if it[0] == self._state.install_type),
                              self._state.install_type)
        ctk.CTkLabel(recap,
                     text=f'Distro: {self._state.distro}  ·  Modo: {type_label}',
                     font=T.TYPE['body_bold'],
                     text_color=T.COLORS['on_secondary_container']).pack(padx=14, pady=10)

    def validate(self):
        return True


# =============================================================
#   Step 3 — Partitioning
# =============================================================

class _PartitionStep(ctk.CTkFrame):
    SCHEMES = {
        'dual': [
            ('EFI (existente)', '~100 MB',  'FAT32', '/boot/efi'),
            ('Linux Root',      '50–80 GB', 'ext4',  '/'),
            ('SWAP',             '{swap} GB','swap',  '[swap]'),
            ('Home (opcional)', 'Resto',    'ext4',  '/home'),
        ],
        'separate': [
            ('EFI',     '512 MB',    'FAT32', '/boot/efi'),
            ('Boot',    '1 GB',      'ext4',  '/boot'),
            ('Root',    '50 GB',     'ext4',  '/'),
            ('SWAP',    '{swap} GB', 'swap',  '[swap]'),
            ('Home',    'Resto',     'ext4',  '/home'),
        ],
        'replace': [
            ('EFI',  '512 MB',    'FAT32', '/boot/efi'),
            ('Root', 'Todo',      'ext4',  '/'),
            ('SWAP', '{swap} GB', 'swap',  '[swap]'),
        ],
    }

    def __init__(self, parent, state: _LinuxState, ops):
        super().__init__(parent, fg_color=T.COLORS['surface'])
        self._state = state
        self._ops = ops
        self._sys = None
        self._build()

    def _build(self):
        scroll = ctk.CTkScrollableFrame(self, fg_color=T.COLORS['surface'],
                                          corner_radius=0)
        scroll.pack(fill='both', expand=True)

        # Scheme card
        self._scheme_card = ctk.CTkFrame(scroll, fg_color=T.COLORS['surface_c_low'],
                                            corner_radius=T.RADIUS['md'])
        self._scheme_card.pack(fill='x', pady=(0, 14))
        ctk.CTkLabel(self._scheme_card, text='📐  Esquema recomendado',
                     font=T.TYPE['title'],
                     text_color=T.COLORS['on_surface']).pack(anchor='w', padx=18, pady=(14, 4))

        self._scheme_table = ctk.CTkFrame(self._scheme_card, fg_color='transparent')
        self._scheme_table.pack(fill='x', padx=18, pady=(4, 14))

        # Shrink card (only relevant for dual-boot)
        self._shrink_card = ctk.CTkFrame(scroll, fg_color=T.COLORS['surface_c_low'],
                                            corner_radius=T.RADIUS['md'])
        self._shrink_card.pack(fill='x')
        ctk.CTkLabel(self._shrink_card, text='✂  Reducir partición Windows',
                     font=T.TYPE['title'],
                     text_color=T.COLORS['on_surface']).pack(anchor='w', padx=18, pady=(14, 4))
        ctk.CTkLabel(self._shrink_card,
                     text=('Libera espacio al final del disco para que el instalador '
                           'de Linux lo use. Operación no destructiva — pero haz backup.'),
                     font=T.TYPE['caption'],
                     text_color=T.COLORS['on_surface_var'],
                     wraplength=720, justify='left').pack(anchor='w', padx=18)

        row = ctk.CTkFrame(self._shrink_card, fg_color='transparent')
        row.pack(fill='x', padx=18, pady=12)
        ctk.CTkLabel(row, text='Partición:', font=T.TYPE['body_bold'],
                     text_color=T.COLORS['on_surface_var'],
                     width=110, anchor='w').pack(side='left')
        self._part_var = ctk.StringVar(value='C:')
        self._part_menu = ctk.CTkOptionMenu(row, values=['C:'],
                                              variable=self._part_var,
                                              width=110, height=30,
                                              font=T.TYPE['body'],
                                              dropdown_font=T.TYPE['body'])
        self._part_menu.pack(side='left', padx=6)

        ctk.CTkLabel(row, text='Reducir:', font=T.TYPE['body_bold'],
                     text_color=T.COLORS['on_surface_var']).pack(side='left', padx=(16, 4))
        self._gb_var = ctk.StringVar(value=str(self._state.shrink_gb))
        ctk.CTkEntry(row, textvariable=self._gb_var, width=80, height=30,
                     font=T.TYPE['body'],
                     fg_color=T.COLORS['surface_c'],
                     border_color=T.COLORS['outline_var'],
                     text_color=T.COLORS['on_surface']).pack(side='left')
        ctk.CTkLabel(row, text='GB', font=T.TYPE['caption'],
                     text_color=T.COLORS['outline']).pack(side='left', padx=4)

        ctk.CTkButton(row, text='Aplicar shrink',
                       width=140, height=32,
                       fg_color=T.COLORS['primary_container'],
                       hover_color=T.COLORS['primary'],
                       text_color=T.COLORS['on_primary_container'],
                       font=T.TYPE['body_bold'],
                       command=self._do_shrink).pack(side='right')

        self._shrink_status = ctk.CTkLabel(self._shrink_card, text='',
                                              font=T.TYPE['mono_sm'],
                                              text_color=T.COLORS['on_surface_var'])
        self._shrink_status.pack(anchor='w', padx=18, pady=(0, 14))

    def on_enter(self):
        self._render_scheme()
        threading.Thread(target=self._populate_partitions, daemon=True).start()

    def _render_scheme(self):
        for w in self._scheme_table.winfo_children():
            w.destroy()
        scheme = self.SCHEMES.get(self._state.install_type, self.SCHEMES['dual'])
        # Header row
        hdr = ctk.CTkFrame(self._scheme_table, fg_color=T.COLORS['surface_c'],
                             corner_radius=T.RADIUS['sm'])
        hdr.pack(fill='x', pady=(0, 4))
        for col, w in zip(['Partición', 'Tamaño', 'Formato', 'Montaje'],
                            [180, 130, 100, 180]):
            ctk.CTkLabel(hdr, text=col, font=T.TYPE['body_bold'],
                         text_color=T.COLORS['on_surface'],
                         width=w, anchor='w').pack(side='left', padx=8, pady=8)
        # Body rows
        for i, (name, size, fmt, mount) in enumerate(scheme):
            row = ctk.CTkFrame(self._scheme_table,
                                 fg_color=(T.COLORS['surface_c_lowest'] if i % 2
                                            else T.COLORS['surface_c_low']),
                                 corner_radius=T.RADIUS['sm'])
            row.pack(fill='x', pady=2)
            sz = size.replace('{swap}', str(self._state.swap_gb))
            for txt, w, font, color in [
                (name, 180, T.TYPE['body'], T.COLORS['on_surface']),
                (sz, 130, T.TYPE['body'], T.COLORS['on_surface_var']),
                (fmt, 100, T.TYPE['mono'], T.COLORS['primary']),
                (mount, 180, T.TYPE['mono'], T.COLORS['tertiary']),
            ]:
                ctk.CTkLabel(row, text=txt, font=font, text_color=color,
                             width=w, anchor='w').pack(side='left', padx=8, pady=6)

    def _populate_partitions(self):
        try:
            from core.sys_tools import DiskSystem
            self._sys = self._sys or DiskSystem()
            disks = self._sys.get_physical_disks() or []
            letters = []
            for d in disks:
                for p in self._sys.get_partitions(d['index']) or []:
                    letter = p.get('letter')
                    if letter:
                        letters.append(f'{letter}:')
            letters = sorted(set(letters)) or ['C:']
        except Exception:
            letters = ['C:']
        self.after(0, lambda: self._part_menu.configure(values=letters))
        if 'C:' in letters:
            self.after(0, lambda: self._part_var.set('C:'))

    def _do_shrink(self):
        try:
            gb = int(self._gb_var.get())
            if gb <= 0:
                raise ValueError
        except ValueError:
            self._ops.toast('Introduce un número de GB válido.', kind='info')
            return
        letter = self._part_var.get().replace(':', '')
        from disks_view import ConfirmInline
        ConfirmInline(self,
                       icon='✂',
                       title=f'Reducir {letter}: en {gb} GB',
                       message=('Operación no destructiva, pero conviene tener backup. '
                                'Si el sistema de archivos no admite encogerse hasta el tamaño '
                                'pedido, Windows reducirá lo máximo posible.'),
                       confirm_label='Reducir',
                       confirm_color=T.COLORS['warning'],
                       on_confirm=lambda: self._run_shrink(letter, gb))

    def _run_shrink(self, letter: str, gb: int):
        op_id = self._ops.start(f'Shrink {letter}: en {gb} GB', kind='task')
        self._shrink_status.configure(text='⏳  Reduciendo partición…',
                                          text_color=T.COLORS['warning'])

        def _w():
            try:
                from core.sys_tools import DiskSystem
                sys_tool = DiskSystem()
                ok, err = sys_tool.shrink_partition(letter, gb * (1024 ** 3))
                if ok:
                    self._ops.finish(op_id, status='done',
                                      message=f'{letter}: reducida en {gb} GB.')
                    self.after(0, lambda: self._shrink_status.configure(
                        text=f'✅  Liberados {gb} GB en {letter}:',
                        text_color=T.COLORS['success']))
                else:
                    self._ops.finish(op_id, status='error',
                                      message=(err or 'Error desconocido')[:140])
                    self.after(0, lambda e=err: self._shrink_status.configure(
                        text=f'❌  {(e or "fallo")[:120]}',
                        text_color=T.COLORS['error']))
            except Exception as e:
                err = str(e)[:140]
                self._ops.finish(op_id, status='error', message=err)
                self.after(0, lambda m=err: self._shrink_status.configure(
                    text=f'❌  {m}', text_color=T.COLORS['error']))

        threading.Thread(target=_w, daemon=True).start()

    def validate(self):
        return True


# =============================================================
#   Step 4 — Install guide + GRUB troubleshooting
# =============================================================

class _InstallStep(ctk.CTkFrame):
    GUIDE = [
        '1. Descarga la ISO de tu distribución (los enlaces están en el paso 1).',
        '2. Ve a la sección 💿 USB Booteable y crea un USB de instalación.',
        '3. Reinicia y entra al menú de arranque (F12 / F2 / DEL según fabricante).',
        '4. Arranca desde el USB y elige «Instalar».',
        '5. En el particionado, selecciona «Instalar junto a Windows» o usa el espacio que liberaste con shrink.',
        '6. Termina la instalación y reinicia. GRUB debería detectar Windows automáticamente.',
    ]
    GRUB_TIPS = [
        ('Windows no aparece en GRUB',
          'Inicia Linux y ejecuta:  sudo update-grub && sudo os-prober && sudo update-grub'),
        ('El PC arranca solo Windows',
          'Cambia el orden de arranque en BIOS/UEFI: pon «ubuntu» (o tu distro) primero.'),
        ('Aparece "grub rescue"',
          'Arranca desde el USB Live, monta el sistema y reinstala GRUB:  sudo grub-install /dev/sda'),
        ('Quitar GRUB y volver a Windows',
          'Desde un USB Windows → Reparar → Símbolo del sistema:  bootrec /fixmbr'),
    ]

    def __init__(self, parent, state: _LinuxState, ops, on_goto_usb):
        super().__init__(parent, fg_color=T.COLORS['surface'])
        self._state = state
        self._ops = ops
        self._on_goto_usb = on_goto_usb
        self._build()

    def _build(self):
        scroll = ctk.CTkScrollableFrame(self, fg_color=T.COLORS['surface'],
                                          corner_radius=0)
        scroll.pack(fill='both', expand=True)

        # Guide card
        g_card = ctk.CTkFrame(scroll, fg_color=T.COLORS['surface_c_low'],
                                corner_radius=T.RADIUS['md'])
        g_card.pack(fill='x', pady=(0, 14))
        ctk.CTkLabel(g_card, text='📝  Pasos para instalar',
                     font=T.TYPE['title'],
                     text_color=T.COLORS['on_surface']).pack(anchor='w', padx=18, pady=(14, 4))
        for i, text in enumerate(self.GUIDE):
            row = ctk.CTkFrame(g_card, fg_color='transparent')
            row.pack(fill='x', padx=18, pady=2)
            ctk.CTkLabel(row, text='•', font=T.TYPE['body_bold'],
                         text_color=T.COLORS['primary'],
                         width=18, anchor='w').pack(side='left')
            ctk.CTkLabel(row, text=text, font=T.TYPE['body'],
                         text_color=T.COLORS['on_surface_var'],
                         wraplength=720, justify='left',
                         anchor='w').pack(side='left', fill='x', expand=True)

        # USB pointer
        usb_btn = ctk.CTkFrame(g_card, fg_color=T.COLORS['secondary_container'],
                                  corner_radius=T.RADIUS['sm'])
        usb_btn.pack(fill='x', padx=18, pady=(8, 14))
        ctk.CTkButton(usb_btn,
                       text='🚀  Crear USB booteable ahora →',
                       height=38,
                       fg_color=T.COLORS['secondary_container'],
                       hover_color=T.COLORS['secondary'],
                       text_color=T.COLORS['on_secondary_container'],
                       font=T.TYPE['body_bold'],
                       command=self._on_goto_usb).pack(fill='x', padx=8, pady=8)

        # GRUB troubleshooting
        grub_card = ctk.CTkFrame(scroll, fg_color=T.COLORS['surface_c_low'],
                                    corner_radius=T.RADIUS['md'])
        grub_card.pack(fill='x')
        ctk.CTkLabel(grub_card, text='🔧  Problemas comunes de GRUB',
                     font=T.TYPE['title'],
                     text_color=T.COLORS['on_surface']).pack(anchor='w', padx=18, pady=(14, 8))

        for problem, solution in self.GRUB_TIPS:
            box = ctk.CTkFrame(grub_card, fg_color=T.COLORS['surface_c'],
                                 corner_radius=T.RADIUS['sm'])
            box.pack(fill='x', padx=18, pady=4)
            ctk.CTkLabel(box, text=f'⚠  {problem}',
                         font=T.TYPE['body_bold'],
                         text_color=T.COLORS['warning'],
                         anchor='w').pack(anchor='w', padx=12, pady=(8, 2))
            ctk.CTkLabel(box, text=solution,
                         font=T.TYPE['mono'],
                         text_color=T.COLORS['success'],
                         anchor='w', wraplength=720,
                         justify='left').pack(anchor='w', padx=12, pady=(0, 8))
        ctk.CTkFrame(grub_card, height=14, fg_color='transparent').pack()

    def validate(self):
        return True


# =============================================================
#   Section view
# =============================================================

class LinuxSectionView(ctk.CTkFrame):
    def __init__(self, parent, ops, settings, navigate_to: Optional[callable] = None):
        super().__init__(parent, fg_color=T.COLORS['surface'], corner_radius=0)
        self._ops = ops
        self._settings = settings
        self._navigate_to = navigate_to or (lambda key: None)
        self._state = _LinuxState()
        self._build()

    def _build(self):
        steps = [
            ('distro',    'Distro / Tipo',  lambda p: _DistroStep(p, self._state, self._ops)),
            ('system',    'Sistema',         lambda p: _SystemStep(p, self._state, self._ops)),
            ('partition', 'Particionado',    lambda p: _PartitionStep(p, self._state, self._ops)),
            ('install',   'Instalación',     lambda p: _InstallStep(p, self._state, self._ops,
                                                                          on_goto_usb=lambda: self._navigate_to('usb'))),
        ]
        Stepper(self, steps,
                  finish_label='Volver al inicio',
                  on_finish=lambda: None
                  ).pack(fill='both', expand=True)
