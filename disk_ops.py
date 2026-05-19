"""
Advanced disk operations — Phase 4.

Each operation is exposed as a CTkFrame "overlay" that the inspector places
on top of itself (similar to ConfirmInline in disks_view.py). The overlay
collects any required parameters in a single form, requires a confirmation
appropriate to the destructiveness (simple click for non-destructive ops,
typed-phrase for destructive ones) and then runs the work on a background
thread reporting to the OperationManager so the dock keeps the user informed
even if they navigate away from the section.
"""
from __future__ import annotations

import customtkinter as ctk
import threading
import subprocess
import time
import os
import tempfile
from typing import Callable, Optional

import theme as T


SUBPROCESS_FLAGS = subprocess.CREATE_NO_WINDOW if hasattr(subprocess, 'CREATE_NO_WINDOW') else 0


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
    if s < 60: return f'{int(s)}s'
    if s < 3600: return f'{int(s // 60)}m {int(s % 60)}s'
    return f'{int(s // 3600)}h {int((s % 3600) // 60)}m'


# =============================================================
#   Base overlay
# =============================================================

class FormOverlay(ctk.CTkFrame):
    """Base scrim overlay for a multi-input operation form.
    Subclasses build their content inside the centered card via _build_body()."""

    def __init__(self, parent, *,
                 icon: str,
                 title: str,
                 subtitle: str = '',
                 confirm_label: str,
                 confirm_color: Optional[str] = None,
                 typed_phrase: Optional[str] = None,
                 width: int = 540,
                 on_confirm: Optional[Callable] = None,
                 on_cancel: Optional[Callable] = None):
        super().__init__(parent, fg_color=T.COLORS['scrim'])
        self._icon = icon
        self._title = title
        self._subtitle = subtitle
        self._confirm_label = confirm_label
        self._confirm_color = confirm_color or T.COLORS['primary_container']
        self._typed_phrase = typed_phrase
        self._on_confirm = on_confirm
        self._on_cancel = on_cancel
        self._card_width = width
        self._can_confirm = lambda: True
        self._build()
        self.place(relx=0, rely=0, relwidth=1, relheight=1)
        self.lift()
        self.bind_all('<Escape>', lambda e: self._cancel(), add='+')

    # ---- skeleton ----
    def _build(self):
        # Centered scrollable card
        card = ctk.CTkFrame(self, fg_color=T.COLORS['surface_c_high'],
                              corner_radius=T.RADIUS['lg'], width=self._card_width)
        card.place(relx=0.5, rely=0.5, anchor='center')

        # Header (icon + title + close)
        hdr = ctk.CTkFrame(card, fg_color='transparent')
        hdr.pack(fill='x', padx=24, pady=(20, 4))
        ctk.CTkLabel(hdr, text=self._icon, font=(T.FONT_FAMILY, 28),
                     text_color=self._confirm_color, width=44).pack(side='left')
        ttl = ctk.CTkFrame(hdr, fg_color='transparent')
        ttl.pack(side='left', fill='x', expand=True, padx=8)
        ctk.CTkLabel(ttl, text=self._title, font=T.TYPE['headline'],
                     text_color=T.COLORS['on_surface'],
                     anchor='w').pack(anchor='w')
        if self._subtitle:
            ctk.CTkLabel(ttl, text=self._subtitle, font=T.TYPE['body'],
                         text_color=T.COLORS['on_surface_var'],
                         anchor='w', wraplength=self._card_width - 100).pack(anchor='w', pady=(2, 0))
        ctk.CTkButton(hdr, text='✕', width=28, height=28,
                      fg_color='transparent',
                      hover_color=T.COLORS['surface_c_highest'],
                      text_color=T.COLORS['on_surface_var'],
                      font=T.TYPE['body'],
                      command=self._cancel).pack(side='right')

        # Body (subclasses fill)
        self._body = ctk.CTkFrame(card, fg_color='transparent')
        self._body.pack(fill='both', expand=True, padx=24, pady=10)
        self._build_body(self._body)

        # Optional typed confirmation
        if self._typed_phrase:
            ctk.CTkLabel(card,
                          text=f'Escribe «{self._typed_phrase}» para confirmar:',
                          font=T.TYPE['caption'],
                          text_color=T.COLORS['on_surface_var']).pack(pady=(8, 4))
            self._typed_var = ctk.StringVar()
            ent = ctk.CTkEntry(card, textvariable=self._typed_var,
                                width=self._card_width - 80, height=34,
                                font=T.TYPE['mono'],
                                fg_color=T.COLORS['surface_c'],
                                border_color=T.COLORS['outline_var'],
                                text_color=T.COLORS['on_surface'])
            ent.pack(pady=(0, 12), padx=24)
            self._typed_var.trace_add('write', lambda *_: self._update_confirm_state())
        else:
            self._typed_var = None

        # Footer buttons
        btn_row = ctk.CTkFrame(card, fg_color='transparent')
        btn_row.pack(pady=(4, 20), padx=24)
        ctk.CTkButton(btn_row, text='Cancelar',
                      width=140, height=36,
                      fg_color=T.COLORS['surface_c'],
                      hover_color=T.COLORS['surface_c_high'],
                      text_color=T.COLORS['on_surface'],
                      font=T.TYPE['body'],
                      command=self._cancel).pack(side='left', padx=4)
        self._confirm_btn = ctk.CTkButton(btn_row, text=self._confirm_label,
                                            width=200, height=36,
                                            fg_color=self._confirm_color,
                                            hover_color=T.COLORS['primary'],
                                            text_color=T.COLORS['on_primary_container'],
                                            font=T.TYPE['body_bold'],
                                            command=self._confirm)
        self._confirm_btn.pack(side='left', padx=4)
        self._update_confirm_state()

    # ---- to be overridden ----
    def _build_body(self, parent):
        """Subclass fills this with its own form widgets."""
        ctk.CTkLabel(parent, text='(empty)').pack()

    def _validate(self) -> bool:
        """Subclass overrides to validate inputs. Return True if ready."""
        return True

    # ---- internals ----
    def _update_confirm_state(self):
        ok = self._validate()
        if self._typed_phrase:
            ok = ok and self._typed_var.get().strip() == self._typed_phrase
        self._confirm_btn.configure(state='normal' if ok else 'disabled')

    def _confirm(self):
        if self._on_confirm:
            try:
                self._on_confirm(self)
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
#   1. Create partition
# =============================================================

class CreatePartitionOverlay(FormOverlay):
    """Wipe disk + create a single primary partition.
    NOTE: This mirrors the legacy behaviour (it `clean`s the whole disk)
    so all data is lost. A future safe-path that uses free space will land
    in Phase 6 polish."""

    def __init__(self, parent, disk: dict, ops, on_done: Callable = None):
        self._disk = disk
        self._ops = ops
        self._on_done = on_done
        # Form vars defined here so _build_body can use them
        self._fs_var = ctk.StringVar(value='NTFS')
        self._style_var = ctk.StringVar(value='GPT')
        self._label_var = ctk.StringVar(value='GRK Data')
        self._letter_var = ctk.StringVar(value='D')
        super().__init__(parent,
                          icon='+',
                          title=f'Crear partición · Disco {disk["index"]}',
                          subtitle=('Esta operación BORRARÁ todo el disco y creará una '
                                    'única partición con el formato seleccionado.'),
                          confirm_label='Crear partición',
                          confirm_color=T.COLORS['error'],
                          typed_phrase=f'CREAR-{disk["index"]}',
                          width=560)

    def _build_body(self, parent):
        # Filesystem
        self._row(parent, 'Formato:',
                   ctk.CTkOptionMenu(parent,
                                       values=['NTFS', 'exFAT', 'FAT32'],
                                       variable=self._fs_var,
                                       width=140, height=30,
                                       font=T.TYPE['body'],
                                       dropdown_font=T.TYPE['body']))
        # Partition style
        self._row(parent, 'Estilo:',
                   ctk.CTkOptionMenu(parent,
                                       values=['GPT', 'MBR'],
                                       variable=self._style_var,
                                       width=140, height=30,
                                       font=T.TYPE['body'],
                                       dropdown_font=T.TYPE['body']))
        # Label
        self._row(parent, 'Etiqueta:',
                   ctk.CTkEntry(parent,
                                  textvariable=self._label_var,
                                  width=240, height=30,
                                  font=T.TYPE['body'],
                                  fg_color=T.COLORS['surface_c'],
                                  border_color=T.COLORS['outline_var'],
                                  text_color=T.COLORS['on_surface']))
        # Letter
        letters = [c for c in 'DEFGHIJKLMNOPQRSTUVWXYZ']
        self._row(parent, 'Letra:',
                   ctk.CTkOptionMenu(parent,
                                       values=letters,
                                       variable=self._letter_var,
                                       width=80, height=30,
                                       font=T.TYPE['body'],
                                       dropdown_font=T.TYPE['body']))

    def _row(self, parent, label, widget):
        r = ctk.CTkFrame(parent, fg_color='transparent')
        r.pack(fill='x', pady=4)
        ctk.CTkLabel(r, text=label, font=T.TYPE['body_bold'],
                     text_color=T.COLORS['on_surface_var'],
                     width=110, anchor='w').pack(side='left')
        widget.pack(side='left')

    def _confirm(self):
        # Run in background and report to ops
        idx = self._disk['index']
        fs = self._fs_var.get()
        fs_cmd = 'exfat' if fs == 'exFAT' else fs.lower()
        style = self._style_var.get().lower()
        label = self._label_var.get() or 'GRK Data'
        letter = self._letter_var.get()
        on_done = self._on_done
        ops = self._ops

        op_id = ops.start(f'Crear partición {letter}: en Disco {idx}', kind='task')

        def _w():
            try:
                script = (f'select disk {idx}\n'
                          f'clean\n'
                          f'convert {style}\n'
                          f'create partition primary\n'
                          f'format fs={fs_cmd} label="{label}" quick\n'
                          f'assign letter={letter}\n'
                          f'exit\n')
                tmp = os.path.join(tempfile.gettempdir(), 'grk_create_partition.txt')
                with open(tmp, 'w', encoding='utf-8') as f:
                    f.write(script)
                r = subprocess.run(['diskpart', '/s', tmp],
                                     capture_output=True, text=True, timeout=180,
                                     creationflags=SUBPROCESS_FLAGS)
                ok = (r.returncode == 0 or
                      'correctamente' in (r.stdout or '').lower() or
                      'successfully' in (r.stdout or '').lower())
                if ok:
                    ops.finish(op_id, status='done',
                                message=f'Partición {letter}: {fs} creada en Disco {idx}.')
                else:
                    err = (r.stderr or r.stdout or 'error desconocido')[-160:]
                    ops.finish(op_id, status='error', message=err)
            except subprocess.TimeoutExpired:
                ops.finish(op_id, status='error', message='Timeout: diskpart no respondió.')
            except Exception as e:
                ops.finish(op_id, status='error', message=str(e)[:140])
            finally:
                if on_done:
                    on_done()

        threading.Thread(target=_w, daemon=True).start()
        self._dismiss()


# =============================================================
#   2. Resize partition (non-destructive)
# =============================================================

class ResizePartitionOverlay(FormOverlay):
    """Non-destructive resize via Resize-Partition. Only shrink/extend
    operations supported by Windows (NTFS / ReFS, mostly)."""

    def __init__(self, parent, disk: dict, partitions: list, ops,
                 on_done: Callable = None):
        self._disk = disk
        self._partitions = [p for p in partitions
                              if p.get('letter') and int(p.get('size', 0) or 0) > 0]
        self._ops = ops
        self._on_done = on_done
        self._part_var = ctk.StringVar()
        self._size_gb_var = ctk.StringVar()
        super().__init__(parent,
                          icon='↔',
                          title=f'Redimensionar partición · Disco {disk["index"]}',
                          subtitle=('Operación no destructiva. Para extender necesitas '
                                    'espacio no asignado contiguo a la partición.'),
                          confirm_label='Redimensionar',
                          confirm_color=T.COLORS['warning'],
                          width=620)

    def _build_body(self, parent):
        if not self._partitions:
            ctk.CTkLabel(parent, text='Esta unidad no tiene particiones con letra asignada.',
                         font=T.TYPE['body'],
                         text_color=T.COLORS['warning']).pack(pady=20)
            return

        # Partition selector
        labels = []
        for p in self._partitions:
            sz_gb = int(p.get('size', 0) or 0) / (1024 ** 3)
            labels.append(f'{p["letter"]}:  ·  {sz_gb:.2f} GB  ·  partición #{p.get("number", "?")}')
        self._part_labels = labels
        self._part_var.set(labels[0])

        r1 = ctk.CTkFrame(parent, fg_color='transparent')
        r1.pack(fill='x', pady=6)
        ctk.CTkLabel(r1, text='Partición:', font=T.TYPE['body_bold'],
                     text_color=T.COLORS['on_surface_var'],
                     width=120, anchor='w').pack(side='left')
        ctk.CTkOptionMenu(r1, values=labels, variable=self._part_var,
                          width=400, height=30,
                          font=T.TYPE['body'],
                          dropdown_font=T.TYPE['body'],
                          command=lambda v: self._on_part_change()).pack(side='left')

        # New size
        r2 = ctk.CTkFrame(parent, fg_color='transparent')
        r2.pack(fill='x', pady=6)
        ctk.CTkLabel(r2, text='Nuevo tamaño:', font=T.TYPE['body_bold'],
                     text_color=T.COLORS['on_surface_var'],
                     width=120, anchor='w').pack(side='left')
        ctk.CTkEntry(r2, textvariable=self._size_gb_var, width=120, height=30,
                     font=T.TYPE['body'],
                     fg_color=T.COLORS['surface_c'],
                     border_color=T.COLORS['outline_var'],
                     text_color=T.COLORS['on_surface'],
                     placeholder_text='GB').pack(side='left', padx=4)
        ctk.CTkLabel(r2, text='GB', font=T.TYPE['caption'],
                     text_color=T.COLORS['outline']).pack(side='left')

        self._info_lbl = ctk.CTkLabel(parent, text='', font=T.TYPE['caption'],
                                        text_color=T.COLORS['on_surface_var'],
                                        wraplength=520, justify='left', anchor='w')
        self._info_lbl.pack(fill='x', pady=8)

        self._on_part_change()

    def _selected_partition(self):
        sel = self._part_var.get()
        try:
            idx = self._part_labels.index(sel)
            return self._partitions[idx]
        except (ValueError, IndexError):
            return None

    def _on_part_change(self):
        p = self._selected_partition()
        if not p:
            return
        cur_gb = int(p.get('size', 0) or 0) / (1024 ** 3)
        used_gb = int(p.get('used', 0) or 0) / (1024 ** 3)
        free_gb = int(p.get('free', 0) or 0) / (1024 ** 3)
        # Default new size = used + 10% margin (sensible shrink target)
        default_gb = max(1, used_gb * 1.1)
        if default_gb >= cur_gb:
            default_gb = max(1, cur_gb - 1)
        self._size_gb_var.set(f'{default_gb:.0f}')
        self._info_lbl.configure(
            text=(f'Tamaño actual: {cur_gb:.2f} GB  ·  '
                  f'Usado: {used_gb:.2f} GB  ·  Libre interno: {free_gb:.2f} GB\n'
                  f'No puedes encoger por debajo de los datos usados.'))

    def _validate(self):
        if not self._partitions:
            return False
        try:
            n = float(self._size_gb_var.get())
            return n > 0
        except (TypeError, ValueError):
            return False

    def _confirm(self):
        p = self._selected_partition()
        if not p:
            return
        try:
            new_gb = float(self._size_gb_var.get())
        except (TypeError, ValueError):
            return
        new_bytes = int(new_gb * 1024 ** 3)
        letter = p['letter']
        ops = self._ops
        on_done = self._on_done

        op_id = ops.start(f'Redimensionar {letter}: a {new_gb:.1f} GB', kind='task')

        def _w():
            try:
                cmd = f'Resize-Partition -DriveLetter {letter} -Size {new_bytes} -Confirm:$false'
                r = subprocess.run(['powershell', '-NoProfile', '-Command', cmd],
                                     capture_output=True, text=True, timeout=300,
                                     creationflags=SUBPROCESS_FLAGS)
                if r.returncode == 0:
                    ops.finish(op_id, status='done',
                                message=f'{letter}: redimensionada a {new_gb:.1f} GB.')
                else:
                    err = (r.stderr or r.stdout or 'fallo')[-160:]
                    ops.finish(op_id, status='error', message=err)
            except subprocess.TimeoutExpired:
                ops.finish(op_id, status='error', message='Timeout en Resize-Partition.')
            except Exception as e:
                ops.finish(op_id, status='error', message=str(e)[:140])
            finally:
                if on_done:
                    on_done()

        threading.Thread(target=_w, daemon=True).start()
        self._dismiss()


# =============================================================
#   3. Migrate OS to SSD (chunked clone)
# =============================================================

class MigrateOsOverlay(FormOverlay):
    """Bit-for-bit clone from a source disk to a target disk.
    Both must have valid `index` and the target must be ≥ source size."""

    def __init__(self, parent, source_disk: dict, all_disks: list, ops,
                 on_done: Callable = None):
        self._source = source_disk
        self._all = all_disks or []
        # Targets = all disks except source, with size >= source
        src_size = int(source_disk.get('size', 0) or 0)
        self._targets = [d for d in self._all
                          if d.get('index') != source_disk.get('index')
                          and int(d.get('size', 0) or 0) >= src_size]
        self._ops = ops
        self._on_done = on_done
        self._target_var = ctk.StringVar()
        super().__init__(parent,
                          icon='🚚',
                          title='Migrar SO a otro disco',
                          subtitle=(f'Clonará el Disco {source_disk["index"]} '
                                    f'({_fmt_size(src_size)}) bit-a-bit a un disco destino. '
                                    'TODOS los datos del destino se perderán.'),
                          confirm_label='Iniciar migración',
                          confirm_color=T.COLORS['error'],
                          typed_phrase=f'MIGRAR-{source_disk["index"]}',
                          width=620)

    def _build_body(self, parent):
        if not self._targets:
            ctk.CTkLabel(parent,
                         text=('No hay otros discos disponibles con capacidad '
                               'suficiente para alojar el origen.'),
                         font=T.TYPE['body'],
                         text_color=T.COLORS['warning'],
                         wraplength=520, justify='left').pack(pady=20)
            return

        labels = [self._label_for(d) for d in self._targets]
        self._target_labels = labels
        self._target_var.set(labels[0])

        r = ctk.CTkFrame(parent, fg_color='transparent')
        r.pack(fill='x', pady=6)
        ctk.CTkLabel(r, text='Destino:', font=T.TYPE['body_bold'],
                     text_color=T.COLORS['on_surface_var'],
                     width=110, anchor='w').pack(side='left')
        ctk.CTkOptionMenu(r, values=labels, variable=self._target_var,
                          width=420, height=30,
                          font=T.TYPE['body'],
                          dropdown_font=T.TYPE['body']).pack(side='left')

        # Warning card
        warn = ctk.CTkFrame(parent, fg_color=T.COLORS['error_container'],
                              corner_radius=T.RADIUS['md'])
        warn.pack(fill='x', pady=12)
        ctk.CTkLabel(warn, text='⚠  Esto puede tardar horas y sobrescribirá el destino.',
                     font=T.TYPE['body_bold'],
                     text_color=T.COLORS['on_error_container'],
                     wraplength=460, justify='left').pack(anchor='w', padx=12, pady=8)
        ctk.CTkLabel(warn,
                     text=('La operación corre en segundo plano: puedes navegar a otra '
                           'sección y seguir el progreso desde el dock inferior.'),
                     font=T.TYPE['caption'],
                     text_color=T.COLORS['on_error_container'],
                     wraplength=460, justify='left').pack(anchor='w', padx=12, pady=(0, 8))

    def _label_for(self, d):
        idx = d.get('index', '?')
        model = (d.get('model') or 'Desconocido')[:32]
        size = _fmt_size(d.get('size'))
        return f'Disco {idx}  ·  {model}  ·  {size}'

    def _selected_target(self):
        try:
            i = self._target_labels.index(self._target_var.get())
            return self._targets[i]
        except (ValueError, AttributeError, IndexError):
            return None

    def _validate(self):
        return self._selected_target() is not None

    def _confirm(self):
        target = self._selected_target()
        if not target:
            return
        ops = self._ops
        src_idx = self._source['index']
        dst_idx = target['index']
        src_size = int(self._source.get('size', 0) or 0)
        on_done = self._on_done

        cancel = threading.Event()
        op_id = ops.start(f'Migrar Disco {src_idx} → Disco {dst_idx}',
                            kind='task', on_cancel=cancel.set)

        def _w():
            t0 = time.time()
            copied = 0
            try:
                with open(f'\\\\.\\PhysicalDrive{src_idx}', 'rb') as src, \
                     open(f'\\\\.\\PhysicalDrive{dst_idx}', 'r+b') as dst:
                    chunk = 16 * 1024 * 1024  # 16MB
                    last_update = 0.0
                    while not cancel.is_set():
                        data = src.read(chunk)
                        if not data:
                            break
                        dst.write(data)
                        copied += len(data)
                        now = time.time()
                        if now - last_update >= 0.5:
                            pct = copied / src_size if src_size else 0
                            speed = copied / max(0.001, now - t0)
                            eta = (src_size - copied) / speed if speed and src_size else 0
                            ops.update(op_id, progress=pct,
                                        message=f'{_fmt_size(copied)} · {_fmt_size(int(speed))}/s',
                                        eta=eta)
                            last_update = now
                if cancel.is_set():
                    ops.finish(op_id, status='cancelled',
                                 message=f'Cancelado tras {_fmt_size(copied)}.')
                else:
                    ops.finish(op_id, status='done',
                                 message=f'{_fmt_size(copied)} clonados a Disco {dst_idx}.')
            except PermissionError:
                ops.finish(op_id, status='error',
                            message='Sin permisos o disco en uso. Cierra archivos y reintenta.')
            except Exception as e:
                ops.finish(op_id, status='error', message=str(e)[:140])
            finally:
                if on_done:
                    on_done()

        threading.Thread(target=_w, daemon=True).start()
        self._dismiss()


# =============================================================
#   4. Secure wipe (zero-fill)
# =============================================================

class SecureWipeOverlay(FormOverlay):
    """Overwrite the entire disk with zeros. One pass."""

    def __init__(self, parent, disk: dict, ops, on_done: Callable = None):
        self._disk = disk
        self._ops = ops
        self._on_done = on_done
        super().__init__(parent,
                          icon='🧹',
                          title=f'Borrado seguro · Disco {disk["index"]}',
                          subtitle=(f'Sobrescribirá los {_fmt_size(disk.get("size", 0))} del disco '
                                    'con ceros. Operación irreversible y puede tardar horas.'),
                          confirm_label='Iniciar borrado seguro',
                          confirm_color=T.COLORS['error'],
                          typed_phrase=f'BORRAR-{disk["index"]}',
                          width=560)

    def _build_body(self, parent):
        # Block disk 0 (system)
        if self._disk.get('index') == 0:
            ctk.CTkLabel(parent,
                         text=('🚫  No se permite borrar el Disco 0 (disco del sistema). '
                               'Si necesitas borrar el sistema, arranca desde un USB de '
                               'rescate y ejecuta el borrado desde ahí.'),
                         font=T.TYPE['body'],
                         text_color=T.COLORS['error'],
                         wraplength=480, justify='left').pack(pady=20)
            return

        ctk.CTkLabel(parent,
                     text=('• El disco se rellenará con ceros en bloques de 16 MB.\n'
                           '• Toda la estructura de particiones y datos se pierde.\n'
                           '• La operación corre en segundo plano y se puede cancelar '
                           'desde el dock de operaciones.'),
                     font=T.TYPE['body'],
                     text_color=T.COLORS['on_surface_var'],
                     wraplength=480, justify='left').pack(pady=8, anchor='w')

    def _validate(self):
        return self._disk.get('index') != 0

    def _confirm(self):
        if self._disk.get('index') == 0:
            return
        ops = self._ops
        idx = self._disk['index']
        size = int(self._disk.get('size', 0) or 0)
        on_done = self._on_done

        cancel = threading.Event()
        op_id = ops.start(f'Borrado seguro · Disco {idx}', kind='task',
                            on_cancel=cancel.set)

        def _w():
            t0 = time.time()
            written = 0
            try:
                chunk = bytes(16 * 1024 * 1024)  # 16 MB of zeros
                with open(f'\\\\.\\PhysicalDrive{idx}', 'r+b') as dst:
                    last_update = 0.0
                    while written < size and not cancel.is_set():
                        to_write = chunk if size - written >= len(chunk) else bytes(size - written)
                        dst.write(to_write)
                        written += len(to_write)
                        now = time.time()
                        if now - last_update >= 0.5:
                            pct = written / size if size else 0
                            speed = written / max(0.001, now - t0)
                            eta = (size - written) / speed if speed and size else 0
                            ops.update(op_id, progress=pct,
                                        message=f'{_fmt_size(written)} · {_fmt_size(int(speed))}/s',
                                        eta=eta)
                            last_update = now
                if cancel.is_set():
                    ops.finish(op_id, status='cancelled',
                                 message=f'Cancelado tras {_fmt_size(written)}.')
                else:
                    ops.finish(op_id, status='done',
                                 message=f'{_fmt_size(written)} sobrescritos.')
            except PermissionError:
                ops.finish(op_id, status='error',
                            message='Sin permisos o disco en uso. Desmonta y reintenta.')
            except Exception as e:
                ops.finish(op_id, status='error', message=str(e)[:140])
            finally:
                if on_done:
                    on_done()

        threading.Thread(target=_w, daemon=True).start()
        self._dismiss()
