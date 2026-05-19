"""
GRK DISK MASTER PRO
===================
Herramienta profesional de gestión de discos y análisis forense.
Requiere privilegios de administrador.

(c) 2024 GRK Studio
"""

import customtkinter as ctk
import threading
import queue
import time
import hashlib
from tkinter import messagebox, ttk
import os
import sys
import subprocess

# Flag to hide PowerShell/CMD windows
SUBPROCESS_FLAGS = subprocess.CREATE_NO_WINDOW if hasattr(subprocess, 'CREATE_NO_WINDOW') else 0x08000000


# --- MODERN THEME CONFIGURATION (Obsidian Glass) ---
ctk.set_appearance_mode("Dark")

# Paleta Profesional
THEME = {
    "bg": "#121212",            # Fondo casi negro
    "sidebar": "#1e1e1e",       # Lateral gris oscuro
    "card": "#2b2b2b",          # Tarjetas elevadas
    "card_hover": "#3a3a3a",
    "accent": "#3f51b5",        # Índigo (Primario)
    "accent_hover": "#5c6bc0",
    "danger": "#cf6679",        # Rojo suave (Material Design Error)
    "success": "#03dac6",       # Teal (Exito)
    "text_h1": "#ffffff",
    "text_body": "#b0b0b0",
    "part_data": "#3949ab",     # Azul para datos
    "part_sys": "#37474f",      # Gris azulado para sistema
    "part_empty": "#121212"     # Vacio
}

# Fuente Nativa Windows
FONT_MAIN = "Segoe UI"
FONT_MONO = "Consolas"

class DiskManagerApp(ctk.CTk):
    def __init__(self):
        super().__init__()

        self.title("GRK Disk Master | Pro v1.0")
        self.geometry("1200x750")
        self.minsize(900, 600)  # Minimum size for small screens
        self.configure(fg_color=THEME["bg"])
        
        # Grid Layout
        self.grid_columnconfigure(1, weight=1)
        self.grid_rowconfigure(0, weight=1)

        # 1. SIDEBAR MODERNO (smaller width for small screens)
        self.sidebar = ctk.CTkFrame(self, width=200, corner_radius=0, fg_color=THEME["sidebar"])
        self.sidebar.grid(row=0, column=0, sticky="nsew")
        
        self._draw_sidebar()

        # 2. AREA PRINCIPAL
        self.main_area = ctk.CTkFrame(self, fg_color=THEME["bg"], corner_radius=0)
        self.main_area.grid(row=0, column=1, sticky="nsew", padx=20, pady=20)

        
        # Inicialización
        self.sys_tool = None
        self.disks_cache = []
        
        # Loader Elegante
        self.loading_lbl = ctk.CTkLabel(self.main_area, text="Iniciando motor de disco...", font=(FONT_MAIN, 16))
        self.loading_lbl.place(relx=0.5, rely=0.5, anchor="center")
        
        threading.Thread(target=self._async_init, daemon=True).start()

    def _draw_sidebar(self):
        # Titulo
        ctk.CTkLabel(self.sidebar, text="GRK Disk Master", font=(FONT_MAIN, 22, "bold"), text_color=THEME["accent"]).pack(pady=(40, 5), padx=20, anchor="w")
        ctk.CTkLabel(self.sidebar, text="Professional Edition", font=(FONT_MAIN, 11), text_color=THEME["text_body"]).pack(pady=(0, 30), padx=20, anchor="w")
        
        # Botones Nav
        self._nav_btn("DISCOS Y VOLÚMENES", "MAIN")
        self._nav_btn("SALUD S.M.A.R.T", "HEALTH")
        self._nav_btn("USB BOOTEABLE", "USB")
        self._nav_btn("LINUX PREP", "LINUX")
        
        # Footer
        ctk.CTkLabel(self.sidebar, text="v1.0.0 Pro", font=(FONT_MAIN, 10), text_color="#555").pack(side="bottom", pady=20)

    def _nav_btn(self, text, view):
        btn = ctk.CTkButton(self.sidebar, text=text, fg_color="transparent", hover_color=THEME["card"], 
                            anchor="w", height=50, font=(FONT_MAIN, 14), 
                            command=lambda: self._nav(view))
        btn.pack(fill="x", padx=10, pady=2)

    def _async_init(self):
        try:
            from core.sys_tools import DiskSystem
            self.sys_tool = DiskSystem()
            self.disks_cache = self.sys_tool.get_physical_disks()
            
            # Check SMART health for notifications
            self.after(0, self._check_smart_notifications)
            self.after(0, lambda: self._nav("MAIN"))
        except Exception as e:
            self.after(0, lambda: self.loading_lbl.configure(text=f"Error Crítico: {e}"))

    def _check_smart_notifications(self):
        """Check disk health and show notifications for problems"""
        warnings = []
        critical = []
        
        for d in self.disks_cache:
            try:
                health = self.sys_tool.get_disk_health_details(d['index'])
                status = health.get('Status', 'OK')
                temp = health.get('Temperature', 'N/A')
                wear = health.get('Wear', 'N/A')
                
                # Check temperature
                if temp != 'N/A':
                    try:
                        temp_val = int(temp.replace(" °C", "").replace("°C", ""))
                        if temp_val > 60:
                            critical.append(f"🔥 Disco {d['index']} ({d['model'][:20]}): Temperatura CRÍTICA ({temp_val}°C)")
                        elif temp_val > 50:
                            warnings.append(f"⚠️ Disco {d['index']}: Temperatura alta ({temp_val}°C)")
                    except: pass
                
                # Check status
                if status in ['Warning', 'WARNING']:
                    warnings.append(f"⚠️ Disco {d['index']} ({d['model'][:20]}): Estado = {status}")
                elif status in ['Critical', 'CRITICAL', 'Unhealthy']:
                    critical.append(f"🚨 Disco {d['index']} ({d['model'][:20]}): Estado CRÍTICO")
                
                # Check wear (SSD life)
                if wear != 'N/A' and "%" in str(wear):
                    try:
                        wear_val = int(wear.replace("%", "").replace(" vida", "").strip())
                        if wear_val < 20:
                            critical.append(f"💀 Disco {d['index']} ({d['model'][:20]}): SSD casi agotado ({wear_val}% vida)")
                        elif wear_val < 50:
                            warnings.append(f"⚠️ Disco {d['index']}: SSD desgastándose ({wear_val}% vida)")
                    except: pass
                    
            except Exception as e:
                pass
        
        # Show notifications
        if critical:
            self.after(500, lambda: messagebox.showwarning("🚨 ALERTA CRÍTICA DE DISCO", 
                "Se detectaron problemas CRÍTICOS:\n\n" + "\n".join(critical) + 
                "\n\n¡Respalda tus datos INMEDIATAMENTE!"))
        elif warnings:
            self.after(500, lambda: messagebox.showinfo("⚠️ Advertencias de Disco",
                "Se detectaron advertencias:\n\n" + "\n".join(warnings) +
                "\n\nRevisa la sección SALUD S.M.A.R.T para más detalles."))

    def _nav(self, vista):
        for w in self.main_area.winfo_children(): w.destroy()
        
        if vista == "MAIN": self._view_partition_manager()
        elif vista == "HEALTH": self._view_health()
        elif vista == "USB": self._view_usb_creator()
        elif vista == "LINUX": self._view_linux()

    def _refresh_data(self):
        def _bg():
            self.disks_cache = self.sys_tool.get_physical_disks()
            self.after(0, lambda: self._nav("MAIN"))
        threading.Thread(target=_bg, daemon=True).start()

    # ========================================================
    # VISTA 1: PARTITION MANAGER (MODERNO)
    # ========================================================
    def _view_partition_manager(self):
        # Header
        top = ctk.CTkFrame(self.main_area, fg_color="transparent")
        top.pack(fill="x", pady=(0, 20))
        
        ctk.CTkLabel(top, text="Mis Unidades", font=(FONT_MAIN, 28, "bold"), text_color=THEME["text_h1"]).pack(side="left")
        ctk.CTkButton(top, text="🔄 Actualizar", width=120, fg_color=THEME["card"], hover_color=THEME["card_hover"], 
                      command=self._refresh_data).pack(side="right")

        # Scroll Area
        self.scroll = ctk.CTkScrollableFrame(self.main_area, fg_color="transparent")
        self.scroll.pack(fill="both", expand=True)

        if not self.disks_cache:
            ctk.CTkLabel(self.scroll, text="No se detectaron discos.", font=(FONT_MAIN, 16)).pack(pady=50)
            return

        for d in self.disks_cache:
            self._render_disk_card(d)

    def _render_disk_card(self, d):
        # Compact Card
        card = ctk.CTkFrame(self.scroll, fg_color=THEME["card"], corner_radius=8)
        card.pack(fill="x", pady=6)
        
        # === HEADER ROW ===
        header = ctk.CTkFrame(card, fg_color="#1e1e1e", corner_radius=6)
        header.pack(fill="x", padx=2, pady=2)
        
        h_inner = ctk.CTkFrame(header, fg_color="transparent")
        h_inner.pack(fill="x", padx=12, pady=8)
        
        # Left: Type indicator + Name
        disk_type = str(d.get('type', 'HDD')).upper()
        bus = str(d.get('bus', '')).upper()
        
        if "NVME" in bus or "NVME" in disk_type:
            type_ind = "NVMe"
            ind_color = "#2196f3"
        elif "SSD" in disk_type:
            type_ind = "SSD"
            ind_color = "#4caf50"
        else:
            type_ind = "HDD"
            ind_color = "#ff9800"
        
        # Type indicator (small box)
        ind = ctk.CTkFrame(h_inner, fg_color=ind_color, width=40, height=20, corner_radius=3)
        ind.pack(side="left")
        ind.pack_propagate(False)
        ctk.CTkLabel(ind, text=type_ind, font=(FONT_MONO, 9, "bold"), text_color="white").place(relx=0.5, rely=0.5, anchor="center")
        
        # Disk name
        ctk.CTkLabel(h_inner, text=d.get('model', 'Unknown'), font=(FONT_MAIN, 13, "bold"), text_color="white").pack(side="left", padx=10)
        ctk.CTkLabel(h_inner, text=f"#{d['index']}", font=(FONT_MONO, 10), text_color="#666").pack(side="left")
        
        # Right: Status badges (compact)
        health = d.get('health', 'Unknown')
        h_color = "#2e7d32" if health == "Healthy" else "#f57c00" if health == "Warning" else "#c62828"
        
        ctk.CTkLabel(h_inner, text=d.get('style', '?'), font=(FONT_MONO, 9), text_color="#888", 
                     fg_color="#2a2a2a", corner_radius=3, width=35).pack(side="right", padx=2)
        ctk.CTkLabel(h_inner, text=health[:3].upper() if health else "UNK", font=(FONT_MONO, 9), text_color="white",
                     fg_color=h_color, corner_radius=3, width=35).pack(side="right", padx=2)
        
        # === INFO ROW (compact single line) ===
        info_row = ctk.CTkFrame(card, fg_color="transparent", height=24)
        info_row.pack(fill="x", padx=12, pady=4)
        
        size_str = self.sys_tool.format_size(d.get('size', 0))
        info_text = f"{size_str}  •  {d.get('bus', 'N/A')}  •  {d.get('status', 'Online')}"
        ctk.CTkLabel(info_row, text=info_text, font=(FONT_MAIN, 10), text_color="#888").pack(side="left")
        
        # Temp & Hours (async loaded)
        self.temp_lbl = ctk.CTkLabel(info_row, text="", font=(FONT_MONO, 10), text_color="#666")
        self.temp_lbl.pack(side="right")
        temp_ref = self.temp_lbl
        threading.Thread(target=lambda: self._load_temp(d, temp_ref), daemon=True).start()
        
        # === PARTITION BAR ===
        bar_frame = ctk.CTkFrame(card, height=24, fg_color="#0d0d0d", corner_radius=4)
        bar_frame.pack(fill="x", padx=12, pady=4)
        bar_frame.pack_propagate(False)
        
        # === PARTITION LIST (compact) ===
        list_frame = ctk.CTkFrame(card, fg_color="transparent")
        list_frame.pack(fill="x", padx=12, pady=2)
        
        # === ACTIONS (small inline buttons) ===
        act_row = ctk.CTkFrame(card, fg_color="transparent")
        act_row.pack(fill="x", padx=12, pady=6)
        
        ctk.CTkButton(act_row, text="Herramientas", width=80, height=24, font=(FONT_MAIN, 10),
                      fg_color="#333", hover_color="#444", command=lambda: self._open_tools(d)).pack(side="right", padx=2)
        ctk.CTkButton(act_row, text="SMART", width=55, height=24, font=(FONT_MAIN, 10),
                      fg_color="#333", hover_color="#444", command=lambda: self._show_smart_details(d)).pack(side="right", padx=2)
        
        # Load partitions
        threading.Thread(target=lambda: self._load_parts_logic(d, bar_frame, list_frame), daemon=True).start()

    def _load_temp(self, d, lbl):
        try:
            h = self.sys_tool.get_disk_health_details(d['index'])
            temp = h.get('Temperature', '')
            hours = ""
            for r in h.get('Table', []):
                if r.get('ID') == 9:
                    hours = f"{r.get('Raw', 0):,}h"
                    break
            txt = f"{temp}  {hours}".strip()
            col = "#4caf50" if temp and int(str(temp).replace("°C","").replace(" ","") or 0) < 50 else "#ff9800"
            self.after(0, lambda: lbl.configure(text=txt, text_color=col))
        except: pass

    def _show_smart_details(self, d):
        win = ctk.CTkToplevel(self)
        win.title(f"SMART - {d['model'][:25]}")
        win.geometry("550x380")
        win.configure(fg_color=THEME["bg"])
        win.resizable(False, False)
        win.transient(self)
        win.grab_set()
        
        ctk.CTkLabel(win, text=f"S.M.A.R.T • Disco {d['index']}", font=(FONT_MAIN, 12, "bold")).pack(pady=8)
        
        table = ctk.CTkScrollableFrame(win, fg_color="#1a1a1a")
        table.pack(fill="both", expand=True, padx=12, pady=6)
        
        h = ctk.CTkFrame(table, fg_color="#2a2a2a")
        h.pack(fill="x")
        for c, w in [("ID", 40), ("Atributo", 150), ("Actual", 50), ("Raw", 80)]:
            ctk.CTkLabel(h, text=c, font=(FONT_MAIN, 10, "bold"), width=w).pack(side="left", padx=3, pady=4)
        
        loading = ctk.CTkLabel(table, text="Cargando...", text_color="gray")
        loading.pack(pady=15)
        
        def _load():
            data = self.sys_tool.get_disk_health_details(d['index'])
            self.after(0, lambda: loading.destroy())
            for i, row in enumerate(data.get('Table', [])):
                bg = "#1f1f1f" if i % 2 else "#252525"
                r = ctk.CTkFrame(table, fg_color=bg, height=22)
                r.pack(fill="x")
                
                attr_id = row.get('ID', 0)
                raw = row.get('Raw', 0)
                tc = "#f44336" if attr_id in [5, 197, 198] and raw > 0 else "white"
                
                ctk.CTkLabel(r, text=str(attr_id), font=(FONT_MONO, 10), width=40, text_color=tc).pack(side="left", padx=3, pady=2)
                ctk.CTkLabel(r, text=row.get('Name', '?')[:20], font=(FONT_MAIN, 10), width=150, text_color=tc).pack(side="left", padx=3, pady=2)
                ctk.CTkLabel(r, text=str(row.get('Current', '-')), font=(FONT_MONO, 10), width=50).pack(side="left", padx=3, pady=2)
                ctk.CTkLabel(r, text=str(raw), font=(FONT_MONO, 10), width=80, text_color=tc).pack(side="left", padx=3, pady=2)
        
        threading.Thread(target=_load, daemon=True).start()

    def _btn_icon(self, parent, text, col, cmd):
        ctk.CTkButton(parent, text=text, fg_color=col, width=80, height=24, font=(FONT_MAIN, 10), command=cmd).pack(side="right", padx=2)


    def _load_parts_logic(self, d, visual, table):
        try:
            parts = self.sys_tool.get_partitions(d['index'])
            self.after(0, lambda: self._draw_visuals(d, parts, visual, table))
        except: pass

    def _draw_visuals(self, disk, parts, visual_frame, table_frame):
        # Check if frames still exist before operating
        try:
            if not visual_frame.winfo_exists() or not table_frame.winfo_exists():
                return
        except:
            return
            
        # Limpiar
        try:
            for w in visual_frame.winfo_children(): w.destroy()
            for w in table_frame.winfo_children(): w.destroy()
        except:
            return
        
        # FONDO DE LA BARRA (gris oscuro = espacio libre)
        try:
            visual_frame.configure(fg_color="#1a1a1a")
        except:
            return
        
        total_disk = float(disk['size']) or 1
        
        # Calculate total USED space from all partitions
        total_used = 0
        for p in parts:
            # Try to get actual used space from partition, fallback to partition size
            used = p.get('used', p.get('size', 0))
            total_used += int(used)
        
        # Calculate percentage
        used_percent = (total_used / total_disk) * 100 if total_disk > 0 else 0
        free_space = total_disk - total_used
        
        # Format sizes for display
        used_gb = total_used / (1024**3)
        total_gb = total_disk / (1024**3)
        free_gb = free_space / (1024**3)
        
        # === VISUAL BAR: Simple Used/Free Bar ===
        # Used space bar (blue)
        used_width = total_used / total_disk
        if used_width > 0.005:  # Minimum visible width
            used_bar = ctk.CTkFrame(visual_frame, fg_color="#1976d2", corner_radius=0)
            used_bar.place(relx=0, rely=0, relwidth=used_width, relheight=1)
            
            # Color based on usage
            if used_percent >= 90:
                used_bar.configure(fg_color="#c62828")  # Red - Critical
            elif used_percent >= 75:
                used_bar.configure(fg_color="#ff9800")  # Orange - Warning
            elif used_percent >= 50:
                used_bar.configure(fg_color="#1976d2")  # Blue - Normal
            else:
                used_bar.configure(fg_color="#2e7d32")  # Green - Plenty of space
        
        # Center label showing usage
        usage_text = f"{used_gb:.1f} GB / {total_gb:.1f} GB ({used_percent:.0f}% usado)"
        lbl = ctk.CTkLabel(visual_frame, text=usage_text, font=(FONT_MAIN, 11, "bold"), 
                           text_color="white", fg_color="transparent")
        lbl.place(relx=0.5, rely=0.5, anchor="center")

        # === LIST TABLE RENDERER ===
        sorted_p = sorted(parts, key=lambda x: int(x.get('offset', 0)))
        
        if not sorted_p:
             ctk.CTkLabel(table_frame, text="Disco Vacío / Sin inicializar", text_color="gray").pack()
             return

        for p in sorted_p:
            row = ctk.CTkFrame(table_frame, fg_color="transparent")
            row.pack(fill="x", pady=4)
            
            # Icono + Info
            ltr = p.get('letter', '*')
            sz_str = self.sys_tool.format_size(p['size'])
            info = f"Volumen {ltr}  |  {p.get('type','PK')}  |  {sz_str}"
            
            ctk.CTkLabel(row, text="💿", font=(FONT_MAIN, 16)).pack(side="left", padx=5)
            ctk.CTkLabel(row, text=info, font=(FONT_MAIN, 13), text_color="#ddd").pack(side="left", padx=10)
            
            # Botones Accion
            acts = ctk.CTkFrame(row, fg_color="transparent")
            acts.pack(side="right")
            
            self._mini_btn(acts, "Analizar", lambda l=p.get('letter'): self._console_scan(l))
            self._mini_btn(acts, "Formatear", lambda: self._action("FMT", disk, p), THEME["card_hover"])
            self._mini_btn(acts, "Borrar", lambda: self._action("DEL", disk, p), THEME["danger"])



    def _draw_chunk(self, parent, off, sz, total, txt, col, is_empty):
        rx = off / total
        rw = sz / total
        if rw < 0.001: rw = 0.002
        
        border_col = "#333" if is_empty else "#000"
        
        f = ctk.CTkFrame(parent, fg_color=col, corner_radius=0, border_width=1, border_color=border_col)
        f.place(relx=rx, rely=0, relwidth=rw, relheight=1)
        
        if rw > 0.05 and txt:
            t_col = "gray" if is_empty else "white"
            ctk.CTkLabel(f, text=txt, font=(FONT_MAIN, 9, "bold"), text_color=t_col).place(relx=0.5, rely=0.5, anchor="center")


    def _mini_btn(self, parent, txt, cmd, col=THEME["card_hover"]):
        ctk.CTkButton(parent, text=txt, width=70, height=24, fg_color=col, font=(FONT_MAIN, 11), command=cmd).pack(side="left", padx=2)

    def _action(self, act, d, p):
        if not messagebox.askyesno("Confirmar", "Esta acción puede destruir datos. ¿Continuar?"): return
        if act == "DEL": self.sys_tool.delete_partition(d['index'], p['number'])
        if act == "FMT": self.sys_tool.format_partition(p.get('letter'))
        self._refresh_data()

    # ==========================
    # MODALS & TOOLS
    # ==========================
    _active_tools_window = None  # Singleton tracker
    
    def _open_tools(self, d):
        # Prevent multiple windows
        if DiskManagerApp._active_tools_window is not None:
            try:
                DiskManagerApp._active_tools_window.focus_force()
                return
            except:
                DiskManagerApp._active_tools_window = None
        
        w = ctk.CTkToplevel(self)
        DiskManagerApp._active_tools_window = w
        
        w.geometry("550x550")
        w.title(f"Herramientas | Disco {d['index']}")
        w.configure(fg_color=THEME["bg"])
        w.resizable(False, False)
        
        # Make modal
        w.transient(self)
        w.grab_set()
        w.focus_force()
        
        # Cleanup on close
        def on_close():
            DiskManagerApp._active_tools_window = None
            w.destroy()
        w.protocol("WM_DELETE_WINDOW", on_close)
        
        # Header
        ctk.CTkLabel(w, text=f"Disco {d['index']}: {d['model'][:30]}", font=(FONT_MAIN, 14, "bold")).pack(pady=(10, 2))
        ctk.CTkLabel(w, text=self.sys_tool.format_size(d['size']), font=(FONT_MAIN, 10), text_color="#666").pack()
        
        # Scrollable container for all sections
        scroll_container = ctk.CTkScrollableFrame(w, fg_color="transparent", height=420)
        scroll_container.pack(fill="both", expand=True, padx=5, pady=5)
        
        # SECTION 1: GESTIÓN DE DISCO
        sec1 = ctk.CTkFrame(scroll_container, fg_color=THEME["card"], corner_radius=6)
        sec1.pack(fill="x", padx=8, pady=4)
        ctk.CTkLabel(sec1, text="GESTIÓN DE DISCO", font=(FONT_MONO, 9, "bold"), text_color="#2196f3").pack(anchor="w", padx=10, pady=3)

        
        def _do(cmd):
            on_close()
            if cmd == "INIT": self.sys_tool.initialize_disk(d['index'])
            if cmd == "WIPE": self.sys_tool.factory_reset_disk(d['index'])
            self._refresh_data()

        self._tool_row(sec1, "Reparar Disco RAW", "Repara disco no reconocido", lambda: _do("INIT"))
        self._tool_row(sec1, "Inicializar Disco", "Convertir a GPT/MBR", lambda: [on_close(), self._initialize_disk_ui(d)], "#1565c0")
        self._tool_row(sec1, "Crear Partición", "Nueva partición en disco", lambda: [on_close(), self._create_partition(d)], "#1565c0")
        self._tool_row(sec1, "Redimensionar", "Cambiar tamaño de partición", lambda: [on_close(), self._resize_partition_ui(d)], "#00897b")
        self._tool_row(sec1, "Limpiar Disco", "Elimina todas las particiones", lambda: _do("WIPE"), "#ff9800")
        self._tool_row(sec1, "Borrado Seguro", "Sobrescribe con ceros (irrecuperable)", lambda: [on_close(), self._secure_wipe(d)], "#c62828")

        # SECTION 2: MIGRATION
        sec_mig = ctk.CTkFrame(scroll_container, fg_color=THEME["card"], corner_radius=6)
        sec_mig.pack(fill="x", padx=8, pady=4)
        ctk.CTkLabel(sec_mig, text="MIGRACIÓN", font=(FONT_MONO, 9, "bold"), text_color="#ff9800").pack(anchor="w", padx=10, pady=3)
        
        self._tool_row(sec_mig, "Migrar SO a SSD", "Clonar sistema a disco nuevo", lambda: [on_close(), self._migrate_os_ui(d)], "#ff5722")

        # SECTION 3: FORENSICS
        sec2 = ctk.CTkFrame(scroll_container, fg_color=THEME["card"], corner_radius=6)
        sec2.pack(fill="x", padx=8, pady=4)
        ctk.CTkLabel(sec2, text="ANÁLISIS FORENSE", font=(FONT_MONO, 9, "bold"), text_color="#4caf50").pack(anchor="w", padx=10, pady=3)
        
        self._tool_row(sec2, "Inspector Hex", "Ver sectores en hexadecimal", lambda: [on_close(), self._open_hex(d)])
        self._tool_row(sec2, "Clonar Disco", "Crear imagen .img completa", lambda: [on_close(), self._start_imaging(d)], "#1565c0")
        self._tool_row(sec2, "Restaurar Imagen", "Escribir .img al disco", lambda: [on_close(), self._restore_image(d)], "#e65100")
        self._tool_row(sec2, "Recuperar Archivos", "Buscar archivos eliminados", lambda: [on_close(), self._start_carving(d)], "#7b1fa2")
        
        # Close button (outside scroll, at bottom of window)
        ctk.CTkButton(w, text="Cerrar", width=100, height=26, fg_color="#333", 
                      command=on_close).pack(pady=8)



    def _tool_row(self, p, title, sub, cmd, col="#444"):
        r = ctk.CTkFrame(p, fg_color="transparent")
        r.pack(fill="x", pady=2, padx=8)
        ctk.CTkLabel(r, text=title, font=(FONT_MAIN, 11, "bold"), width=140, anchor="w").pack(side="left")
        ctk.CTkLabel(r, text=sub, font=(FONT_MAIN, 9), text_color="#666").pack(side="left")
        ctk.CTkButton(r, text="▶", fg_color=col, hover_color="#555", width=30, height=22, 
                      font=(FONT_MAIN, 9), command=cmd).pack(side="right")

    # ========================================================
    # INITIALIZE DISK UI (Convert to GPT/MBR)
    # ========================================================
    def _initialize_disk_ui(self, d):
        win = ctk.CTkToplevel(self)
        win.title("Inicializar Disco")
        win.geometry("400x250")
        win.configure(fg_color=THEME["bg"])
        win.resizable(False, False)
        win.transient(self)
        win.grab_set()
        
        ctk.CTkLabel(win, text=f"Inicializar Disco {d['index']}", font=(FONT_MAIN, 14, "bold")).pack(pady=15)
        ctk.CTkLabel(win, text=f"{d['model']}", font=(FONT_MAIN, 10), text_color="#666").pack()
        
        form = ctk.CTkFrame(win, fg_color=THEME["card"])
        form.pack(fill="x", padx=20, pady=15)
        
        ctk.CTkLabel(form, text="Selecciona el estilo de partición:", font=(FONT_MAIN, 11)).pack(pady=10)
        
        style_var = ctk.StringVar(value="GPT")
        ctk.CTkRadioButton(form, text="GPT (Recomendado para UEFI)", variable=style_var, value="GPT", font=(FONT_MAIN, 10)).pack(pady=5)
        ctk.CTkRadioButton(form, text="MBR (Para sistemas Legacy/BIOS)", variable=style_var, value="MBR", font=(FONT_MAIN, 10)).pack(pady=5)
        
        status_lbl = ctk.CTkLabel(win, text="", font=(FONT_MAIN, 10), text_color="#888")
        status_lbl.pack(pady=5)
        
        btn = ctk.CTkButton(win, text="Inicializar", height=32, fg_color="#1565c0")
        btn.pack(pady=10)
        
        def _init():
            if not messagebox.askyesno("Confirmar", f"¿Inicializar Disco {d['index']} como {style_var.get()}?\n\nEsto eliminará todas las particiones existentes."):
                return
            
            btn.configure(state="disabled", text="Procesando...")
            status_lbl.configure(text="Inicializando disco...", text_color="yellow")
            
            def _worker():
                import subprocess
                try:
                    script = f"""
select disk {d['index']}
clean
convert {style_var.get().lower()}
exit
"""
                    script_path = os.path.join(os.environ['TEMP'], 'grk_init.txt')
                    with open(script_path, 'w') as f:
                        f.write(script)
                    
                    result = subprocess.run(["diskpart", "/s", script_path], capture_output=True, text=True, timeout=60, creationflags=SUBPROCESS_FLAGS)
                    
                    self.after(0, lambda: [
                        status_lbl.configure(text=f"✓ Disco inicializado como {style_var.get()}", text_color="#4caf50"),
                        btn.configure(state="normal", text="Inicializar"),
                        messagebox.showinfo("Completado", f"Disco {d['index']} inicializado como {style_var.get()}.\n\nAhora puedes crear particiones.")
                    ])
                    self._refresh_data()
                except Exception as e:
                    self.after(0, lambda: [
                        status_lbl.configure(text=f"Error: {str(e)[:30]}", text_color="red"),
                        btn.configure(state="normal", text="Inicializar")
                    ])
            
            threading.Thread(target=_worker, daemon=True).start()
        
        btn.configure(command=_init)

    # ========================================================
    # CREATE PARTITION (New partition on disk)
    # ========================================================
    def _create_partition(self, d):
        win = ctk.CTkToplevel(self)
        win.title("Crear Partición")
        win.geometry("450x380")
        win.configure(fg_color=THEME["bg"])
        win.resizable(False, False)
        win.transient(self)
        win.grab_set()
        
        ctk.CTkLabel(win, text=f"Crear Partición en Disco {d['index']}", font=(FONT_MAIN, 14, "bold")).pack(pady=10)
        
        form = ctk.CTkFrame(win, fg_color=THEME["card"])
        form.pack(fill="x", padx=15, pady=8)
        
        # Partition Style
        row1 = ctk.CTkFrame(form, fg_color="transparent")
        row1.pack(fill="x", padx=10, pady=6)
        ctk.CTkLabel(row1, text="Estilo:", font=(FONT_MAIN, 10), width=80, anchor="w").pack(side="left")
        style_var = ctk.StringVar(value="GPT")
        ctk.CTkRadioButton(row1, text="GPT", variable=style_var, value="GPT", font=(FONT_MAIN, 9)).pack(side="left", padx=5)
        ctk.CTkRadioButton(row1, text="MBR", variable=style_var, value="MBR", font=(FONT_MAIN, 9)).pack(side="left", padx=5)
        
        # File System
        row2 = ctk.CTkFrame(form, fg_color="transparent")
        row2.pack(fill="x", padx=10, pady=6)
        ctk.CTkLabel(row2, text="Sistema:", font=(FONT_MAIN, 10), width=80, anchor="w").pack(side="left")
        fs_var = ctk.StringVar(value="NTFS")
        ctk.CTkRadioButton(row2, text="NTFS", variable=fs_var, value="NTFS", font=(FONT_MAIN, 9)).pack(side="left", padx=5)
        ctk.CTkRadioButton(row2, text="exFAT", variable=fs_var, value="exFAT", font=(FONT_MAIN, 9)).pack(side="left", padx=5)
        ctk.CTkRadioButton(row2, text="FAT32", variable=fs_var, value="FAT32", font=(FONT_MAIN, 9)).pack(side="left", padx=5)
        
        # Label
        row3 = ctk.CTkFrame(form, fg_color="transparent")
        row3.pack(fill="x", padx=10, pady=6)
        ctk.CTkLabel(row3, text="Etiqueta:", font=(FONT_MAIN, 10), width=80, anchor="w").pack(side="left")
        label_var = ctk.StringVar(value="Nuevo Volumen")
        ctk.CTkEntry(row3, textvariable=label_var, width=180).pack(side="left")
        
        # Drive Letter
        row4 = ctk.CTkFrame(form, fg_color="transparent")
        row4.pack(fill="x", padx=10, pady=6)
        ctk.CTkLabel(row4, text="Letra:", font=(FONT_MAIN, 10), width=80, anchor="w").pack(side="left")
        letters = [chr(i) for i in range(ord('D'), ord('Z')+1)]
        letter_combo = ctk.CTkComboBox(row4, values=letters, width=70)
        letter_combo.pack(side="left")
        letter_combo.set("D")
        
        status_lbl = ctk.CTkLabel(win, text="", font=(FONT_MAIN, 10), text_color="#888")
        status_lbl.pack(pady=5)
        
        btn = ctk.CTkButton(win, text="Crear Partición", height=32, fg_color="#2e7d32")
        btn.pack(pady=10)
        
        def _create():
            if not messagebox.askyesno("Confirmar", 
                f"¿Crear partición {fs_var.get()} en Disco {d['index']}?\n\n"
                "ADVERTENCIA: Esto borrará todos los datos del disco."):
                return
            
            btn.configure(state="disabled", text="Procesando...")
            status_lbl.configure(text="Creando partición...", text_color="yellow")
            
            def _worker():
                import subprocess
                try:
                    style = style_var.get().lower()
                    fs = fs_var.get()
                    if fs == "exFAT":
                        fs_cmd = "exfat"
                    else:
                        fs_cmd = fs.lower()
                    label = label_var.get()
                    letter = letter_combo.get()
                    
                    script = f"""select disk {d['index']}
clean
convert {style}
create partition primary
format fs={fs_cmd} label="{label}" quick
assign letter={letter}
exit"""
                    
                    script_path = os.path.join(os.environ['TEMP'], 'grk_partition.txt')
                    with open(script_path, 'w', encoding='utf-8') as f:
                        f.write(script)
                    
                    result = subprocess.run(
                        ["diskpart", "/s", script_path], 
                        capture_output=True, 
                        text=True, 
                        timeout=120,
                        creationflags=subprocess.CREATE_NO_WINDOW
                    )
                    
                    if "correctamente" in result.stdout.lower() or "successfully" in result.stdout.lower() or result.returncode == 0:
                        self.after(0, lambda: [
                            status_lbl.configure(text=f"✓ Partición {letter}: creada exitosamente", text_color="#4caf50"),
                            btn.configure(state="normal", text="Crear Partición"),
                            messagebox.showinfo("Completado", f"Partición creada exitosamente.\n\nDisco {d['index']} → {letter}:\nFormato: {fs_var.get()}")
                        ])
                    else:
                        error_msg = result.stderr or result.stdout[-200:] if result.stdout else "Error desconocido"
                        self.after(0, lambda: [
                            status_lbl.configure(text=f"Error: {error_msg[:40]}", text_color="red"),
                            btn.configure(state="normal", text="Crear Partición")
                        ])
                    
                    self._refresh_data()
                except subprocess.TimeoutExpired:
                    self.after(0, lambda: [
                        status_lbl.configure(text="Error: Tiempo agotado", text_color="red"),
                        btn.configure(state="normal", text="Crear Partición")
                    ])
                except Exception as e:
                    self.after(0, lambda: [
                        status_lbl.configure(text=f"Error: {str(e)[:30]}", text_color="red"),
                        btn.configure(state="normal", text="Crear Partición")
                    ])
            
            threading.Thread(target=_worker, daemon=True).start()
        
        btn.configure(command=_create)

    # ========================================================
    # RESIZE PARTITION (Non-destructive resize)
    # ========================================================
    def _resize_partition_ui(self, d):
        win = ctk.CTkToplevel(self)
        win.title("Redimensionar Partición")
        win.geometry("500x400")
        win.configure(fg_color=THEME["bg"])
        win.resizable(False, False)
        win.transient(self)
        win.grab_set()
        
        ctk.CTkLabel(win, text=f"Redimensionar Partición - Disco {d['index']}", font=(FONT_MAIN, 14, "bold")).pack(pady=12)
        
        # Get partitions for this disk
        parts = self.sys_tool.get_partitions(d['index'])
        
        if not parts:
            ctk.CTkLabel(win, text="No hay particiones para redimensionar", text_color="#888").pack(pady=20)
            return
        
        form = ctk.CTkFrame(win, fg_color=THEME["card"])
        form.pack(fill="x", padx=15, pady=10)
        
        # Partition selector
        row1 = ctk.CTkFrame(form, fg_color="transparent")
        row1.pack(fill="x", padx=10, pady=8)
        ctk.CTkLabel(row1, text="Partición:", font=(FONT_MAIN, 11), width=100, anchor="w").pack(side="left")
        
        part_options = []
        for p in parts:
            letter = p.get('letter') or '?'
            size_gb = p.get('size', 0) / (1024**3)
            part_options.append(f"{letter}: ({size_gb:.1f} GB) - Partición {p.get('number')}")
        
        part_combo = ctk.CTkComboBox(row1, values=part_options, width=300)
        part_combo.pack(side="left")
        if part_options:
            part_combo.set(part_options[0])
        
        # New size
        row2 = ctk.CTkFrame(form, fg_color="transparent")
        row2.pack(fill="x", padx=10, pady=8)
        ctk.CTkLabel(row2, text="Nuevo tamaño (GB):", font=(FONT_MAIN, 11), width=150, anchor="w").pack(side="left")
        
        size_var = ctk.StringVar(value="50")
        size_entry = ctk.CTkEntry(row2, textvariable=size_var, width=100)
        size_entry.pack(side="left")
        
        # Info
        info_lbl = ctk.CTkLabel(form, text="⚠️ Solo se puede reducir el tamaño si hay espacio libre al final.\nExpander requiere espacio no asignado contiguo.",
                                font=(FONT_MAIN, 9), text_color="#888", wraplength=400)
        info_lbl.pack(pady=10)
        
        status_lbl = ctk.CTkLabel(win, text="", font=(FONT_MAIN, 10), text_color="#888")
        status_lbl.pack(pady=5)
        
        btn = ctk.CTkButton(win, text="Redimensionar", height=32, fg_color="#00897b")
        btn.pack(pady=10)
        
        def _resize():
            selected = part_combo.get()
            if not selected:
                return
            
            try:
                new_size_gb = float(size_var.get())
                new_size_bytes = int(new_size_gb * 1024 * 1024 * 1024)
            except:
                messagebox.showerror("Error", "Ingresa un tamaño válido en GB")
                return
            
            # Get partition letter/number
            letter = selected.split(":")[0].strip()
            
            if not messagebox.askyesno("Confirmar Redimensionar",
                f"¿Redimensionar la partición {letter}: a {new_size_gb:.1f} GB?\n\n"
                "⚠️ Asegúrate de tener respaldo de tus datos."):
                return
            
            btn.configure(state="disabled", text="Procesando...")
            status_lbl.configure(text="Redimensionando...", text_color="yellow")
            
            def _worker():
                import subprocess
                try:
                    # Use PowerShell Resize-Partition
                    cmd = f"Resize-Partition -DriveLetter {letter} -Size {new_size_bytes}"
                    result = subprocess.run(["powershell", "-Command", cmd], capture_output=True, text=True, timeout=120)
                    
                    if result.returncode == 0 or "exitosa" in result.stdout.lower():
                        self.after(0, lambda: [
                            status_lbl.configure(text="✓ Partición redimensionada exitosamente", text_color="#4caf50"),
                            btn.configure(state="normal", text="Redimensionar"),
                            messagebox.showinfo("Completado", f"Partición {letter}: redimensionada a {new_size_gb:.1f} GB")
                        ])
                    else:
                        err = result.stderr or result.stdout
                        self.after(0, lambda: [
                            status_lbl.configure(text=f"Error: {err[:50]}", text_color="red"),
                            btn.configure(state="normal", text="Redimensionar")
                        ])
                    
                    self._refresh_data()
                except Exception as e:
                    self.after(0, lambda: [
                        status_lbl.configure(text=f"Error: {str(e)[:40]}", text_color="red"),
                        btn.configure(state="normal", text="Redimensionar")
                    ])
            
            threading.Thread(target=_worker, daemon=True).start()
        
        btn.configure(command=_resize)

    # ========================================================
    # MIGRATE OS TO SSD (Clone system disk to new drive)
    # ========================================================
    def _migrate_os_ui(self, d):
        win = ctk.CTkToplevel(self)
        win.title("Migrar SO a SSD")
        win.geometry("550x500")
        win.configure(fg_color=THEME["bg"])
        win.resizable(False, False)
        win.transient(self)
        win.grab_set()
        
        ctk.CTkLabel(win, text="🚀 Migrar Sistema Operativo a SSD", font=(FONT_MAIN, 16, "bold")).pack(pady=15)
        
        # Warning
        warn_frame = ctk.CTkFrame(win, fg_color="#332200", corner_radius=6)
        warn_frame.pack(fill="x", padx=15, pady=10)
        ctk.CTkLabel(warn_frame, text="⚠️ IMPORTANTE", font=(FONT_MAIN, 12, "bold"), text_color="#ff9800").pack(pady=5)
        ctk.CTkLabel(warn_frame, text="Esta operación clonará TODO el disco del sistema al disco destino.\nEl disco destino será BORRADO completamente.\nAsegúrate de que el SSD sea del mismo tamaño o mayor que el disco origen.",
                     font=(FONT_MAIN, 10), text_color="#ccc", wraplength=500).pack(pady=5, padx=10)
        
        form = ctk.CTkFrame(win, fg_color=THEME["card"])
        form.pack(fill="x", padx=15, pady=10)
        
        # Source disk (system disk, usually 0)
        row1 = ctk.CTkFrame(form, fg_color="transparent")
        row1.pack(fill="x", padx=10, pady=8)
        ctk.CTkLabel(row1, text="Disco Origen (Sistema):", font=(FONT_MAIN, 11), width=180, anchor="w").pack(side="left")
        
        # Find system disk (where C: is)
        system_disk = 0
        for disk in self.disks_cache:
            parts = self.sys_tool.get_partitions(disk['index'])
            for p in parts:
                if p.get('letter') and p.get('letter').upper() == 'C':
                    system_disk = disk['index']
                    break
        
        source_disks = [f"Disco {disk['index']}: {disk['model'][:30]} ({self.sys_tool.format_size(disk['size'])})" 
                        for disk in self.disks_cache]
        source_combo = ctk.CTkComboBox(row1, values=source_disks, width=300)
        source_combo.pack(side="left")
        # Default to system disk
        for opt in source_disks:
            if f"Disco {system_disk}:" in opt:
                source_combo.set(opt)
                break
        
        # Destination disk
        row2 = ctk.CTkFrame(form, fg_color="transparent")
        row2.pack(fill="x", padx=10, pady=8)
        ctk.CTkLabel(row2, text="Disco Destino (SSD):", font=(FONT_MAIN, 11), width=180, anchor="w").pack(side="left")
        
        dest_combo = ctk.CTkComboBox(row2, values=source_disks, width=300)
        dest_combo.pack(side="left")
        # Default to selected disk (if not system)
        if d['index'] != system_disk:
            for opt in source_disks:
                if f"Disco {d['index']}:" in opt:
                    dest_combo.set(opt)
                    break
        
        # Progress
        prog_frame = ctk.CTkFrame(win, fg_color=THEME["card"])
        prog_frame.pack(fill="x", padx=15, pady=10)
        
        status_lbl = ctk.CTkLabel(prog_frame, text="Listo para migrar", font=(FONT_MAIN, 11), text_color="#888")
        status_lbl.pack(pady=8)
        
        progress = ctk.CTkProgressBar(prog_frame, width=450)
        progress.pack(pady=5)
        progress.set(0)
        
        speed_lbl = ctk.CTkLabel(prog_frame, text="", font=(FONT_MAIN, 9), text_color="#666")
        speed_lbl.pack(pady=5)
        
        btn = ctk.CTkButton(win, text="🚀 INICIAR MIGRACIÓN", height=40, font=(FONT_MAIN, 14, "bold"), fg_color="#ff5722")
        btn.pack(pady=15)
        
        def _migrate():
            source_sel = source_combo.get()
            dest_sel = dest_combo.get()
            
            try:
                source_idx = int(source_sel.split(":")[0].replace("Disco ", ""))
                dest_idx = int(dest_sel.split(":")[0].replace("Disco ", ""))
            except:
                messagebox.showerror("Error", "Selecciona discos válidos")
                return
            
            if source_idx == dest_idx:
                messagebox.showerror("Error", "El disco origen y destino deben ser diferentes")
                return
            
            # Triple confirmation for destructive operation
            if not messagebox.askyesno("⚠️ CONFIRMAR MIGRACIÓN",
                f"Vas a clonar:\n\nDisco {source_idx} → Disco {dest_idx}\n\n"
                "⚠️ TODOS LOS DATOS EN EL DISCO DESTINO SERÁN BORRADOS.\n\n"
                "¿Continuar?"):
                return
            
            if not messagebox.askyesno("ÚLTIMA CONFIRMACIÓN",
                f"Esta es tu ÚLTIMA oportunidad.\n\n"
                f"El Disco {dest_idx} será BORRADO y reemplazado con el contenido del Disco {source_idx}.\n\n"
                "¿Estás ABSOLUTAMENTE seguro?"):
                return
            
            btn.configure(state="disabled", text="Migrando...")
            
            def _clone_worker():
                import time
                try:
                    source_size = next((disk['size'] for disk in self.disks_cache if disk['index'] == source_idx), 0)
                    
                    chunk_size = 1024 * 1024 * 16  # 16MB chunks
                    total_cloned = 0
                    start_time = time.time()
                    
                    self.after(0, lambda: status_lbl.configure(text="Abriendo discos...", text_color="yellow"))
                    
                    with open(f"\\\\.\\PhysicalDrive{source_idx}", "rb") as src:
                        with open(f"\\\\.\\PhysicalDrive{dest_idx}", "r+b") as dst:
                            while total_cloned < source_size:
                                data = src.read(chunk_size)
                                if not data:
                                    break
                                dst.write(data)
                                total_cloned += len(data)
                                
                                pct = total_cloned / source_size
                                elapsed = time.time() - start_time
                                speed = total_cloned / (1024*1024) / elapsed if elapsed > 0 else 0
                                remaining = (source_size - total_cloned) / (1024*1024) / speed / 60 if speed > 0 else 0
                                
                                if total_cloned % (chunk_size * 5) == 0:
                                    self.after(0, lambda p=pct, s=speed, r=remaining, c=total_cloned: [
                                        progress.set(p),
                                        status_lbl.configure(text=f"Clonando... {c/(1024**3):.1f} GB / {source_size/(1024**3):.1f} GB"),
                                        speed_lbl.configure(text=f"Velocidad: {s:.0f} MB/s | Restante: ~{r:.0f} min")
                                    ])
                    
                    self.after(0, lambda: [
                        progress.set(1),
                        status_lbl.configure(text="✅ MIGRACIÓN COMPLETADA", text_color="#4caf50"),
                        speed_lbl.configure(text="Clonación de disco completada exitosamente"),
                        btn.configure(state="normal", text="🚀 INICIAR MIGRACIÓN"),
                        messagebox.showinfo("Migración Completada", 
                            f"¡El sistema ha sido clonado al Disco {dest_idx}!\n\n"
                            "Para arrancar desde el nuevo disco:\n"
                            "1. Apaga la computadora\n"
                            "2. Desconecta el disco viejo (opcional)\n"
                            "3. Configura el BIOS para arrancar desde el nuevo disco\n"
                            "4. Arranca normalmente")
                    ])
                    
                except PermissionError:
                    self.after(0, lambda: [
                        status_lbl.configure(text="Error: Disco en uso o sin permisos", text_color="red"),
                        btn.configure(state="normal", text="🚀 INICIAR MIGRACIÓN")
                    ])
                except Exception as e:
                    self.after(0, lambda: [
                        status_lbl.configure(text=f"Error: {str(e)[:40]}", text_color="red"),
                        btn.configure(state="normal", text="🚀 INICIAR MIGRACIÓN")
                    ])
                
                self._refresh_data()
            
            threading.Thread(target=_clone_worker, daemon=True).start()
        
        btn.configure(command=_migrate)

    # ========================================================
    # SECURE WIPE (Overwrite with zeros - Forensic grade)
    # ========================================================
    def _secure_wipe(self, d):

        # Safety: Block disk 0
        if d['index'] == 0:
            messagebox.showerror("Bloqueado", "No se permite borrado seguro del Disco 0 (sistema)")
            return
        
        disk_size = d.get('size', 0)
        disk_gb = disk_size / (1024**3)
        est_time = disk_gb / 100 * 15  # ~15 min per 100GB
        
        if not messagebox.askyesno("⚠️ BORRADO SEGURO ⚠️", 
            f"Vas a sobrescribir COMPLETAMENTE:\n\n"
            f"Disco {d['index']}: {d['model']}\n"
            f"Tamaño: {disk_gb:.1f} GB\n"
            f"Tiempo estimado: ~{est_time:.0f} minutos\n\n"
            "Esto escribirá CEROS en cada byte del disco.\n"
            "Los datos serán IRRECUPERABLES.\n\n"
            "¿Estás SEGURO?"):
            return
        
        if not messagebox.askyesno("ÚLTIMA ADVERTENCIA", 
            "Esta es tu ÚLTIMA oportunidad.\n\n"
            f"Disco {d['index']} será BORRADO PERMANENTEMENTE.\n\n"
            "¿Continuar?"):
            return
        
        # Progress Window
        win = ctk.CTkToplevel(self)
        win.title("Borrado Seguro")
        win.geometry("500x200")
        win.configure(fg_color="#1a1a1a")
        win.resizable(False, False)
        win.transient(self)
        win.grab_set()
        
        ctk.CTkLabel(win, text=f"Borrado Seguro - Disco {d['index']}", font=(FONT_MAIN, 14, "bold")).pack(pady=15)
        
        progress = ctk.CTkProgressBar(win, width=420)
        progress.pack(pady=10)
        progress.set(0)
        
        status = ctk.CTkLabel(win, text="Iniciando...", font=(FONT_MONO, 10), text_color="#888")
        status.pack(pady=5)
        
        speed_lbl = ctk.CTkLabel(win, text="", font=(FONT_MAIN, 9), text_color="#666")
        speed_lbl.pack()
        
        def _wipe_worker():
            import time
            try:
                chunk_size = 1024 * 1024 * 4  # 4MB of zeros
                zeros = b'\x00' * chunk_size
                total_written = 0
                start_time = time.time()
                
                with open(f"\\\\.\\PhysicalDrive{d['index']}", "r+b") as disk:
                    while total_written < disk_size:
                        # Write zeros
                        to_write = min(chunk_size, disk_size - total_written)
                        disk.write(zeros[:to_write])
                        total_written += to_write
                        
                        # Update progress
                        pct = total_written / disk_size
                        elapsed = time.time() - start_time
                        speed = total_written / (1024*1024) / elapsed if elapsed > 0 else 0
                        remaining = (disk_size - total_written) / (1024*1024) / speed / 60 if speed > 0 else 0
                        
                        if total_written % (chunk_size * 10) == 0:
                            self.after(0, lambda p=pct, s=speed, r=remaining, w=total_written: [
                                progress.set(p),
                                status.configure(text=f"{w/(1024**3):.1f} GB / {disk_gb:.1f} GB ({p*100:.1f}%)"),
                                speed_lbl.configure(text=f"Velocidad: {s:.0f} MB/s | Restante: ~{r:.0f} min")
                            ])
                
                self.after(0, lambda: [
                    progress.set(1),
                    status.configure(text="✓ BORRADO SEGURO COMPLETADO", text_color="#4caf50"),
                    speed_lbl.configure(text="Disco sobrescrito con ceros"),
                    messagebox.showinfo("Completado", f"Disco {d['index']} borrado de forma segura.\n\nTodos los datos han sido destruidos.")
                ])
                
            except PermissionError:
                self.after(0, lambda: status.configure(text="Error: Disco en uso", text_color="red"))
            except Exception as e:
                self.after(0, lambda: status.configure(text=f"Error: {str(e)[:40]}", text_color="red"))
            
            self._refresh_data()
        
        threading.Thread(target=_wipe_worker, daemon=True).start()

    # ========================================================
    # DISK IMAGER (Forensic Clone - Pareto High Value)
    # ========================================================
    def _start_imaging(self, d):
        from tkinter import filedialog
        path = filedialog.asksaveasfilename(defaultextension=".img", filetypes=[("Disk Image", "*.img"), ("Raw", "*.dd")])
        if not path: return
        
        # Modal Progress Window
        prog_win = ctk.CTkToplevel(self)
        prog_win.title("Disk Imager")
        prog_win.geometry("450x150")
        prog_win.configure(fg_color="#1a1a1a")
        prog_win.resizable(False, False)
        prog_win.transient(self)
        prog_win.grab_set()
        
        lbl = ctk.CTkLabel(prog_win, text="Creando imagen bit-a-bit...", font=(FONT_MAIN, 12))
        lbl.pack(pady=15)
        bar = ctk.CTkProgressBar(prog_win, width=380)
        bar.pack(pady=8)
        bar.set(0)
        lbl_stat = ctk.CTkLabel(prog_win, text="0 MB", font=(FONT_MONO, 10), text_color="#666")
        lbl_stat.pack()

        def _imaging_worker():
            try:
                disk_size = int(d['size'])
                chunk_size = 1024 * 1024 * 4  # 4MB chunks
                total_chunks = disk_size // chunk_size
                
                with open(f"\\\\.\\PhysicalDrive{d['index']}", "rb") as src, open(path, "wb") as dst:
                    copied = 0
                    for i in range(total_chunks + 1):
                        data = src.read(chunk_size)
                        if not data: break
                        dst.write(data)
                        copied += len(data)
                        
                        # Update UI
                        pct = copied / disk_size
                        mb = copied / (1024**2)
                        self.after(0, lambda p=pct, m=mb: [bar.set(p), lbl_stat.configure(text=f"{m:.1f} MB copiados ({p*100:.1f}%)")])
                
                self.after(0, lambda: [lbl.configure(text="✅ IMAGEN CREADA EXITOSAMENTE"), bar.set(1)])
            except Exception as e:
                self.after(0, lambda: lbl.configure(text=f"❌ Error: {e}"))

        threading.Thread(target=_imaging_worker, daemon=True).start()

    # ========================================================
    # RESTORE IMAGE (Write .img back to disk)
    # ========================================================
    def _restore_image(self, d):
        from tkinter import filedialog
        
        # Safety check: Don't allow restoring to disk 0
        if d['index'] == 0:
            messagebox.showerror("Bloqueado", 
                "No se permite restaurar al Disco 0 (disco del sistema).\n\n"
                "Para restaurar al disco del sistema, debes:\n"
                "1. Arrancar desde USB/DVD\n"
                "2. Ejecutar la restauración desde ahí")
            return
        
        # Select image file
        path = filedialog.askopenfilename(
            title="Seleccionar imagen a restaurar",
            filetypes=[("Disk Image", "*.img"), ("Raw Image", "*.dd"), ("Todos", "*.*")]
        )
        if not path: return
        
        # Get image size
        img_size = os.path.getsize(path)
        img_size_gb = img_size / (1024**3)
        disk_size = d.get('size', 0)
        disk_size_gb = disk_size / (1024**3)
        
        # Check size compatibility
        if img_size > disk_size:
            messagebox.showerror("Error de tamaño", 
                f"La imagen ({img_size_gb:.1f} GB) es más grande que el disco destino ({disk_size_gb:.1f} GB).\n\n"
                "No se puede restaurar a un disco más pequeño.")
            return
        
        # EXTREME WARNING
        confirm = messagebox.askyesno("⚠️ ADVERTENCIA EXTREMA ⚠️",
            f"Estás a punto de SOBRESCRIBIR COMPLETAMENTE:\n\n"
            f"   Disco {d['index']}: {d['model']}\n"
            f"   Tamaño: {disk_size_gb:.1f} GB\n\n"
            f"Con la imagen:\n"
            f"   {os.path.basename(path)}\n"
            f"   Tamaño: {img_size_gb:.1f} GB\n\n"
            "⚠️ TODOS LOS DATOS DEL DISCO SERÁN DESTRUIDOS ⚠️\n\n"
            "¿Estás ABSOLUTAMENTE seguro?")
        
        if not confirm: return
        
        # Second confirmation
        final = messagebox.askyesno("ÚLTIMA CONFIRMACIÓN",
            "Esta es tu ÚLTIMA oportunidad de cancelar.\n\n"
            f"Disco {d['index']} será BORRADO PERMANENTEMENTE.\n\n"
            "¿Continuar con la restauración?")
        
        if not final: return
        
        # Modal Progress Window
        prog_win = ctk.CTkToplevel(self)
        prog_win.title("Restaurar Imagen")
        prog_win.geometry("450x150")
        prog_win.configure(fg_color="#1a1a1a")
        prog_win.resizable(False, False)
        prog_win.transient(self)
        prog_win.grab_set()
        
        lbl = ctk.CTkLabel(prog_win, text="Escribiendo imagen al disco...", font=(FONT_MAIN, 12))
        lbl.pack(pady=15)
        bar = ctk.CTkProgressBar(prog_win, width=400)
        bar.pack(pady=10)
        bar.set(0)
        lbl_stat = ctk.CTkLabel(prog_win, text="0 MB escritos", text_color="gray")
        lbl_stat.pack()
        
        def _restore_worker():
            try:
                chunk_size = 1024 * 1024 * 4  # 4MB chunks
                
                with open(path, "rb") as src, open(f"\\\\.\\PhysicalDrive{d['index']}", "r+b") as dst:
                    written = 0
                    while True:
                        data = src.read(chunk_size)
                        if not data: break
                        dst.write(data)
                        written += len(data)
                        
                        # Update UI
                        pct = written / img_size
                        mb = written / (1024**2)
                        self.after(0, lambda p=pct, m=mb: [
                            bar.set(p), 
                            lbl_stat.configure(text=f"{m:.1f} MB escritos ({p*100:.1f}%)")
                        ])
                
                self.after(0, lambda: [
                    lbl.configure(text="✅ IMAGEN RESTAURADA EXITOSAMENTE"),
                    bar.set(1),
                    messagebox.showinfo("Completado", 
                        f"Imagen restaurada al Disco {d['index']}.\n\n"
                        "Si restauraste un sistema operativo,\n"
                        "reinicia el PC para arrancar desde él.")
                ])
                
            except PermissionError:
                self.after(0, lambda: lbl.configure(text="❌ Error: Disco en uso o protegido"))
            except Exception as e:
                self.after(0, lambda: lbl.configure(text=f"❌ Error: {str(e)[:50]}"))
            
            self._refresh_data()
        
        threading.Thread(target=_restore_worker, daemon=True).start()

    # ========================================================
    # PROFESSIONAL FILE RECOVERY (Forensic-Grade)
    # ========================================================
    
    # Extensive file signature database with headers, footers, category and (for audio) container hints.
    # Audio support is intentionally broad; size/validation is refined at carve time by the
    # _identify_special / _smart_audio_size / _validate_audio helpers below.
    FILE_SIGNATURES = {
        # Images
        b'\xFF\xD8\xFF\xE0': {'type': 'JPEG', 'ext': '.jpg', 'footer': b'\xFF\xD9', 'max_size': 20*1024*1024, 'category': 'image'},
        b'\xFF\xD8\xFF\xE1': {'type': 'JPEG/EXIF', 'ext': '.jpg', 'footer': b'\xFF\xD9', 'max_size': 20*1024*1024, 'category': 'image'},
        b'\xFF\xD8\xFF\xDB': {'type': 'JPEG', 'ext': '.jpg', 'footer': b'\xFF\xD9', 'max_size': 20*1024*1024, 'category': 'image'},
        b'\x89PNG\r\n\x1A\n': {'type': 'PNG', 'ext': '.png', 'footer': b'IEND\xAE\x42\x60\x82', 'max_size': 10*1024*1024, 'category': 'image'},
        b'GIF87a': {'type': 'GIF', 'ext': '.gif', 'footer': b'\x00\x3B', 'max_size': 5*1024*1024, 'category': 'image'},
        b'GIF89a': {'type': 'GIF', 'ext': '.gif', 'footer': b'\x00\x3B', 'max_size': 5*1024*1024, 'category': 'image'},
        b'BM': {'type': 'BMP', 'ext': '.bmp', 'footer': None, 'max_size': 50*1024*1024, 'category': 'image', 'requires_validation': True, 'validator': 'bmp'},
        b'\x00\x00\x01\x00': {'type': 'ICO', 'ext': '.ico', 'footer': None, 'max_size': 1*1024*1024, 'category': 'image', 'requires_validation': True, 'validator': 'ico'},
        # NOTE: RIFF and ftyp are handled via _identify_special() before generic matching,
        # so the entries below are only fallbacks if the dispatcher returns nothing useful.

        # Documents
        b'%PDF': {'type': 'PDF', 'ext': '.pdf', 'footer': b'%%EOF', 'max_size': 100*1024*1024, 'category': 'doc'},
        b'PK\x03\x04': {'type': 'ZIP/DOCX/XLSX', 'ext': '.zip', 'footer': b'PK\x05\x06', 'max_size': 500*1024*1024, 'category': 'doc'},
        b'\xD0\xCF\x11\xE0': {'type': 'DOC/XLS/PPT', 'ext': '.doc', 'footer': None, 'max_size': 50*1024*1024, 'category': 'doc'},
        b'{\\rtf': {'type': 'RTF', 'ext': '.rtf', 'footer': b'}', 'max_size': 10*1024*1024, 'category': 'doc'},

        # Audio - MPEG family (sync-word based; require validation pass to reduce false positives)
        b'ID3': {'type': 'MP3', 'ext': '.mp3', 'footer': None, 'max_size': 200*1024*1024, 'category': 'audio', 'container': 'mp3-id3'},
        b'\xFF\xFB': {'type': 'MP3', 'ext': '.mp3', 'footer': None, 'max_size': 200*1024*1024, 'category': 'audio', 'container': 'mpeg', 'requires_validation': True},
        b'\xFF\xFA': {'type': 'MP3', 'ext': '.mp3', 'footer': None, 'max_size': 200*1024*1024, 'category': 'audio', 'container': 'mpeg', 'requires_validation': True},
        b'\xFF\xF3': {'type': 'MP3', 'ext': '.mp3', 'footer': None, 'max_size': 200*1024*1024, 'category': 'audio', 'container': 'mpeg', 'requires_validation': True},
        b'\xFF\xF2': {'type': 'MP3', 'ext': '.mp3', 'footer': None, 'max_size': 200*1024*1024, 'category': 'audio', 'container': 'mpeg', 'requires_validation': True},
        b'\xFF\xF1': {'type': 'AAC', 'ext': '.aac', 'footer': None, 'max_size': 200*1024*1024, 'category': 'audio', 'container': 'adts', 'requires_validation': True},
        b'\xFF\xF9': {'type': 'AAC', 'ext': '.aac', 'footer': None, 'max_size': 200*1024*1024, 'category': 'audio', 'container': 'adts', 'requires_validation': True},

        # Audio - lossless / specialty
        b'fLaC': {'type': 'FLAC', 'ext': '.flac', 'footer': None, 'max_size': 500*1024*1024, 'category': 'audio', 'container': 'flac'},
        b'OggS': {'type': 'OGG', 'ext': '.ogg', 'footer': None, 'max_size': 500*1024*1024, 'category': 'audio', 'container': 'ogg'},
        b'FORM': {'type': 'AIFF', 'ext': '.aiff', 'footer': None, 'max_size': 500*1024*1024, 'category': 'audio', 'container': 'aiff'},
        b'\x30\x26\xB2\x75\x8E\x66\xCF\x11\xA6\xD9\x00\xAA\x00\x62\xCE\x6C': {'type': 'WMA/ASF', 'ext': '.wma', 'footer': None, 'max_size': 500*1024*1024, 'category': 'audio', 'container': 'asf'},
        b'#!AMR\n': {'type': 'AMR', 'ext': '.amr', 'footer': None, 'max_size': 50*1024*1024, 'category': 'audio'},
        b'#!AMR-WB\n': {'type': 'AMR-WB', 'ext': '.awb', 'footer': None, 'max_size': 50*1024*1024, 'category': 'audio'},
        b'MThd': {'type': 'MIDI', 'ext': '.mid', 'footer': None, 'max_size': 5*1024*1024, 'category': 'audio', 'requires_validation': True, 'validator': 'midi'},
        b'.snd': {'type': 'AU', 'ext': '.au', 'footer': None, 'max_size': 200*1024*1024, 'category': 'audio'},
        b'DSD ': {'type': 'DSF', 'ext': '.dsf', 'footer': None, 'max_size': 2*1024*1024*1024, 'category': 'audio', 'container': 'dsf'},
        b'FRM8': {'type': 'DFF', 'ext': '.dff', 'footer': None, 'max_size': 2*1024*1024*1024, 'category': 'audio'},
        b'MAC ': {'type': 'APE', 'ext': '.ape', 'footer': None, 'max_size': 500*1024*1024, 'category': 'audio', 'requires_validation': True, 'validator': 'ape'},
        b'wvpk': {'type': 'WavPack', 'ext': '.wv', 'footer': None, 'max_size': 500*1024*1024, 'category': 'audio'},
        b'TTA1': {'type': 'TTA', 'ext': '.tta', 'footer': None, 'max_size': 500*1024*1024, 'category': 'audio'},
        b'caff': {'type': 'CAF', 'ext': '.caf', 'footer': None, 'max_size': 500*1024*1024, 'category': 'audio'},
        b'MPCK': {'type': 'Musepack', 'ext': '.mpc', 'footer': None, 'max_size': 500*1024*1024, 'category': 'audio'},

        # Video
        b'\x1A\x45\xDF\xA3': {'type': 'MKV/WEBM', 'ext': '.mkv', 'footer': None, 'max_size': 4*1024*1024*1024, 'category': 'video'},

        # Executables
        b'MZ': {'type': 'EXE/DLL', 'ext': '.exe', 'footer': None, 'max_size': 100*1024*1024, 'category': 'other', 'requires_validation': True, 'validator': 'pe'},

        # Archives
        b'Rar!\x1A\x07': {'type': 'RAR', 'ext': '.rar', 'footer': None, 'max_size': 500*1024*1024, 'category': 'other'},
        b'7z\xBC\xAF\x27\x1C': {'type': '7Z', 'ext': '.7z', 'footer': None, 'max_size': 500*1024*1024, 'category': 'other'},
        b'\x1F\x8B\x08': {'type': 'GZIP', 'ext': '.gz', 'footer': None, 'max_size': 500*1024*1024, 'category': 'other', 'requires_validation': True, 'validator': 'gzip'},

        # Database
        b'SQLite format 3': {'type': 'SQLite', 'ext': '.db', 'footer': None, 'max_size': 100*1024*1024, 'category': 'doc'},
    }

    # ----- Container disambiguation & precise audio sizing -----------------------------------

    @staticmethod
    def _identify_special(header_data):
        """Disambiguate RIFF (WAV/AVI/WEBP/RMID) and MP4-family ftyp boxes.
        Returns a signature-info dict (same shape as FILE_SIGNATURES values) or None.
        Runs BEFORE generic signature matching so brand-specific dispatch wins.
        """
        if len(header_data) < 12:
            return None
        # MP4 family: any size + 'ftyp' at offset 4 + 4-byte brand at offset 8
        if header_data[4:8] == b'ftyp':
            brand = header_data[8:12]
            if brand in (b'M4A ', b'M4B ', b'M4P ', b'mp42', b'mp41'):
                if brand == b'M4A ':
                    return {'type': 'M4A', 'ext': '.m4a', 'footer': None, 'max_size': 500*1024*1024, 'category': 'audio', 'container': 'mp4'}
                if brand == b'M4B ':
                    return {'type': 'M4B', 'ext': '.m4b', 'footer': None, 'max_size': 2*1024*1024*1024, 'category': 'audio', 'container': 'mp4'}
                if brand == b'M4P ':
                    return {'type': 'M4P', 'ext': '.m4p', 'footer': None, 'max_size': 500*1024*1024, 'category': 'audio', 'container': 'mp4'}
                # mp42/mp41 may carry audio-only or video; treat as MP4 video by default
                return {'type': 'MP4', 'ext': '.mp4', 'footer': None, 'max_size': 2*1024*1024*1024, 'category': 'video', 'container': 'mp4'}
            if brand == b'qt  ':
                return {'type': 'MOV', 'ext': '.mov', 'footer': None, 'max_size': 2*1024*1024*1024, 'category': 'video', 'container': 'mp4'}
            if brand in (b'3gp4', b'3gp5', b'3gp6'):
                return {'type': '3GP', 'ext': '.3gp', 'footer': None, 'max_size': 500*1024*1024, 'category': 'video', 'container': 'mp4'}
            if brand in (b'isom', b'iso2', b'avc1', b'mp71', b'dash'):
                return {'type': 'MP4', 'ext': '.mp4', 'footer': None, 'max_size': 2*1024*1024*1024, 'category': 'video', 'container': 'mp4'}
            # Unknown brand but valid ftyp: still recover as MP4 generic
            return {'type': 'MP4', 'ext': '.mp4', 'footer': None, 'max_size': 2*1024*1024*1024, 'category': 'video', 'container': 'mp4'}
        # RIFF disambiguation
        if header_data[:4] == b'RIFF':
            sub = header_data[8:12]
            if sub == b'WAVE':
                return {'type': 'WAV', 'ext': '.wav', 'footer': None, 'max_size': 2*1024*1024*1024, 'category': 'audio', 'container': 'riff'}
            if sub == b'AVI ':
                return {'type': 'AVI', 'ext': '.avi', 'footer': None, 'max_size': 4*1024*1024*1024, 'category': 'video', 'container': 'riff'}
            if sub == b'WEBP':
                return {'type': 'WEBP', 'ext': '.webp', 'footer': None, 'max_size': 100*1024*1024, 'category': 'image', 'container': 'riff'}
            if sub == b'RMID':
                return {'type': 'RMID', 'ext': '.rmi', 'footer': None, 'max_size': 10*1024*1024, 'category': 'audio', 'container': 'riff'}
            return None
        return None

    @staticmethod
    def _smart_audio_size(data, info):
        """Compute precise file size from container metadata when possible.
        Returns 0 when we cannot determine and the caller should fall back to footer/heuristic.
        """
        import struct
        container = info.get('container')
        if not container:
            return 0
        n = len(data)
        try:
            # RIFF / WAVE / AVI / WEBP: bytes 4..8 little-endian = chunk size, total = +8
            if container == 'riff' and n >= 8:
                size = struct.unpack('<I', data[4:8])[0] + 8
                return size if 12 <= size <= n else 0
            # AIFF / AIFC: 'FORM' + BE size + 'AIFF'/'AIFC'
            if container == 'aiff' and n >= 12:
                if data[8:12] not in (b'AIFF', b'AIFC'):
                    return 0
                size = struct.unpack('>I', data[4:8])[0] + 8
                return size if 12 <= size <= n else 0
            # ID3v2 + MP3: synchsafe tag size at bytes 6..10, then audio frames
            if container == 'mp3-id3' and n >= 10 and data[:3] == b'ID3':
                s = data[6:10]
                if any(b & 0x80 for b in s):
                    return 0
                tag_size = (s[0] << 21) | (s[1] << 14) | (s[2] << 7) | s[3]
                tag_total = tag_size + 10
                if data[5] & 0x10:  # ID3v2.4 footer present
                    tag_total += 10
                if tag_total > n:
                    return 0
                # Walk MP3 frames after the tag; cap at max_size
                end = DiskManagerApp._mp3_frame_walk(data, tag_total, info.get('max_size', 200*1024*1024))
                # Detect ID3v1 trailer (TAG + 125 bytes)
                if end + 128 <= n and data[end:end+3] == b'TAG':
                    end += 128
                return end if end > tag_total else 0
            # Raw MP3 frames
            if container == 'mpeg':
                end = DiskManagerApp._mp3_frame_walk(data, 0, info.get('max_size', 200*1024*1024))
                if end + 128 <= n and data[end:end+3] == b'TAG':
                    end += 128
                return end if end >= 1024 else 0
            # ADTS AAC: walk ADTS frames
            if container == 'adts':
                end = DiskManagerApp._adts_walk(data, info.get('max_size', 200*1024*1024))
                return end if end >= 1024 else 0
            # FLAC: walk metadata blocks then estimate audio frames
            if container == 'flac' and n >= 8 and data[:4] == b'fLaC':
                end = DiskManagerApp._flac_walk(data, info.get('max_size', 500*1024*1024))
                return end if end > 8 else 0
            # OGG: walk pages until last-page flag
            if container == 'ogg':
                end = DiskManagerApp._ogg_walk(data, info.get('max_size', 500*1024*1024))
                return end if end >= 28 else 0
            # MP4 family: walk top-level atoms, sum their sizes
            if container == 'mp4':
                end = DiskManagerApp._mp4_walk(data)
                return end if end >= 16 else 0
            # DSF: total file size at bytes 12..20 (LE uint64) of DSD chunk
            if container == 'dsf' and n >= 28 and data[:4] == b'DSD ':
                size = struct.unpack('<Q', data[12:20])[0]
                return size if 28 <= size <= n else 0
            # ASF/WMA: total size in Header Object at bytes 16..24 (LE uint64)
            if container == 'asf' and n >= 30:
                hdr_size = struct.unpack('<Q', data[16:24])[0]
                # hdr_size is size of header object only; need File Properties Object for full size.
                # As a usable lower bound, treat header as a partial-recovery floor.
                return 0  # let footer/heuristic continue scanning
        except (struct.error, IndexError):
            return 0
        return 0

    # ---- container walkers (kept tight; see _smart_audio_size for entry points) -------------

    # MPEG audio bitrate table: [version_idx][layer_idx][bitrate_idx]
    # version_idx: 0=MPEG2.5, 2=MPEG2, 3=MPEG1 ; layer_idx: 1=LayerIII, 2=LayerII, 3=LayerI
    _MPEG_BITRATES = {
        (3, 3): [0,32,64,96,128,160,192,224,256,288,320,352,384,416,448,0],   # V1 L1
        (3, 2): [0,32,48,56,64,80,96,112,128,160,192,224,256,320,384,0],      # V1 L2
        (3, 1): [0,32,40,48,56,64,80,96,112,128,160,192,224,256,320,0],       # V1 L3
        (2, 3): [0,32,48,56,64,80,96,112,128,144,160,176,192,224,256,0],      # V2 L1
        (2, 2): [0,8,16,24,32,40,48,56,64,80,96,112,128,144,160,0],           # V2 L2
        (2, 1): [0,8,16,24,32,40,48,56,64,80,96,112,128,144,160,0],           # V2 L3
        (0, 3): [0,32,48,56,64,80,96,112,128,144,160,176,192,224,256,0],      # V2.5 L1
        (0, 2): [0,8,16,24,32,40,48,56,64,80,96,112,128,144,160,0],           # V2.5 L2
        (0, 1): [0,8,16,24,32,40,48,56,64,80,96,112,128,144,160,0],           # V2.5 L3
    }
    _MPEG_SAMPLERATES = {3: [44100, 48000, 32000, 0], 2: [22050, 24000, 16000, 0], 0: [11025, 12000, 8000, 0]}

    # Minimum consecutive valid frames to accept a sync-word audio recovery.
    # 10 frames ≈ 0.26 s of MP3 audio @ 128 kbps. Real MP3 files are seconds long,
    # so this is a comfortable floor; in random data the false-positive probability
    # of 10 consistent frames is vanishingly small.
    _MPEG_MIN_FRAMES = 10
    _ADTS_MIN_FRAMES = 10
    _MPEG_GAP_TOLERANCE = 16

    @staticmethod
    def _mp3_frame_walk(data, start, cap):
        """Strictly walk contiguous MP3 frames starting AT `start`. The first frame
        header must validate immediately; any subsequent frame must follow with no
        gap. This is what real MP3 files look like and rejects random sync-word
        clusters that produce huge phantom recoveries."""
        n = min(len(data), cap)
        pos = start
        last_good = start
        accepted = False
        consec = 0
        ref_key = None
        bitrates = DiskManagerApp._MPEG_BITRATES
        samplerates = DiskManagerApp._MPEG_SAMPLERATES
        min_frames = DiskManagerApp._MPEG_MIN_FRAMES
        while pos + 4 <= n:
            b1, b2, b3 = data[pos], data[pos+1], data[pos+2]
            if b1 != 0xFF or (b2 & 0xE0) != 0xE0:
                return last_good if accepted else start
            ver = (b2 >> 3) & 0x03
            layer = (b2 >> 1) & 0x03
            bri = (b3 >> 4) & 0x0F
            sri = (b3 >> 2) & 0x03
            pad = (b3 >> 1) & 0x01
            key = (ver, layer)
            if ver == 1 or layer == 0 or bri in (0, 15) or sri == 3 or key not in bitrates:
                return last_good if accepted else start
            br = bitrates[key][bri] * 1000
            sr = samplerates[ver][sri]
            if br == 0 or sr == 0:
                return last_good if accepted else start
            if layer == 3:
                flen = (12 * br // sr + pad) * 4
            else:
                samples = 144 if ver == 3 else 72
                flen = samples * br // sr + pad
            if flen < 24:
                return last_good if accepted else start
            stream_key = (ver, layer, sri)
            if ref_key is None:
                ref_key = stream_key
                consec = 1
            elif ref_key == stream_key:
                consec += 1
            else:
                # Stream params changed mid-file: end here (handles inter-file gluing)
                return last_good if accepted else start
            pos += flen
            if consec >= min_frames:
                accepted = True
                last_good = pos
        return last_good if accepted else start

    @staticmethod
    def _adts_walk(data, cap):
        """Strict contiguous ADTS frame walk starting at offset 0."""
        n = min(len(data), cap)
        pos = 0
        last_good = 0
        accepted = False
        consec = 0
        ref_key = None
        min_frames = DiskManagerApp._ADTS_MIN_FRAMES
        while pos + 7 <= n:
            if data[pos] != 0xFF or (data[pos+1] & 0xF6) != 0xF0:
                return last_good if accepted else 0
            profile = (data[pos+2] >> 6) & 0x03
            sri = (data[pos+2] >> 2) & 0x0F
            if sri >= 13:
                return last_good if accepted else 0
            flen = ((data[pos+3] & 0x03) << 11) | (data[pos+4] << 3) | (data[pos+5] >> 5)
            if flen < 7:
                return last_good if accepted else 0
            stream_key = (profile, sri)
            if ref_key is None:
                ref_key = stream_key
                consec = 1
            elif ref_key == stream_key:
                consec += 1
            else:
                return last_good if accepted else 0
            pos += flen
            if consec >= min_frames:
                accepted = True
                last_good = pos
        return last_good

    @staticmethod
    def _validate_bmp(data):
        """Parse BMP file header. Returns (size, True) on valid BMP, else (0, False)."""
        import struct
        if len(data) < 30 or data[:2] != b'BM':
            return (0, False)
        try:
            file_size = struct.unpack('<I', data[2:6])[0]
            dib_size = struct.unpack('<I', data[14:18])[0]
            width = struct.unpack('<i', data[18:22])[0]
            height = struct.unpack('<i', data[22:26])[0]
            planes = struct.unpack('<H', data[26:28])[0]
            bpp = struct.unpack('<H', data[28:30])[0]
        except struct.error:
            return (0, False)
        if not (40 <= dib_size <= 124):  # known DIB header sizes
            return (0, False)
        if planes != 1 or bpp not in (1, 4, 8, 16, 24, 32):
            return (0, False)
        if not (1 <= abs(width) <= 65535) or not (1 <= abs(height) <= 65535):
            return (0, False)
        if file_size < 14 + dib_size or file_size > len(data):
            return (0, False)
        return (file_size, True)

    @staticmethod
    def _validate_gzip(data):
        """GZIP header sanity: \x1F\x8B\x08 + flag/XFL/OS sanity. Size unknown without
        decompression; report len(data) on validation success."""
        if len(data) < 10 or data[:3] != b'\x1F\x8B\x08':
            return (0, False)
        flags = data[3]
        xfl = data[8]
        os_id = data[9]
        if flags & 0xE0:
            return (0, False)
        if xfl not in (0, 2, 4):
            return (0, False)
        if not (os_id <= 13 or os_id == 255):
            return (0, False)
        return (len(data), True)

    @staticmethod
    def _validate_ico(data):
        """ICO header: \x00\x00\x01\x00 + image_count(LE u16) at bytes 4..6."""
        import struct
        if len(data) < 22 or data[:4] != b'\x00\x00\x01\x00':
            return (0, False)
        try:
            n_images = struct.unpack('<H', data[4:6])[0]
        except struct.error:
            return (0, False)
        if not (1 <= n_images <= 64):
            return (0, False)
        # Each ICONDIRENTRY is 16 bytes; first entry must point past the directory
        try:
            offset = struct.unpack('<I', data[18:22])[0]
        except struct.error:
            return (0, False)
        if offset < 6 + 16 * n_images:
            return (0, False)
        return (len(data), True)

    @staticmethod
    def _validate_ape(data):
        """APE (Monkey's Audio): 'MAC ' + version (LE u16) in 3800..3990 for APEv2."""
        import struct
        if len(data) < 6 or data[:4] != b'MAC ':
            return (0, False)
        try:
            ver = struct.unpack('<H', data[4:6])[0]
        except struct.error:
            return (0, False)
        if not (3800 <= ver <= 3990):
            return (0, False)
        return (len(data), True)

    @staticmethod
    def _validate_midi(data):
        """MIDI: MThd + length(BE u32, =6) + format(BE u16, ∈{0,1,2}) + ntrks + div."""
        import struct
        if len(data) < 14 or data[:4] != b'MThd':
            return (0, False)
        try:
            hlen = struct.unpack('>I', data[4:8])[0]
            fmt = struct.unpack('>H', data[8:10])[0]
            ntrks = struct.unpack('>H', data[10:12])[0]
            division = struct.unpack('>H', data[12:14])[0]
        except struct.error:
            return (0, False)
        if hlen != 6 or fmt not in (0, 1, 2) or ntrks == 0 or ntrks > 4096 or division == 0:
            return (0, False)
        # Walk MTrk chunks: 'MTrk' + length(BE u32) + data
        pos = 14
        for _ in range(ntrks):
            if pos + 8 > len(data) or data[pos:pos+4] != b'MTrk':
                return (pos, True) if pos > 14 else (0, False)
            try:
                tlen = struct.unpack('>I', data[pos+4:pos+8])[0]
            except struct.error:
                return (pos, True)
            pos += 8 + tlen
            if pos > len(data):
                return (len(data), True)
        return (pos, True)

    @staticmethod
    def _validate_pe(data):
        """Validate MZ + PE header. Returns (size, True) on valid PE, else (0, False).
        We can't size the file without parsing all sections; return len(data) as upper
        bound on success and let the user trim if needed."""
        import struct
        if len(data) < 64 or data[:2] != b'MZ':
            return (0, False)
        try:
            e_lfanew = struct.unpack('<I', data[0x3C:0x40])[0]
        except struct.error:
            return (0, False)
        if e_lfanew < 64 or e_lfanew + 4 > len(data):
            return (0, False)
        if data[e_lfanew:e_lfanew+4] != b'PE\x00\x00':
            return (0, False)
        # Parse PE optional header to get SizeOfImage
        coff_off = e_lfanew + 4
        if coff_off + 20 > len(data):
            return (len(data), True)
        try:
            opt_hdr_size = struct.unpack('<H', data[coff_off + 16:coff_off + 18])[0]
        except struct.error:
            return (len(data), True)
        opt_hdr_off = coff_off + 24
        if opt_hdr_size < 28 or opt_hdr_off + opt_hdr_size > len(data):
            return (len(data), True)
        # SizeOfImage is at offset 56 of the optional header (PE32 and PE32+)
        try:
            size_of_image = struct.unpack('<I', data[opt_hdr_off + 56:opt_hdr_off + 60])[0]
        except struct.error:
            return (len(data), True)
        if 0x400 <= size_of_image <= len(data):
            return (size_of_image, True)
        return (len(data), True)

    @staticmethod
    def _flac_walk(data, cap):
        """Walk FLAC METADATA_BLOCKs then accept audio frames until decoder limit / cap."""
        import struct
        n = min(len(data), cap)
        if n < 8 or data[:4] != b'fLaC':
            return 0
        pos = 4
        last_block = False
        while pos + 4 <= n and not last_block:
            header = data[pos]
            last_block = bool(header & 0x80)
            block_len = (data[pos+1] << 16) | (data[pos+2] << 8) | data[pos+3]
            pos += 4 + block_len
            if pos > n:
                return 0
        # After metadata, audio frames start. We can't trivially walk every frame here,
        # so accept up to cap (or the file end). The recovered file will be valid as long
        # as we have at least the metadata; truncation is tolerated by FLAC decoders.
        return n

    @staticmethod
    def _ogg_walk(data, cap):
        """Walk OGG pages; stop at the page with the EOS flag (header_type & 0x04) or end."""
        import struct
        n = min(len(data), cap)
        pos = 0
        last_good = 0
        while pos + 27 <= n:
            if data[pos:pos+4] != b'OggS':
                # OGG pages must be contiguous; mid-stream desync = end of stream
                return last_good
            header_type = data[pos+5]
            n_segments = data[pos+26]
            seg_table_end = pos + 27 + n_segments
            if seg_table_end > n:
                return last_good
            page_payload = sum(data[pos+27:seg_table_end])
            page_end = seg_table_end + page_payload
            if page_end > n:
                return last_good
            pos = page_end
            last_good = pos
            if header_type & 0x04:  # EOS
                return last_good
        return last_good

    @staticmethod
    def _mp4_walk(data):
        """Walk top-level MP4 atoms, summing their sizes; stop on first invalid atom."""
        import struct
        n = len(data)
        pos = 0
        last_good = 0
        seen_ftyp = False
        while pos + 8 <= n:
            atom_size = struct.unpack('>I', data[pos:pos+4])[0]
            atom_type = data[pos+4:pos+8]
            if atom_type == b'ftyp':
                seen_ftyp = True
            if atom_size == 1:
                # 64-bit extended size at next 8 bytes
                if pos + 16 > n:
                    return last_good
                atom_size = struct.unpack('>Q', data[pos+8:pos+16])[0]
            elif atom_size == 0:
                # extends to end-of-file
                return n if seen_ftyp else last_good
            if atom_size < 8 or pos + atom_size > n:
                return last_good
            # Sanity: atom type should be ASCII letters/digits/space
            if not all(0x20 <= b <= 0x7E for b in atom_type):
                return last_good
            pos += atom_size
            last_good = pos
        return last_good

    @staticmethod
    def _validate_audio(data, info, computed_size):
        """Return True if the recovered audio passes a basic structural sanity check."""
        container = info.get('container')
        # Container-typed formats: trust the magic + sub-magic; tiny valid files exist (e.g. 44-byte WAV header)
        if container == 'riff':
            return len(data) >= 12 and data[:4] == b'RIFF' and data[8:12] in (b'WAVE', b'AVI ', b'WEBP', b'RMID') and computed_size >= 12
        if container == 'aiff':
            return len(data) >= 12 and data[:4] == b'FORM' and data[8:12] in (b'AIFF', b'AIFC') and computed_size >= 12
        if container == 'flac':
            return data[:4] == b'fLaC' and computed_size > 8
        if container == 'ogg':
            return data[:4] == b'OggS' and computed_size >= 28
        if container == 'mp4':
            return data[4:8] == b'ftyp' and computed_size >= 16
        if container == 'dsf':
            return data[:4] == b'DSD ' and computed_size >= 28
        # Raw-frame formats: require a meaningful payload to filter random sync-word collisions
        if container in ('mp3-id3', 'mpeg'):
            return computed_size >= 1024
        if container == 'adts':
            return computed_size >= 512
        return computed_size >= 256
    
    # =====================================================================
    # PARALLEL SCAN ENGINE
    # =====================================================================
    # Pipeline: ONE I/O reader thread feeds large blocks to N scanner threads.
    # Each scanner has its own disk handle for "deep reads" needed by the
    # smart-size walkers. Sequential I/O on the producer side keeps HDD heads
    # happy; CPU-bound bytes.find() inside scanners runs in parallel because
    # CPython releases the GIL for that C call.

    @classmethod
    def _build_scan_index(cls, allowed_types=None):
        """Build precomputed lookup tables used by the block scanner.
        Returns (direct_sigs, container_patterns) where:
          direct_sigs: dict[bytes_signature] -> info dict (file starts at match)
          container_patterns: list of (search_pattern, file_offset_delta, dispatcher)
            dispatcher(header_bytes) -> info dict or None
        """
        direct = {}
        for sig, info in cls.FILE_SIGNATURES.items():
            if allowed_types is not None and info['type'] not in allowed_types:
                continue
            direct[sig] = info
        container_patterns = []
        # RIFF dispatcher
        if allowed_types is None or any(t in allowed_types for t in ('WAV', 'AVI', 'WEBP', 'RMID')):
            container_patterns.append((b'RIFF', 0, cls._identify_special))
        # ftyp dispatcher (file actually starts 4 bytes before the 'ftyp' literal)
        if allowed_types is None or any(t in allowed_types for t in ('M4A', 'M4B', 'M4P', 'MP4', 'MOV', '3GP')):
            container_patterns.append((b'ftyp', -4, cls._identify_special))
        return direct, container_patterns

    @staticmethod
    def _scan_block_for_matches(block, base_offset, direct_sigs, container_patterns):
        """Find every signature start inside a block. Returns sorted list of
        (absolute_offset, info_dict). Cross-block matches are handled by the caller
        via overlap regions; here we only scan the given bytes."""
        matches = []
        # Direct signatures: file starts at the match position
        for sig, info in direct_sigs.items():
            pos = 0
            slen = len(sig)
            while True:
                i = block.find(sig, pos)
                if i < 0:
                    break
                matches.append((base_offset + i, info))
                pos = i + slen  # non-overlapping; adequate for header-style sigs
        # Container patterns: dispatcher decides type from surrounding bytes
        for pattern, offset_delta, dispatcher in container_patterns:
            pos = 0
            plen = len(pattern)
            while True:
                i = block.find(pattern, pos)
                if i < 0:
                    break
                file_pos = i + offset_delta
                if file_pos >= 0 and file_pos + 32 <= len(block):
                    info = dispatcher(block[file_pos:file_pos + 32])
                    if info is not None:
                        matches.append((base_offset + file_pos, info))
                pos = i + plen
        matches.sort(key=lambda x: x[0])
        return matches

    _CUSTOM_VALIDATORS = {}  # populated below (after class body) to avoid forward refs

    def _classify_recovered(self, file_data, info):
        """Run smart-size + validate + footer fallback for a candidate file.
        Returns (actual_size, is_valid) or (0, False) if rejected."""
        # Custom structural validators (BMP, PE, etc.) take priority — they parse the
        # header to extract the true file size and reject random byte coincidences.
        validator_name = info.get('validator')
        if validator_name:
            validator = self._CUSTOM_VALIDATORS.get(validator_name)
            if validator:
                size, ok = validator(file_data)
                if ok and size > 0:
                    return (size, True)
                return (0, False)

        actual_size = 0
        is_valid = False
        # Audio-aware precise sizing
        if info.get('category') == 'audio' or info.get('container') in ('mp4', 'riff', 'aiff'):
            actual_size = self._smart_audio_size(file_data, info)
            if actual_size > 0:
                is_valid = self._validate_audio(file_data, info, actual_size)
        # Footer-based sizing (PDF/JPEG/PNG/etc.)
        footer = info.get('footer')
        if actual_size == 0 and footer:
            pos = file_data.find(footer)
            if pos > 0:
                actual_size = pos + len(footer)
                is_valid = True
        # Heuristic fallback
        if actual_size == 0:
            if info.get('requires_validation'):
                return (0, False)  # noisy sync-word formats: drop without walker confirmation
            actual_size = len(file_data)
            is_valid = len(file_data) >= 512
        return (actual_size, is_valid)

    def _run_parallel_scan(self, disk_index, max_bytes, allowed_types,
                           n_workers, block_mb, on_match, on_progress, cancel_flag):
        """Top-level scan orchestrator. Spawns 1 reader + n_workers scanners.
        Callbacks (on_match, on_progress) run in background threads — they must be
        thread-safe (typically push to a tkinter-safe queue)."""
        direct_sigs, container_patterns = self._build_scan_index(allowed_types)
        block_size = max(1, block_mb) * 1024 * 1024
        overlap = 64  # max signature length is small; 64 bytes is plenty
        disk_path = f"\\\\.\\PhysicalDrive{disk_index}"

        block_q = queue.Queue(maxsize=n_workers * 2)
        bytes_read_lock = threading.Lock()
        bytes_read = [0]
        files_found = [0]

        def reader():
            """Sequentially read big blocks, push to scanner queue."""
            try:
                with open(disk_path, "rb") as disk:
                    pos = 0
                    while pos < max_bytes and not cancel_flag.is_set():
                        to_read = min(block_size, max_bytes - pos)
                        try:
                            disk.seek(pos)
                            data = disk.read(to_read)
                        except OSError:
                            # Bad sector: skip ahead by one block
                            pos += block_size
                            continue
                        if not data:
                            break
                        block_q.put((pos, data))
                        pos += len(data)
            finally:
                # Sentinel for each scanner
                for _ in range(n_workers):
                    block_q.put(None)

        # Carry over the last `overlap` bytes of the previous block to detect signatures
        # that straddle a block boundary. We do this in the scanner using a per-worker
        # "previous tail" — but since blocks arrive in order to a shared queue, simpler
        # is to expand the read-side window: each block before scanning gets the last
        # `overlap` bytes of the prior block prepended. Implemented inside `scanner`.
        prev_tail = bytearray()
        prev_tail_lock = threading.Lock()

        def scanner():
            try:
                # Each scanner has its own read handle for "deep reads" past the block.
                with open(disk_path, "rb") as scan_disk:
                    while not cancel_flag.is_set():
                        item = block_q.get()
                        if item is None:
                            break
                        base, block = item
                        # Glue overlap from prior block (best-effort; not strict ordering)
                        with prev_tail_lock:
                            tail_copy = bytes(prev_tail) if base > 0 else b''
                            prev_tail.clear()
                            prev_tail.extend(block[-overlap:])
                        scan_data = tail_copy + block if tail_copy else block
                        scan_base = base - len(tail_copy)
                        matches = self._scan_block_for_matches(scan_data, scan_base, direct_sigs, container_patterns)
                        # Skip-past: once we accept a file, ignore further matches inside its byte range.
                        # This eliminates "MP3 found inside MP3" duplicates from MPEG sync words appearing
                        # in audio payload data.
                        next_safe_offset = 0
                        for abs_off, info in matches:
                            if cancel_flag.is_set():
                                break
                            if abs_off < next_safe_offset:
                                continue
                            try:
                                scan_disk.seek(abs_off)
                                file_data = scan_disk.read(info.get('max_size', 10*1024*1024))
                            except OSError:
                                continue
                            actual_size, is_valid = self._classify_recovered(file_data, info)
                            if actual_size <= 0:
                                continue
                            md5_hash = hashlib.md5(file_data[:actual_size]).hexdigest()
                            next_safe_offset = abs_off + actual_size
                            with bytes_read_lock:
                                files_found[0] += 1
                            on_match({
                                'sector': abs_off // 512,
                                'offset': abs_off,
                                'type': info['type'],
                                'ext': info['ext'],
                                'size': actual_size,
                                'valid': is_valid,
                                'md5': md5_hash,
                                'category': info.get('category', 'other'),
                            })
                        with bytes_read_lock:
                            bytes_read[0] += len(block)
                            on_progress(bytes_read[0], files_found[0])
            except Exception:
                pass

        reader_thread = threading.Thread(target=reader, daemon=True, name="grk-reader")
        scanner_threads = [threading.Thread(target=scanner, daemon=True, name=f"grk-scan-{i}")
                           for i in range(n_workers)]
        reader_thread.start()
        for t in scanner_threads:
            t.start()
        return reader_thread, scanner_threads

    # =====================================================================

    def _start_carving(self, d):
        carve_win = ctk.CTkToplevel(self)
        carve_win.title("Recuperación Forense de Archivos")
        carve_win.geometry("1150x820")
        carve_win.minsize(900, 700)
        carve_win.configure(fg_color="#0a0a0a")
        carve_win.transient(self)
        carve_win.grab_set()
        
        # ===== Per-window state (no class-level pollution between reopens) =====
        state = {
            'found': [],            # list of dicts (one per discovered file)
            'view': [],             # filtered/sorted indices into 'found'
            'item_to_idx': {},      # treeview item id -> index in 'found'
            'cancel': threading.Event(),
            'running': False,
            'result_queue': queue.Queue(),
            'progress': {'bytes': 0, 'files': 0, 'total': 1, 'started': 0.0},
            'sort_col': None,
            'sort_reverse': False,
            'format_vars': {},      # type_name -> BooleanVar
        }

        # Group file types by category for the format selector
        types_by_cat = {'audio': [], 'image': [], 'video': [], 'doc': [], 'other': []}
        seen = set()
        for info in self.FILE_SIGNATURES.values():
            t = info['type']
            if t in seen:
                continue
            seen.add(t)
            types_by_cat.setdefault(info.get('category', 'other'), []).append(t)
        # Add types only emitted by _identify_special (not in FILE_SIGNATURES dict)
        for extra_t, cat in [('WAV', 'audio'), ('AVI', 'video'), ('WEBP', 'image'), ('RMID', 'audio'),
                             ('M4A', 'audio'), ('M4B', 'audio'), ('M4P', 'audio'),
                             ('MP4', 'video'), ('MOV', 'video'), ('3GP', 'video')]:
            if extra_t not in seen:
                types_by_cat[cat].append(extra_t)
                seen.add(extra_t)
        for cat in types_by_cat:
            types_by_cat[cat].sort()

        # ----------------- Theme & ttk styling -----------------
        style = ttk.Style(carve_win)
        try:
            style.theme_use('clam')
        except Exception:
            pass
        style.configure('Carve.Treeview',
                        background='#141414', fieldbackground='#141414',
                        foreground='#e0e0e0', rowheight=22, borderwidth=0, font=(FONT_MONO, 9))
        style.configure('Carve.Treeview.Heading',
                        background='#222', foreground='#fff', borderwidth=0,
                        font=(FONT_MAIN, 9, 'bold'), padding=4)
        style.map('Carve.Treeview',
                  background=[('selected', '#3949ab')],
                  foreground=[('selected', '#ffffff')])
        style.map('Carve.Treeview.Heading', background=[('active', '#333')])

        # ----------------- HEADER -----------------
        header = ctk.CTkFrame(carve_win, fg_color="#161616", corner_radius=8)
        header.pack(fill="x", padx=10, pady=(10, 5))
        ctk.CTkLabel(header, text="🔬  Recuperación Forense",
                     font=(FONT_MAIN, 17, "bold"), text_color="#e0e0e0").pack(side="left", padx=14, pady=10)
        ctk.CTkLabel(header, text=f"Disco {d['index']}  ·  {d['model'][:35]}  ·  {d.get('size', 0)//(1024**3)} GB",
                     font=(FONT_MAIN, 10), text_color="#888").pack(side="right", padx=14)

        # ----------------- CONFIG (collapsible visually with sections) -----------------
        cfg = ctk.CTkFrame(carve_win, fg_color="#161616", corner_radius=8)
        cfg.pack(fill="x", padx=10, pady=5)

        # Row 1: depth + workers + block size
        row1 = ctk.CTkFrame(cfg, fg_color="transparent")
        row1.pack(fill="x", padx=12, pady=(10, 4))

        ctk.CTkLabel(row1, text="Profundidad:", font=(FONT_MAIN, 10, "bold"), text_color="#aaa").pack(side="left", padx=(0, 6))
        depth_var = ctk.StringVar(value="normal")
        for label, val in [("Rápido (5GB)", "quick"), ("Normal (25GB)", "normal"),
                            ("Profundo (100GB)", "deep"), ("Completo", "full")]:
            ctk.CTkRadioButton(row1, text=label, variable=depth_var, value=val,
                               font=(FONT_MAIN, 9), radiobutton_width=14, radiobutton_height=14).pack(side="left", padx=4)

        cpu_avail = max(1, (os.cpu_count() or 4))
        default_workers = min(4, cpu_avail)
        ctk.CTkLabel(row1, text=f"   |   Workers ({cpu_avail} CPUs):",
                     font=(FONT_MAIN, 10, "bold"), text_color="#aaa").pack(side="left", padx=(15, 4))
        workers_var = ctk.StringVar(value=str(default_workers))
        ctk.CTkOptionMenu(row1, values=[str(i) for i in range(1, cpu_avail + 1)],
                          variable=workers_var, width=60, height=24,
                          font=(FONT_MAIN, 9), dropdown_font=(FONT_MAIN, 9)).pack(side="left", padx=2)

        ctk.CTkLabel(row1, text="   Bloque:", font=(FONT_MAIN, 10, "bold"), text_color="#aaa").pack(side="left", padx=(10, 4))
        block_var = ctk.StringVar(value="16")
        ctk.CTkOptionMenu(row1, values=["4", "8", "16", "32", "64"],
                          variable=block_var, width=60, height=24,
                          font=(FONT_MAIN, 9), dropdown_font=(FONT_MAIN, 9)).pack(side="left", padx=2)
        ctk.CTkLabel(row1, text="MB", font=(FONT_MAIN, 9), text_color="#666").pack(side="left")

        # Row 2: format selection
        row2 = ctk.CTkFrame(cfg, fg_color="transparent")
        row2.pack(fill="x", padx=12, pady=(2, 10))
        ctk.CTkLabel(row2, text="Formatos a buscar:",
                     font=(FONT_MAIN, 10, "bold"), text_color="#aaa").pack(anchor="w")

        # Quick presets
        presets_row = ctk.CTkFrame(row2, fg_color="transparent")
        presets_row.pack(fill="x", pady=(4, 6))

        def _set_all_formats(value, only_cat=None):
            for cat, types in types_by_cat.items():
                if only_cat and cat != only_cat:
                    continue
                for t in types:
                    state['format_vars'][t].set(value)

        def _preset(only_cat=None):
            _set_all_formats(False)
            if only_cat is None:
                _set_all_formats(True)
            else:
                _set_all_formats(True, only_cat)

        for label, cat in [("Todo", None), ("Solo audio", 'audio'), ("Solo imágenes", 'image'),
                            ("Solo vídeo", 'video'), ("Solo documentos", 'doc'), ("Nada", '__none__')]:
            def _do(c=cat):
                if c == '__none__':
                    _set_all_formats(False)
                else:
                    _preset(c)
            ctk.CTkButton(presets_row, text=label, width=90, height=24, fg_color="#2a2a2a",
                          hover_color="#3a3a3a", font=(FONT_MAIN, 9), command=_do).pack(side="left", padx=2)

        # Per-format checkboxes grid by category
        fmt_grid = ctk.CTkFrame(row2, fg_color="#0e0e0e", corner_radius=6)
        fmt_grid.pack(fill="x")
        cat_colors = {'audio': '#4caf50', 'image': '#ff9800', 'video': '#e91e63', 'doc': '#03a9f4', 'other': '#9e9e9e'}
        cat_labels = {'audio': '🎵 Audio', 'image': '🖼 Imágenes', 'video': '🎬 Vídeo', 'doc': '📄 Documentos', 'other': '📦 Otros'}
        for col_i, cat in enumerate(['audio', 'image', 'video', 'doc', 'other']):
            col = ctk.CTkFrame(fmt_grid, fg_color="transparent")
            col.grid(row=0, column=col_i, sticky="nw", padx=8, pady=8)
            ctk.CTkLabel(col, text=cat_labels[cat], font=(FONT_MAIN, 10, "bold"),
                         text_color=cat_colors[cat]).pack(anchor="w")
            for t in types_by_cat.get(cat, []):
                v = ctk.BooleanVar(value=True)
                state['format_vars'][t] = v
                ctk.CTkCheckBox(col, text=t, variable=v, font=(FONT_MAIN, 9),
                                checkbox_width=14, checkbox_height=14).pack(anchor="w", pady=1)

        # ----------------- PROGRESS -----------------
        prog_box = ctk.CTkFrame(carve_win, fg_color="#161616", corner_radius=8)
        prog_box.pack(fill="x", padx=10, pady=5)

        prog_top = ctk.CTkFrame(prog_box, fg_color="transparent")
        prog_top.pack(fill="x", padx=12, pady=(10, 4))
        scan_btn = ctk.CTkButton(prog_top, text="▶  Iniciar escaneo", width=160, height=32,
                                  font=(FONT_MAIN, 11, "bold"), fg_color="#7b1fa2", hover_color="#9c27b0")
        scan_btn.pack(side="left", padx=(0, 6))
        cancel_btn = ctk.CTkButton(prog_top, text="⏹  Cancelar", width=110, height=32,
                                    font=(FONT_MAIN, 10), fg_color="#5a1a1a",
                                    hover_color="#7a2a2a", state="disabled")
        cancel_btn.pack(side="left")

        prog_bar = ctk.CTkProgressBar(prog_top, height=14, progress_color="#7b1fa2")
        prog_bar.pack(side="left", padx=12, fill="x", expand=True)
        prog_bar.set(0)

        prog_lbl = ctk.CTkLabel(prog_box, text="Listo para escanear",
                                 font=(FONT_MONO, 10), text_color="#888")
        prog_lbl.pack(anchor="w", padx=14, pady=(0, 10))

        # ----------------- LIVE FILTER -----------------
        flt_box = ctk.CTkFrame(carve_win, fg_color="#161616", corner_radius=8)
        flt_box.pack(fill="x", padx=10, pady=5)
        flt_row = ctk.CTkFrame(flt_box, fg_color="transparent")
        flt_row.pack(fill="x", padx=12, pady=8)

        ctk.CTkLabel(flt_row, text="🔍", font=(FONT_MAIN, 12)).pack(side="left", padx=(0, 4))
        search_var = ctk.StringVar()
        search_entry = ctk.CTkEntry(flt_row, textvariable=search_var, width=180, height=26,
                                     font=(FONT_MAIN, 10), placeholder_text="Tipo / hash / sector...")
        search_entry.pack(side="left", padx=2)

        ctk.CTkLabel(flt_row, text="  Tipo:", font=(FONT_MAIN, 10), text_color="#aaa").pack(side="left", padx=(8, 2))
        type_filter_var = ctk.StringVar(value="(todos)")
        type_filter_menu = ctk.CTkOptionMenu(flt_row, values=["(todos)"], variable=type_filter_var,
                                              width=110, height=26, font=(FONT_MAIN, 9),
                                              dropdown_font=(FONT_MAIN, 9))
        type_filter_menu.pack(side="left", padx=2)

        ctk.CTkLabel(flt_row, text="  Tamaño:", font=(FONT_MAIN, 10), text_color="#aaa").pack(side="left", padx=(8, 2))
        size_min_var = ctk.StringVar()
        ctk.CTkEntry(flt_row, textvariable=size_min_var, width=70, height=26,
                     font=(FONT_MAIN, 10), placeholder_text="min").pack(side="left", padx=2)
        ctk.CTkLabel(flt_row, text="–", font=(FONT_MAIN, 10), text_color="#aaa").pack(side="left")
        size_max_var = ctk.StringVar()
        ctk.CTkEntry(flt_row, textvariable=size_max_var, width=70, height=26,
                     font=(FONT_MAIN, 10), placeholder_text="max").pack(side="left", padx=2)
        size_unit_var = ctk.StringVar(value="KB")
        ctk.CTkOptionMenu(flt_row, values=["B", "KB", "MB"], variable=size_unit_var,
                          width=60, height=26, font=(FONT_MAIN, 9),
                          dropdown_font=(FONT_MAIN, 9)).pack(side="left", padx=2)

        valid_only_var = ctk.BooleanVar(value=False)
        ctk.CTkCheckBox(flt_row, text="Solo válidos", variable=valid_only_var,
                        font=(FONT_MAIN, 10), checkbox_width=14, checkbox_height=14).pack(side="left", padx=10)

        result_count_lbl = ctk.CTkLabel(flt_row, text="0/0", font=(FONT_MONO, 10), text_color="#888")
        result_count_lbl.pack(side="right", padx=4)

        # ----------------- RESULTS TABLE (ttk.Treeview) -----------------
        tbl_box = ctk.CTkFrame(carve_win, fg_color="#0a0a0a", corner_radius=8)
        tbl_box.pack(fill="both", expand=True, padx=10, pady=5)

        cols = (("type", "Tipo", 110), ("size", "Tamaño", 90), ("size_h", "Tamaño legible", 100),
                ("sector", "Sector", 110), ("offset", "Offset", 110),
                ("valid", "Validación", 90), ("md5", "MD5 (16)", 150))
        tree = ttk.Treeview(tbl_box, columns=[c[0] for c in cols], show="headings",
                             style="Carve.Treeview", selectmode="extended")

        def _sort_by(col):
            reverse = state['sort_col'] == col and not state['sort_reverse']
            state['sort_col'] = col
            state['sort_reverse'] = reverse
            _refresh_view()

        for cid, label, width in cols:
            tree.heading(cid, text=label, command=lambda c=cid: _sort_by(c))
            tree.column(cid, width=width, anchor="w", stretch=False)

        vsb = ttk.Scrollbar(tbl_box, orient="vertical", command=tree.yview)
        tree.configure(yscrollcommand=vsb.set)
        tree.pack(side="left", fill="both", expand=True, padx=(8, 0), pady=8)
        vsb.pack(side="right", fill="y", pady=8, padx=(0, 8))

        # Row tag colours
        tree.tag_configure("valid", foreground="#9ccc65")
        tree.tag_configure("partial", foreground="#ffb74d")
        tree.tag_configure("oddrow", background="#181818")

        # ----------------- ACTION BAR -----------------
        act = ctk.CTkFrame(carve_win, fg_color="#161616", corner_radius=8)
        act.pack(fill="x", padx=10, pady=(5, 10))
        act_inner = ctk.CTkFrame(act, fg_color="transparent")
        act_inner.pack(fill="x", padx=12, pady=8)

        def _select_visible_all():
            tree.selection_set(tree.get_children(''))
        def _select_visible_valid():
            ids = [iid for iid in tree.get_children('') if 'valid' in tree.item(iid, 'tags')]
            tree.selection_set(ids)
        def _select_none():
            tree.selection_set(())

        ctk.CTkButton(act_inner, text="Seleccionar todo", width=130, height=28, fg_color="#333",
                      hover_color="#444", font=(FONT_MAIN, 9), command=_select_visible_all).pack(side="left", padx=2)
        ctk.CTkButton(act_inner, text="Solo válidos", width=110, height=28, fg_color="#333",
                      hover_color="#444", font=(FONT_MAIN, 9), command=_select_visible_valid).pack(side="left", padx=2)
        ctk.CTkButton(act_inner, text="Limpiar selección", width=130, height=28, fg_color="#333",
                      hover_color="#444", font=(FONT_MAIN, 9), command=_select_none).pack(side="left", padx=2)

        export_btn = ctk.CTkButton(act_inner, text="📊 Exportar CSV", width=130, height=28,
                                    fg_color="#1565c0", hover_color="#1976d2", font=(FONT_MAIN, 9))
        export_btn.pack(side="left", padx=8)

        recover_btn = ctk.CTkButton(act_inner, text="💾  Recuperar seleccionados", width=210, height=32,
                                     fg_color="#2e7d32", hover_color="#388e3c",
                                     font=(FONT_MAIN, 11, "bold"))
        recover_btn.pack(side="right", padx=2)

        sig_count_lbl = ctk.CTkLabel(act_inner,
                                      text=f"{len(self.FILE_SIGNATURES)} firmas · {sum(len(v) for v in types_by_cat.values())} tipos",
                                      font=(FONT_MAIN, 9), text_color="#555")
        sig_count_lbl.pack(side="right", padx=10)

        # ===================== HELPERS =====================
        def _fmt_size(n):
            if n >= 1024*1024*1024: return f"{n/(1024**3):.2f} GB"
            if n >= 1024*1024:      return f"{n/(1024**2):.1f} MB"
            if n >= 1024:           return f"{n/1024:.0f} KB"
            return f"{n} B"

        def _fmt_duration(s):
            if s <= 0: return "—"
            if s < 60: return f"{int(s)}s"
            if s < 3600: return f"{int(s//60)}m {int(s%60)}s"
            return f"{int(s//3600)}h {int((s%3600)//60)}m"

        def _parse_size(text, unit):
            try:
                v = float(text)
            except (ValueError, TypeError):
                return None
            mult = {"B": 1, "KB": 1024, "MB": 1024*1024}.get(unit, 1)
            return v * mult

        def _refresh_view():
            """Apply filters + sort to state['found'], rebuild Treeview."""
            search = (search_var.get() or "").lower().strip()
            type_f = type_filter_var.get()
            valid_only = valid_only_var.get()
            unit = size_unit_var.get()
            smin = _parse_size(size_min_var.get(), unit)
            smax = _parse_size(size_max_var.get(), unit)

            view = []
            for i, f in enumerate(state['found']):
                if type_f and type_f != "(todos)" and f['type'] != type_f:
                    continue
                if valid_only and not f['valid']:
                    continue
                if smin is not None and f['size'] < smin:
                    continue
                if smax is not None and f['size'] > smax:
                    continue
                if search:
                    hay = f"{f['type']} {f['md5']} {f['sector']} {f['offset']:x}".lower()
                    if search not in hay:
                        continue
                view.append(i)

            sc = state['sort_col']
            if sc:
                key_map = {
                    'type': lambda i: state['found'][i]['type'],
                    'size': lambda i: state['found'][i]['size'],
                    'size_h': lambda i: state['found'][i]['size'],
                    'sector': lambda i: state['found'][i]['sector'],
                    'offset': lambda i: state['found'][i]['offset'],
                    'valid': lambda i: state['found'][i]['valid'],
                    'md5': lambda i: state['found'][i]['md5'],
                }
                view.sort(key=key_map.get(sc, lambda i: i), reverse=state['sort_reverse'])

            state['view'] = view
            # Rebuild treeview
            tree.delete(*tree.get_children())
            state['item_to_idx'].clear()
            for row_i, i in enumerate(view):
                f = state['found'][i]
                tag = 'valid' if f['valid'] else 'partial'
                tags = (tag, 'oddrow') if row_i % 2 else (tag,)
                iid = tree.insert('', 'end', values=(
                    f['type'], f['size'], _fmt_size(f['size']),
                    f"{f['sector']:,}", f"0x{f['offset']:X}",
                    "✓ Válido" if f['valid'] else "? Parcial",
                    f['md5'][:16] + "..."
                ), tags=tags)
                state['item_to_idx'][iid] = i
            result_count_lbl.configure(text=f"{len(view)}/{len(state['found'])}")

        def _refresh_type_menu():
            types = sorted({f['type'] for f in state['found']})
            type_filter_menu.configure(values=["(todos)"] + types)

        # Live filter triggers (debounced via after)
        _refresh_handle = [None]
        def _debounced_refresh(*_):
            if _refresh_handle[0]:
                carve_win.after_cancel(_refresh_handle[0])
            _refresh_handle[0] = carve_win.after(150, _refresh_view)
        for var in (search_var, type_filter_var, size_min_var, size_max_var, size_unit_var, valid_only_var):
            var.trace_add('write', _debounced_refresh)

        # ===================== SCAN ORCHESTRATION =====================

        def _drain_queue():
            """Pull results from worker queue and merge into state. Runs on UI thread."""
            new = 0
            try:
                while True:
                    item = state['result_queue'].get_nowait()
                    state['found'].append(item)
                    new += 1
            except queue.Empty:
                pass
            if new:
                _refresh_type_menu()
                _refresh_view()
            if state['running']:
                carve_win.after(120, _drain_queue)

        def _update_progress():
            p = state['progress']
            elapsed = max(0.001, time.time() - p['started'])
            done = p['bytes']
            total = max(1, p['total'])
            pct = min(1.0, done / total)
            speed = done / elapsed
            eta = (total - done) / speed if speed > 0 else 0
            prog_bar.set(pct)
            prog_lbl.configure(
                text=f"{_fmt_size(done)} / {_fmt_size(total)}  ·  "
                     f"{_fmt_size(int(speed))}/s  ·  ETA {_fmt_duration(eta)}  ·  "
                     f"{p['files']} archivos  ·  {pct*100:.1f}%",
                text_color="#9ccc65" if not state['running'] else "#aaa")
            if state['running']:
                carve_win.after(250, _update_progress)

        def _start_scan():
            if state['running']:
                return
            allowed = {t for t, v in state['format_vars'].items() if v.get()}
            if not allowed:
                messagebox.showwarning("Sin formatos", "Selecciona al menos un formato a buscar.")
                return

            depth_map = {'quick': 5*1024**3, 'normal': 25*1024**3, 'deep': 100*1024**3, 'full': -1}
            max_bytes = depth_map[depth_var.get()]
            disk_size = d.get('size', 0)
            if max_bytes == -1 or max_bytes > disk_size:
                max_bytes = disk_size
            if max_bytes <= 0:
                messagebox.showerror("Error", "No se pudo determinar el tamaño del disco.")
                return

            state['found'].clear()
            state['view'].clear()
            state['item_to_idx'].clear()
            tree.delete(*tree.get_children())
            state['cancel'].clear()
            state['running'] = True
            state['progress'] = {'bytes': 0, 'files': 0, 'total': max_bytes, 'started': time.time()}
            try:
                n_workers = int(workers_var.get())
            except ValueError:
                n_workers = default_workers
            try:
                block_mb = int(block_var.get())
            except ValueError:
                block_mb = 16

            scan_btn.configure(state="disabled")
            cancel_btn.configure(state="normal")
            prog_lbl.configure(text="Iniciando escaneo paralelo...", text_color="#fbc02d")

            def on_match(file_info):
                state['result_queue'].put(file_info)

            def on_progress(bytes_read, files_found):
                state['progress']['bytes'] = bytes_read
                state['progress']['files'] = files_found

            def _orchestrate():
                try:
                    reader_t, scanner_ts = self._run_parallel_scan(
                        d['index'], max_bytes, allowed,
                        n_workers, block_mb, on_match, on_progress, state['cancel'])
                    reader_t.join()
                    for t in scanner_ts:
                        t.join()
                except Exception as e:
                    carve_win.after(0, lambda: messagebox.showerror("Error de escaneo", str(e)))
                finally:
                    state['running'] = False
                    carve_win.after(0, _on_scan_done)

            def _on_scan_done():
                # Final drain and UI update
                _drain_queue()
                _update_progress()
                scan_btn.configure(state="normal")
                cancel_btn.configure(state="disabled")
                cancelled = state['cancel'].is_set()
                prog_lbl.configure(
                    text=("⛔ Cancelado · " if cancelled else "✓ Completado · ") +
                          f"{len(state['found'])} archivos encontrados en {_fmt_duration(time.time() - state['progress']['started'])}",
                    text_color="#cf6679" if cancelled else "#4caf50")

            threading.Thread(target=_orchestrate, daemon=True, name="grk-orchestrator").start()
            carve_win.after(120, _drain_queue)
            carve_win.after(250, _update_progress)

        def _cancel_scan():
            if state['running']:
                state['cancel'].set()
                prog_lbl.configure(text="Cancelando...", text_color="#cf6679")

        scan_btn.configure(command=_start_scan)
        cancel_btn.configure(command=_cancel_scan)

        # ===================== RECOVER & EXPORT =====================

        def _recover_selected():
            from tkinter import filedialog
            sel = tree.selection()
            if not sel:
                messagebox.showinfo("Info", "Selecciona al menos un archivo en la tabla.")
                return
            selected_files = [state['found'][state['item_to_idx'][iid]] for iid in sel if iid in state['item_to_idx']]
            if not selected_files:
                return
            dest_dir = filedialog.askdirectory(title="Carpeta de destino")
            if not dest_dir:
                return

            recover_btn.configure(state="disabled")
            prog_lbl.configure(text=f"Recuperando 0/{len(selected_files)}...", text_color="#fbc02d")
            done_counter = [0]
            errors = []

            def _recover_one(disk_handle, file_info):
                try:
                    disk_handle.seek(file_info['offset'])
                    data = disk_handle.read(file_info['size'])
                    md5 = file_info['md5'][:8]
                    fn = f"recovered_{file_info['sector']}_{md5}{file_info['ext']}"
                    fp = os.path.join(dest_dir, fn)
                    with open(fp, 'wb') as out:
                        out.write(data)
                    return fn
                except Exception as e:
                    errors.append((file_info['sector'], str(e)))
                    return None

            def _recover_worker(chunk):
                disk_path = f"\\\\.\\PhysicalDrive{d['index']}"
                try:
                    with open(disk_path, "rb") as disk:
                        for f in chunk:
                            if state['cancel'].is_set():
                                return
                            _recover_one(disk, f)
                            done_counter[0] += 1
                except Exception as e:
                    errors.append(('worker', str(e)))

            def _orchestrate_recover():
                try:
                    n_rw = max(1, min(int(workers_var.get()), 4))  # cap recovery parallelism
                except ValueError:
                    n_rw = 2
                state['cancel'].clear()
                # Split selected_files across n_rw workers
                chunks = [[] for _ in range(n_rw)]
                for i, f in enumerate(selected_files):
                    chunks[i % n_rw].append(f)
                threads = [threading.Thread(target=_recover_worker, args=(c,), daemon=True) for c in chunks if c]
                for t in threads:
                    t.start()

                def _poll():
                    n = done_counter[0]
                    prog_lbl.configure(text=f"Recuperando {n}/{len(selected_files)}...", text_color="#fbc02d")
                    if any(t.is_alive() for t in threads):
                        carve_win.after(150, _poll)
                    else:
                        _recover_finalize()
                carve_win.after(150, _poll)

                def _recover_finalize():
                    # Generate CSV report
                    try:
                        with open(os.path.join(dest_dir, "recovery_report.csv"), 'w', encoding='utf-8') as fh:
                            fh.write("Sector,Offset_Hex,Type,Size,MD5,Filename,Valid\n")
                            for f in selected_files:
                                fn = f"recovered_{f['sector']}_{f['md5'][:8]}{f['ext']}"
                                fh.write(f"{f['sector']},0x{f['offset']:X},{f['type']},{f['size']},{f['md5']},{fn},{f['valid']}\n")
                    except Exception:
                        pass
                    recover_btn.configure(state="normal")
                    msg = f"Recuperados: {done_counter[0]}/{len(selected_files)}\nDestino: {dest_dir}\nReporte: recovery_report.csv"
                    if errors:
                        msg += f"\n\nErrores: {len(errors)} (ver consola)"
                    prog_lbl.configure(text=f"✓ Recuperación finalizada: {done_counter[0]} archivos",
                                        text_color="#4caf50")
                    messagebox.showinfo("Completado", msg)

            threading.Thread(target=_orchestrate_recover, daemon=True).start()

        def _export_csv():
            from tkinter import filedialog
            if not state['found']:
                messagebox.showinfo("Info", "No hay archivos para exportar.")
                return
            path = filedialog.asksaveasfilename(defaultextension=".csv", filetypes=[("CSV", "*.csv")])
            if not path:
                return
            with open(path, 'w', encoding='utf-8') as fh:
                fh.write("Sector,Offset_Hex,Type,Ext,Size_Bytes,Valid,MD5\n")
                for f in state['found']:
                    fh.write(f"{f['sector']},0x{f['offset']:X},{f['type']},{f['ext']},{f['size']},{f['valid']},{f['md5']}\n")
            messagebox.showinfo("Exportado", f"Reporte guardado en:\n{path}")

        export_btn.configure(command=_export_csv)
        recover_btn.configure(command=_recover_selected)

        # Cleanup on close
        def _on_close():
            state['cancel'].set()
            carve_win.destroy()
        carve_win.protocol("WM_DELETE_WINDOW", _on_close)

        _refresh_view()

    def _open_hex(self, d):
        # Instanciamos la ventana forense dedicada
        ForensicHexWindow(self, d, self.sys_tool)

    def _console_scan(self, l):
        if not l: return
        top = ctk.CTkToplevel(self)
        top.geometry("600x400")
        txt = ctk.CTkTextbox(top, fg_color="black", text_color="#0f0")
        txt.pack(fill="both", expand=True)
        def _run():
            p = self.sys_tool.scan_drive_sectors(l)
            if p:
                for line in p.stdout: txt.insert("end", line); txt.see("end")
        threading.Thread(target=_run, daemon=True).start()

    def _view_health(self):
        f = ctk.CTkScrollableFrame(self.main_area, fg_color="transparent")
        f.pack(fill="both", expand=True)
        ctk.CTkLabel(f, text="Diagnóstico S.M.A.R.T", font=(FONT_MAIN, 22, "bold")).pack(pady=15)
        
        for d in self.disks_cache:
            c = ctk.CTkFrame(f, fg_color=THEME["card"])
            c.pack(fill="x", pady=8, padx=20)
            
            # Header row
            header = ctk.CTkFrame(c, fg_color="transparent")
            header.pack(fill="x", padx=10, pady=8)
            ctk.CTkLabel(header, text=f"Disco {d['index']} - {d['model']}", font=(FONT_MAIN, 14, "bold")).pack(side="left")
            
            # Info row
            info_row = ctk.CTkFrame(c, fg_color="#1a1a1a", corner_radius=4)
            info_row.pack(fill="x", padx=10, pady=(0, 8))
            
            # Placeholders
            temp_lbl = ctk.CTkLabel(info_row, text="Temp: --", font=(FONT_MONO, 11), width=100)
            temp_lbl.pack(side="left", padx=8, pady=6)
            
            wear_lbl = ctk.CTkLabel(info_row, text="Vida: --", font=(FONT_MONO, 11), width=100)
            wear_lbl.pack(side="left", padx=8)
            
            hours_lbl = ctk.CTkLabel(info_row, text="Horas: --", font=(FONT_MONO, 11), width=120)
            hours_lbl.pack(side="left", padx=8)
            
            status_lbl = ctk.CTkLabel(info_row, text="Estado: Analizando...", font=(FONT_MAIN, 11), text_color="#888")
            status_lbl.pack(side="left", padx=8)
            
            def _load(idx=d['index'], t_lbl=temp_lbl, w_lbl=wear_lbl, h_lbl=hours_lbl, s_lbl=status_lbl):
                dt = self.sys_tool.get_disk_health_details(idx)
                
                # Temperature
                temp = dt.get('Temperature', 'N/A')
                temp_color = "#4caf50" if temp != "N/A" else "#888"
                if temp != "N/A":
                    try:
                        temp_val = int(temp.replace(" °C", "").replace("°C", ""))
                        if temp_val > 55:
                            temp_color = "#f44336"  # Red > 55°C
                        elif temp_val > 45:
                            temp_color = "#ff9800"  # Orange > 45°C
                    except: pass
                
                # Wear (0 = 0% desgaste = 100% vida)
                wear = dt.get('Wear', 'N/A')
                if wear == "N/A" or wear is None:
                    wear_text = "Vida: N/A"
                    wear_color = "#888"
                else:
                    wear_text = f"Vida: {wear}" if "%" in str(wear) else f"Vida: 100%"
                    wear_color = "#4caf50"
                
                # Power On Hours
                poh = dt.get('PowerOnHours')
                if poh:
                    if poh > 8760:  # > 1 año
                        hours_text = f"Horas: {poh:,} (~{poh//8760} años)"
                    else:
                        hours_text = f"Horas: {poh:,}"
                else:
                    hours_text = "Horas: N/A"
                
                # Status
                status = dt.get('Status', 'OK')
                status_color = "#4caf50" if status in ["OK", "Healthy"] else "#ff9800" if status == "WARNING" else "#f44336"
                
                # Update UI
                self.after(0, lambda: [
                    t_lbl.configure(text=f"Temp: {temp}", text_color=temp_color),
                    w_lbl.configure(text=wear_text, text_color=wear_color),
                    h_lbl.configure(text=hours_text),
                    s_lbl.configure(text=f"Estado: {status}", text_color=status_color)
                ])
                
            threading.Thread(target=_load, daemon=True).start()

    # ========================================================
    # USB BOOTEABLE CREATOR (Rufus-Style)
    # ========================================================
    def _view_usb_creator(self):
        # Scrollable container for small screens
        scroll = ctk.CTkScrollableFrame(self.main_area, fg_color="transparent")
        scroll.pack(fill="both", expand=True)
        
        # Header
        header = ctk.CTkFrame(scroll, fg_color="transparent")
        header.pack(fill="x", pady=(0, 10))
        ctk.CTkLabel(header, text="💿 Creador de USB Booteable", font=(FONT_MAIN, 24, "bold"), text_color=THEME["text_h1"]).pack(side="left")
        
        # Warning
        warn = ctk.CTkFrame(scroll, fg_color="#b71c1c", corner_radius=8)
        warn.pack(fill="x", pady=8)
        ctk.CTkLabel(warn, text="⚠️ ADVERTENCIA: Todos los datos del USB seleccionado serán BORRADOS", 
                     font=(FONT_MAIN, 11, "bold"), text_color="white").pack(pady=8)
        
        # Main Form
        form = ctk.CTkFrame(scroll, fg_color=THEME["card"], corner_radius=10)
        form.pack(fill="x", pady=8)

        
        # --- USB Selection ---
        row1 = ctk.CTkFrame(form, fg_color="transparent")
        row1.pack(fill="x", padx=20, pady=15)
        
        ctk.CTkLabel(row1, text="💾 Dispositivo USB:", font=(FONT_MAIN, 13, "bold"), width=150, anchor="w").pack(side="left")
        
        self.usb_devices = self._get_removable_drives()
        self.usb_combo = ctk.CTkComboBox(row1, values=self.usb_devices if self.usb_devices else ["No se detectaron USBs"], width=350)
        self.usb_combo.pack(side="left", padx=10)
        
        ctk.CTkButton(row1, text="🔄", width=40, command=self._refresh_usb_list).pack(side="left")
        
        # --- ISO Selection ---
        row2 = ctk.CTkFrame(form, fg_color="transparent")
        row2.pack(fill="x", padx=20, pady=15)
        
        ctk.CTkLabel(row2, text="📀 Archivo ISO:", font=(FONT_MAIN, 13, "bold"), width=150, anchor="w").pack(side="left")
        
        self.iso_path_var = ctk.StringVar(value="Ningún archivo seleccionado")
        self.iso_entry = ctk.CTkEntry(row2, textvariable=self.iso_path_var, width=300, state="readonly")
        self.iso_entry.pack(side="left", padx=10)
        
        ctk.CTkButton(row2, text="Examinar...", width=100, command=self._browse_iso).pack(side="left")
        
        # --- Partition Scheme ---
        row3 = ctk.CTkFrame(form, fg_color="transparent")
        row3.pack(fill="x", padx=20, pady=15)
        
        ctk.CTkLabel(row3, text="📐 Esquema:", font=(FONT_MAIN, 13, "bold"), width=150, anchor="w").pack(side="left")
        
        self.scheme_var = ctk.StringVar(value="GPT")
        ctk.CTkRadioButton(row3, text="GPT (UEFI)", variable=self.scheme_var, value="GPT").pack(side="left", padx=10)
        ctk.CTkRadioButton(row3, text="MBR (Legacy BIOS)", variable=self.scheme_var, value="MBR").pack(side="left", padx=10)
        
        # --- File System ---
        row4 = ctk.CTkFrame(form, fg_color="transparent")
        row4.pack(fill="x", padx=20, pady=15)
        
        ctk.CTkLabel(row4, text="💽 Sistema de Archivos:", font=(FONT_MAIN, 13, "bold"), width=150, anchor="w").pack(side="left")
        
        self.fs_var = ctk.StringVar(value="FAT32")
        ctk.CTkRadioButton(row4, text="FAT32 (Recomendado)", variable=self.fs_var, value="FAT32").pack(side="left", padx=10)
        ctk.CTkRadioButton(row4, text="NTFS (ISOs > 4GB)", variable=self.fs_var, value="NTFS").pack(side="left", padx=10)
        
        # --- Windows 11 Bypass Options ---
        self._section_header(self.main_area, "🛡️ Opciones Windows 11 (Bypass Requisitos)")
        
        bypass_frame = ctk.CTkFrame(self.main_area, fg_color=THEME["card"], corner_radius=8)
        bypass_frame.pack(fill="x", pady=8)
        
        bypass_info = ctk.CTkLabel(bypass_frame, text="Estas opciones modifican el USB para permitir instalar Windows 11 en hardware no soportado oficialmente.",
                                    font=(FONT_MAIN, 10), text_color="#888", wraplength=600)
        bypass_info.pack(pady=(8, 5), padx=15)
        
        # Bypass checkboxes row 1
        bypass_row1 = ctk.CTkFrame(bypass_frame, fg_color="transparent")
        bypass_row1.pack(fill="x", padx=15, pady=5)
        
        self.bypass_tpm = ctk.BooleanVar(value=False)
        self.bypass_secureboot = ctk.BooleanVar(value=False)
        self.bypass_ram = ctk.BooleanVar(value=False)
        self.bypass_storage = ctk.BooleanVar(value=False)
        
        ctk.CTkCheckBox(bypass_row1, text="Sin TPM 2.0", variable=self.bypass_tpm, 
                        font=(FONT_MAIN, 11)).pack(side="left", padx=15)
        ctk.CTkCheckBox(bypass_row1, text="Sin Secure Boot", variable=self.bypass_secureboot,
                        font=(FONT_MAIN, 11)).pack(side="left", padx=15)
        ctk.CTkCheckBox(bypass_row1, text="Sin RAM mínima", variable=self.bypass_ram,
                        font=(FONT_MAIN, 11)).pack(side="left", padx=15)
        ctk.CTkCheckBox(bypass_row1, text="Sin almacenamiento mínimo", variable=self.bypass_storage,
                        font=(FONT_MAIN, 11)).pack(side="left", padx=15)
        
        # Bypass checkboxes row 2
        bypass_row2 = ctk.CTkFrame(bypass_frame, fg_color="transparent")
        bypass_row2.pack(fill="x", padx=15, pady=(5, 10))
        
        self.bypass_msonline = ctk.BooleanVar(value=False)
        self.bypass_cpu = ctk.BooleanVar(value=False)
        
        ctk.CTkCheckBox(bypass_row2, text="Permitir Cuenta Local (Sin Microsoft)", variable=self.bypass_msonline,
                        font=(FONT_MAIN, 11)).pack(side="left", padx=15)
        ctk.CTkCheckBox(bypass_row2, text="Sin CPU soportada", variable=self.bypass_cpu,
                        font=(FONT_MAIN, 11)).pack(side="left", padx=15)
        
        # Quick select buttons
        quick_row = ctk.CTkFrame(bypass_frame, fg_color="transparent")
        quick_row.pack(fill="x", padx=15, pady=(0, 10))
        
        def _select_all_bypass():
            self.bypass_tpm.set(True)
            self.bypass_secureboot.set(True)
            self.bypass_ram.set(True)
            self.bypass_storage.set(True)
            self.bypass_msonline.set(True)
            self.bypass_cpu.set(True)
        
        def _clear_all_bypass():
            self.bypass_tpm.set(False)
            self.bypass_secureboot.set(False)
            self.bypass_ram.set(False)
            self.bypass_storage.set(False)
            self.bypass_msonline.set(False)
            self.bypass_cpu.set(False)
        
        ctk.CTkButton(quick_row, text="✓ Todos", width=80, height=25, fg_color="#37474f",
                      command=_select_all_bypass).pack(side="left", padx=5)
        ctk.CTkButton(quick_row, text="✗ Ninguno", width=80, height=25, fg_color="#37474f",
                      command=_clear_all_bypass).pack(side="left", padx=5)
        ctk.CTkLabel(quick_row, text="💡 Marcar 'Todos' para máxima compatibilidad en equipos antiguos",
                     font=(FONT_MAIN, 9), text_color="#666").pack(side="left", padx=15)
        
        # --- Quick ISO Links ---
        self._section_header(scroll, "🔗 Descargar ISOs Populares")
        
        links_frame = ctk.CTkFrame(scroll, fg_color=THEME["card"], corner_radius=8)
        links_frame.pack(fill="x", pady=8)
        
        # Row 1: Main distros
        links_row1 = ctk.CTkFrame(links_frame, fg_color="transparent")
        links_row1.pack(fill="x", padx=15, pady=(10, 5))
        
        isos_row1 = [
            ("Ubuntu", "https://ubuntu.com/download/desktop"),
            ("Fedora", "https://fedoraproject.org/workstation/download"),
            ("Mint", "https://linuxmint.com/download.php"),
            ("Windows", "https://www.microsoft.com/software-download/windows11"),
            ("Arch", "https://archlinux.org/download/"),
        ]
        
        for name, url in isos_row1:
            ctk.CTkButton(links_row1, text=name, width=80, height=28, fg_color="#37474f",
                          command=lambda u=url: self._open_url(u)).pack(side="left", padx=4)
        
        # Row 2: More distros
        links_row2 = ctk.CTkFrame(links_frame, fg_color="transparent")
        links_row2.pack(fill="x", padx=15, pady=(0, 10))
        
        isos_row2 = [
            ("Debian", "https://www.debian.org/distrib/"),
            ("Pop!_OS", "https://pop.system76.com/"),
            ("Manjaro", "https://manjaro.org/download/"),
            ("openSUSE", "https://get.opensuse.org/"),
            ("Kali", "https://www.kali.org/get-kali/"),
        ]
        
        for name, url in isos_row2:
            ctk.CTkButton(links_row2, text=name, width=80, height=28, fg_color="#455a64",
                          command=lambda u=url: self._open_url(u)).pack(side="left", padx=4)
        
        # Row 3: Specialty distros
        links_row3 = ctk.CTkFrame(links_frame, fg_color="transparent")
        links_row3.pack(fill="x", padx=15, pady=(0, 10))
        
        isos_row3 = [
            ("Slax", "https://www.slax.org/"),
            ("Wifislax", "https://www.wifislax.com/"),
            ("UbuntuStudio", "https://ubuntustudio.org/download/"),
            ("Puppy", "https://puppylinux-woof-ce.github.io/"),
            ("Zorin", "https://zorin.com/os/download/"),
        ]
        
        for name, url in isos_row3:
            ctk.CTkButton(links_row3, text=name, width=80, height=28, fg_color="#546e7a",
                          command=lambda u=url: self._open_url(u)).pack(side="left", padx=4)


        # --- Progress Section ---
        prog_frame = ctk.CTkFrame(scroll, fg_color=THEME["card"], corner_radius=10)
        prog_frame.pack(fill="x", pady=10)
        
        self.usb_status = ctk.CTkLabel(prog_frame, text="Listo para grabar", font=(FONT_MAIN, 12), text_color="gray")
        self.usb_status.pack(pady=8)
        
        self.usb_progress = ctk.CTkProgressBar(prog_frame, width=400)
        self.usb_progress.pack(pady=4)
        self.usb_progress.set(0)
        
        self.usb_progress_lbl = ctk.CTkLabel(prog_frame, text="0%", font=(FONT_MAIN, 11))
        self.usb_progress_lbl.pack(pady=4)
        
        # --- Start Button ---
        ctk.CTkButton(scroll, text="🔥 INICIAR GRABACIÓN", height=45, font=(FONT_MAIN, 14, "bold"),
                      fg_color="#d32f2f", hover_color="#b71c1c",
                      command=self._start_usb_write).pack(pady=15)


    def _get_removable_drives(self):
        """Detecta unidades USB removibles"""
        import subprocess
        drives = []
        try:
            cmd = "Get-Disk | Where-Object {$_.BusType -eq 'USB'} | Select-Object Number, FriendlyName, Size | ConvertTo-Json"
            r = subprocess.run(["powershell", "-Command", cmd], capture_output=True, text=True, timeout=15)
            if r.returncode == 0 and r.stdout.strip():
                import json
                data = json.loads(r.stdout)
                if isinstance(data, dict): data = [data]
                for d in data:
                    size_gb = int(d['Size']) / (1024**3) if d.get('Size') else 0
                    drives.append(f"Disco {d['Number']}: {d['FriendlyName']} ({size_gb:.1f} GB)")
        except Exception as e:
            print(f"USB detection error: {e}")
        return drives

    def _refresh_usb_list(self):
        self.usb_devices = self._get_removable_drives()
        self.usb_combo.configure(values=self.usb_devices if self.usb_devices else ["No se detectaron USBs"])
        if self.usb_devices:
            self.usb_combo.set(self.usb_devices[0])

    def _browse_iso(self):
        from tkinter import filedialog
        path = filedialog.askopenfilename(
            title="Seleccionar archivo ISO",
            filetypes=[("Archivos ISO", "*.iso"), ("Todos los archivos", "*.*")]
        )
        if path:
            self.iso_path_var.set(path)
            # Get file size
            size_gb = os.path.getsize(path) / (1024**3)
            self.usb_status.configure(text=f"ISO seleccionada: {os.path.basename(path)} ({size_gb:.2f} GB)")
            
            # Auto-select NTFS if ISO > 4GB
            if size_gb > 4:
                self.fs_var.set("NTFS")

    def _open_url(self, url):
        import webbrowser
        webbrowser.open(url)

    def _section_header(self, parent, text):
        ctk.CTkLabel(parent, text=text, font=(FONT_MAIN, 14, "bold"), 
                     text_color=THEME["accent"]).pack(anchor="w", pady=(15, 5))

    def _start_usb_write(self):
        # Validations
        iso_path = self.iso_path_var.get()
        if not iso_path or iso_path == "Ningún archivo seleccionado" or not os.path.exists(iso_path):
            messagebox.showerror("Error", "Selecciona un archivo ISO válido")
            return
        
        usb_selection = self.usb_combo.get()
        if "No se detectaron" in usb_selection:
            messagebox.showerror("Error", "Conecta un USB y presiona el botón de actualizar")
            return
        
        # Extract disk number
        try:
            disk_num = int(usb_selection.split(":")[0].replace("Disco ", ""))
        except:
            messagebox.showerror("Error", "No se pudo identificar el disco USB")
            return
        
        # Safety: Don't allow writing to disk 0 (usually system disk)
        if disk_num == 0:
            messagebox.showerror("Error", "No se puede escribir al Disco 0 (disco del sistema)")
            return
        
        # Confirm
        if not messagebox.askyesno("⚠️ CONFIRMAR BORRADO", 
                f"¿Estás SEGURO de que quieres grabar al:\n\n{usb_selection}\n\n"
                "TODOS LOS DATOS SERÁN BORRADOS permanentemente.\n\n"
                "Esta acción NO se puede deshacer."):
            return
        
        scheme = self.scheme_var.get()
        fs = self.fs_var.get()
        
        # Capture bypass options
        bypass_options = {
            'tpm': self.bypass_tpm.get(),
            'secureboot': self.bypass_secureboot.get(),
            'ram': self.bypass_ram.get(),
            'storage': self.bypass_storage.get(),
            'msonline': self.bypass_msonline.get(),
            'cpu': self.bypass_cpu.get()
        }
        any_bypass = any(bypass_options.values())
        
        self.usb_status.configure(text="Preparando USB...", text_color="yellow")
        self.usb_progress.set(0)
        
        def _write_worker():
            import subprocess
            try:
                # Step 1: Clean and format the USB
                self.after(0, lambda: [self.usb_status.configure(text="Paso 1/4: Limpiando disco..."), self.usb_progress.set(0.1)])
                
                diskpart_script = f"""
select disk {disk_num}
clean
convert {scheme.lower()}
create partition primary
format fs={fs.lower()} quick
assign
exit
"""
                # Write script to temp file
                script_path = os.path.join(os.environ['TEMP'], 'grk_diskpart.txt')
                with open(script_path, 'w') as f:
                    f.write(diskpart_script)
                
                result = subprocess.run(["diskpart", "/s", script_path], capture_output=True, text=True, timeout=120, creationflags=SUBPROCESS_FLAGS)
                
                if result.returncode != 0:
                    raise Exception(f"Diskpart failed: {result.stderr}")
                
                self.after(0, lambda: [self.usb_status.configure(text="Paso 2/4: Copiando archivos ISO..."), self.usb_progress.set(0.25)])
                
                # Step 2: Get the assigned drive letter
                import time
                time.sleep(2)  # Wait for Windows to assign letter
                
                # Find the USB letter
                letter_cmd = f"Get-Partition -DiskNumber {disk_num} | Where-Object {{$_.DriveLetter}} | Select-Object -ExpandProperty DriveLetter"
                lr = subprocess.run(["powershell", "-Command", letter_cmd], capture_output=True, text=True, creationflags=SUBPROCESS_FLAGS)
                usb_letter = lr.stdout.strip()
                
                if not usb_letter:
                    raise Exception("No se pudo obtener la letra del USB")
                
                # Step 3: Mount ISO and copy files
                self.after(0, lambda: self.usb_status.configure(text="Paso 3/4: Montando ISO y copiando..."))
                
                # Mount ISO
                mount_cmd = f"Mount-DiskImage -ImagePath '{iso_path}' -PassThru | Get-Volume | Select-Object -ExpandProperty DriveLetter"
                mr = subprocess.run(["powershell", "-Command", mount_cmd], capture_output=True, text=True, creationflags=SUBPROCESS_FLAGS)
                iso_letter = mr.stdout.strip()
                
                if not iso_letter:
                    raise Exception("No se pudo montar la ISO")
                
                # Copy files with robocopy (faster and shows progress)
                copy_cmd = f"robocopy {iso_letter}:\\ {usb_letter}:\\ /E /NFL /NDL /NJH /NJS /nc /ns /np"
                subprocess.run(copy_cmd, shell=True, capture_output=True, creationflags=SUBPROCESS_FLAGS)
                
                self.after(0, lambda: self.usb_progress.set(0.7))
                
                # Step 4: Apply Windows 11 bypass if any option is selected
                if any_bypass:
                    self.after(0, lambda: self.usb_status.configure(text="Paso 4/4: Aplicando bypass Windows 11..."))
                    
                    # Create the bypass registry file
                    bypass_reg_content = """Windows Registry Editor Version 5.00

[HKEY_LOCAL_MACHINE\\SYSTEM\\Setup\\LabConfig]
"""
                    if bypass_options['tpm']:
                        bypass_reg_content += '"BypassTPMCheck"=dword:00000001\n'
                    if bypass_options['secureboot']:
                        bypass_reg_content += '"BypassSecureBootCheck"=dword:00000001\n'
                    if bypass_options['ram']:
                        bypass_reg_content += '"BypassRAMCheck"=dword:00000001\n'
                    if bypass_options['storage']:
                        bypass_reg_content += '"BypassStorageCheck"=dword:00000001\n'
                    if bypass_options['cpu']:
                        bypass_reg_content += '"BypassCPUCheck"=dword:00000001\n'
                    
                    # Create directories and write registry file
                    bypass_dir = os.path.join(f"{usb_letter}:", "sources", "$OEM$", "$$", "Panther")
                    os.makedirs(bypass_dir, exist_ok=True)
                    
                    # Also create the SetupComplete script approach for more reliable bypass
                    setup_dir = os.path.join(f"{usb_letter}:", "sources", "$OEM$", "$$", "Setup", "Scripts")
                    os.makedirs(setup_dir, exist_ok=True)
                    
                    # Write bypass.reg
                    bypass_reg_path = os.path.join(bypass_dir, "bypass.reg")
                    with open(bypass_reg_path, 'w', encoding='utf-8') as f:
                        f.write(bypass_reg_content)
                    
                    # Create autounattend.xml for bypass during installation
                    autounattend_content = '''<?xml version="1.0" encoding="utf-8"?>
<unattend xmlns="urn:schemas-microsoft-com:unattend">
    <settings pass="windowsPE">
        <component name="Microsoft-Windows-Setup" processorArchitecture="amd64" publicKeyToken="31bf3856ad364e35" language="neutral" versionScope="nonSxS">
            <RunSynchronous>
                <RunSynchronousCommand wcm:action="add">
                    <Order>1</Order>
                    <Path>reg add HKLM\\SYSTEM\\Setup\\LabConfig /v BypassTPMCheck /t REG_DWORD /d 1 /f</Path>
                </RunSynchronousCommand>
                <RunSynchronousCommand wcm:action="add">
                    <Order>2</Order>
                    <Path>reg add HKLM\\SYSTEM\\Setup\\LabConfig /v BypassSecureBootCheck /t REG_DWORD /d 1 /f</Path>
                </RunSynchronousCommand>
                <RunSynchronousCommand wcm:action="add">
                    <Order>3</Order>
                    <Path>reg add HKLM\\SYSTEM\\Setup\\LabConfig /v BypassRAMCheck /t REG_DWORD /d 1 /f</Path>
                </RunSynchronousCommand>
                <RunSynchronousCommand wcm:action="add">
                    <Order>4</Order>
                    <Path>reg add HKLM\\SYSTEM\\Setup\\LabConfig /v BypassStorageCheck /t REG_DWORD /d 1 /f</Path>
                </RunSynchronousCommand>
                <RunSynchronousCommand wcm:action="add">
                    <Order>5</Order>
                    <Path>reg add HKLM\\SYSTEM\\Setup\\LabConfig /v BypassCPUCheck /t REG_DWORD /d 1 /f</Path>
                </RunSynchronousCommand>
            </RunSynchronous>
        </component>
    </settings>
'''
                    # Add Microsoft account bypass if selected
                    if bypass_options['msonline']:
                        autounattend_content += '''    <settings pass="oobeSystem">
        <component name="Microsoft-Windows-Shell-Setup" processorArchitecture="amd64" publicKeyToken="31bf3856ad364e35" language="neutral" versionScope="nonSxS">
            <OOBE>
                <HideOnlineAccountScreens>true</HideOnlineAccountScreens>
            </OOBE>
        </component>
    </settings>
'''
                    autounattend_content += '</unattend>'
                    
                    # Write autounattend.xml to USB root
                    autounattend_path = os.path.join(f"{usb_letter}:", "autounattend.xml")
                    with open(autounattend_path, 'w', encoding='utf-8') as f:
                        f.write(autounattend_content)
                    
                    self.after(0, lambda: self.usb_progress.set(0.9))
                else:
                    self.after(0, lambda: self.usb_progress.set(0.9))
                
                # Unmount ISO
                unmount_cmd = f"Dismount-DiskImage -ImagePath '{iso_path}'"
                subprocess.run(["powershell", "-Command", unmount_cmd], capture_output=True, creationflags=SUBPROCESS_FLAGS)
                
                # Build success message
                bypass_msg = ""
                if any_bypass:
                    bypass_msg = "\n\n🛡️ Bypass aplicados:\n"
                    if bypass_options['tpm']: bypass_msg += "• Sin TPM 2.0\n"
                    if bypass_options['secureboot']: bypass_msg += "• Sin Secure Boot\n"
                    if bypass_options['ram']: bypass_msg += "• Sin RAM mínima\n"
                    if bypass_options['storage']: bypass_msg += "• Sin almacenamiento mínimo\n"
                    if bypass_options['cpu']: bypass_msg += "• Sin CPU soportada\n"
                    if bypass_options['msonline']: bypass_msg += "• Cuenta Local permitida\n"
                
                # Done!
                self.after(0, lambda: [
                    self.usb_status.configure(text="✅ ¡USB BOOTEABLE CREADO EXITOSAMENTE!", text_color="#4caf50"),
                    self.usb_progress.set(1),
                    self.usb_progress_lbl.configure(text="100%"),
                    messagebox.showinfo("Éxito", f"USB booteable creado en {usb_letter}:{bypass_msg}\n\nYa puedes reiniciar y bootear desde el USB.")
                ])

                
            except Exception as e:
                self.after(0, lambda: [
                    self.usb_status.configure(text=f"❌ Error: {str(e)[:50]}...", text_color="red"),
                    messagebox.showerror("Error", f"No se pudo crear el USB:\n{e}")
                ])
        
        threading.Thread(target=_write_worker, daemon=True).start()

    def _view_linux(self):
        # Header
        header = ctk.CTkFrame(self.main_area, fg_color="transparent")
        header.pack(fill="x", pady=(0, 10))
        ctk.CTkLabel(header, text="🐧 Asistente Linux Dual-Boot", font=(FONT_MAIN, 26, "bold"), text_color=THEME["text_h1"]).pack(side="left")
        
        # Main Scrollable Area
        self.linux_scroll = ctk.CTkScrollableFrame(self.main_area, fg_color="transparent")
        self.linux_scroll.pack(fill="both", expand=True)
        
        # Initialize step tracker
        self.linux_current_step = 0
        self.linux_steps_frames = []
        
        # Build all steps (hidden initially except first)
        self._build_step1()
        self._build_step2()
        self._build_step3()
        self._build_step4()
        
        # Show only first step
        self._show_linux_step(0)

    def _build_step1(self):
        """PASO 1: Selección de Distro y Tipo de Instalación"""
        frame = ctk.CTkFrame(self.linux_scroll, fg_color=THEME["card"], corner_radius=10)
        self.linux_steps_frames.append(frame)
        
        # Step Header
        self._step_header(frame, "1", "CONFIGURACIÓN BÁSICA", "Selecciona tu distribución y tipo de instalación")
        
        content = ctk.CTkFrame(frame, fg_color="transparent")
        content.pack(fill="x", padx=20, pady=15)
        
        # Distro Selection
        ctk.CTkLabel(content, text="🎯 Distribución Linux:", font=(FONT_MAIN, 13, "bold")).pack(anchor="w", pady=(0,5))
        
        self.distro_var = ctk.StringVar(value="Ubuntu")
        distros = ["Ubuntu", "Linux Mint", "Fedora", "Debian", "Arch Linux", "Pop!_OS"]
        
        distro_row = ctk.CTkFrame(content, fg_color="transparent")
        distro_row.pack(fill="x", pady=5)
        for d in distros:
            ctk.CTkRadioButton(distro_row, text=d, variable=self.distro_var, value=d, 
                               font=(FONT_MAIN, 11)).pack(side="left", padx=10)
        
        # Install Type
        ctk.CTkLabel(content, text="💿 Tipo de Instalación:", font=(FONT_MAIN, 13, "bold")).pack(anchor="w", pady=(15,5))
        
        self.install_type_var = ctk.StringVar(value="dual")
        
        types_frame = ctk.CTkFrame(content, fg_color="#1a1a1a", corner_radius=5)
        types_frame.pack(fill="x", pady=5)
        
        ctk.CTkRadioButton(types_frame, text="🪟🐧 Dual-Boot (junto a Windows, mismo disco)", 
                           variable=self.install_type_var, value="dual").pack(anchor="w", padx=15, pady=8)
        ctk.CTkRadioButton(types_frame, text="💽 Disco Separado (Linux en otro disco físico)", 
                           variable=self.install_type_var, value="separate").pack(anchor="w", padx=15, pady=8)
        ctk.CTkRadioButton(types_frame, text="🔄 Reemplazar Windows (borrar todo)", 
                           variable=self.install_type_var, value="replace").pack(anchor="w", padx=15, pady=8)
        
        # Next Button
        ctk.CTkButton(frame, text="SIGUIENTE →", fg_color=THEME["accent"], height=40, font=(FONT_MAIN, 14),
                      command=lambda: self._show_linux_step(1)).pack(pady=15)

    def _build_step2(self):
        """PASO 2: Análisis del Sistema"""
        frame = ctk.CTkFrame(self.linux_scroll, fg_color=THEME["card"], corner_radius=10)
        self.linux_steps_frames.append(frame)
        
        self._step_header(frame, "2", "ANÁLISIS DEL SISTEMA", "Detectamos automáticamente tu hardware")
        
        content = ctk.CTkFrame(frame, fg_color="transparent")
        content.pack(fill="x", padx=20, pady=15)
        
        # System Info Grid
        self.sysinfo_grid = ctk.CTkFrame(content, fg_color="#1a1a1a", corner_radius=5)
        self.sysinfo_grid.pack(fill="x", pady=10)
        
        # Placeholder - will be populated when step is shown
        self.sysinfo_label = ctk.CTkLabel(self.sysinfo_grid, text="Analizando sistema...", text_color="gray")
        self.sysinfo_label.pack(pady=20)
        
        # Buttons
        btn_row = ctk.CTkFrame(frame, fg_color="transparent")
        btn_row.pack(fill="x", padx=20, pady=15)
        
        ctk.CTkButton(btn_row, text="← ANTERIOR", fg_color="#37474f", width=120,
                      command=lambda: self._show_linux_step(0)).pack(side="left")
        ctk.CTkButton(btn_row, text="SIGUIENTE →", fg_color=THEME["accent"], width=120,
                      command=lambda: self._show_linux_step(2)).pack(side="right")

    def _build_step3(self):
        """PASO 3: Esquema de Particiones + Shrink"""
        frame = ctk.CTkFrame(self.linux_scroll, fg_color=THEME["card"], corner_radius=10)
        self.linux_steps_frames.append(frame)
        
        self._step_header(frame, "3", "PARTICIONADO", "Esquema recomendado y preparación del disco")
        
        content = ctk.CTkFrame(frame, fg_color="transparent")
        content.pack(fill="x", padx=20, pady=15)
        
        # Partition Scheme Table
        ctk.CTkLabel(content, text="📐 Esquema de Particiones Recomendado:", font=(FONT_MAIN, 13, "bold")).pack(anchor="w")
        
        self.scheme_table = ctk.CTkFrame(content, fg_color="#1a1a1a", corner_radius=5)
        self.scheme_table.pack(fill="x", pady=10)
        
        # Shrink Section
        ctk.CTkLabel(content, text="✂️ Reducir Partición Windows:", font=(FONT_MAIN, 13, "bold")).pack(anchor="w", pady=(15,5))
        
        shrink_row = ctk.CTkFrame(content, fg_color="#1a1a1a", corner_radius=5)
        shrink_row.pack(fill="x", pady=5)
        
        inner = ctk.CTkFrame(shrink_row, fg_color="transparent")
        inner.pack(fill="x", padx=15, pady=10)
        
        ctk.CTkLabel(inner, text="Partición:").pack(side="left")
        
        # Get partitions
        parts = ["C:"]
        try:
            for d in self.disks_cache:
                for p in self.sys_tool.get_partitions(d['index']):
                    if p.get('letter'):
                        parts.append(f"{p['letter']}:")
            parts = list(set(parts))
        except: pass
        
        self.shrink_part = ctk.CTkComboBox(inner, values=parts, width=100)
        self.shrink_part.pack(side="left", padx=10)
        
        ctk.CTkLabel(inner, text="Reducir:").pack(side="left", padx=(15,5))
        self.shrink_gb = ctk.CTkEntry(inner, width=60, placeholder_text="GB")
        self.shrink_gb.insert(0, "60")
        self.shrink_gb.pack(side="left")
        ctk.CTkLabel(inner, text="GB").pack(side="left", padx=5)
        
        ctk.CTkButton(inner, text="APLICAR SHRINK", fg_color="#388e3c", width=130,
                      command=self._do_shrink).pack(side="right")
        
        # Status
        self.shrink_status = ctk.CTkLabel(content, text="", text_color="gray")
        self.shrink_status.pack(anchor="w", pady=5)
        
        # Buttons
        btn_row = ctk.CTkFrame(frame, fg_color="transparent")
        btn_row.pack(fill="x", padx=20, pady=15)
        
        ctk.CTkButton(btn_row, text="← ANTERIOR", fg_color="#37474f", width=120,
                      command=lambda: self._show_linux_step(1)).pack(side="left")
        ctk.CTkButton(btn_row, text="SIGUIENTE →", fg_color=THEME["accent"], width=120,
                      command=lambda: self._show_linux_step(3)).pack(side="right")

    def _build_step4(self):
        """PASO 4: Instalación y Troubleshooting"""
        frame = ctk.CTkFrame(self.linux_scroll, fg_color=THEME["card"], corner_radius=10)
        self.linux_steps_frames.append(frame)
        
        self._step_header(frame, "4", "INSTALACIÓN Y SOLUCIÓN DE PROBLEMAS", "Guía final y troubleshooting de GRUB")
        
        content = ctk.CTkFrame(frame, fg_color="transparent")
        content.pack(fill="x", padx=20, pady=15)
        
        # Installation Guide
        ctk.CTkLabel(content, text="📝 Pasos para Instalar:", font=(FONT_MAIN, 13, "bold")).pack(anchor="w")
        
        guide_text = """
1. Descarga la ISO de tu distro (ver links en paso 1)
2. Crea USB booteable usando el módulo integrado 'USB BOOTEABLE' de esta app
   (Opcional: Si lo prefieres, puedes usar Rufus o Balena Etcher)
3. Reinicia el PC y presiona F12/F2/DEL para el Boot Menu
4. Selecciona el USB como dispositivo de arranque
5. En el instalador elige "Instalar junto a Windows"
6. Usa el espacio libre que creaste en el paso 3
7. ¡Listo! GRUB se instalará automáticamente
"""
        guide_box = ctk.CTkTextbox(content, height=160, font=(FONT_MAIN, 11), fg_color="#1a1a1a")
        guide_box.pack(fill="x", pady=10)
        guide_box.insert("end", guide_text)
        guide_box.configure(state="disabled")
        
        # Quick link to USB Creator
        ctk.CTkButton(content, text="🚀 IR AL CREADOR DE USB BOOTEABLE", fg_color="#d32f2f", 
                      command=lambda: self._nav("USB")).pack(pady=5)

        
        # GRUB Problems
        ctk.CTkLabel(content, text="🔧 Problemas Comunes de GRUB:", font=(FONT_MAIN, 13, "bold")).pack(anchor="w", pady=(15,5))
        
        problems = [
            ("Windows no aparece", "sudo update-grub && sudo os-prober && sudo update-grub"),
            ("PC inicia solo Windows", "Cambiar Boot Order en BIOS: poner 'ubuntu' primero"),
            ("Error 'grub rescue'", "Arrancar con USB Live y ejecutar: sudo grub-install /dev/sda"),
            ("Quitar GRUB", "USB Windows → Reparar → CMD: bootrec /fixmbr"),
        ]
        
        for prob, sol in problems:
            row = ctk.CTkFrame(content, fg_color="#263238", corner_radius=5)
            row.pack(fill="x", pady=3)
            ctk.CTkLabel(row, text=f"⚠️ {prob}", font=(FONT_MAIN, 11, "bold"), width=200, anchor="w").pack(side="left", padx=10, pady=8)
            ctk.CTkLabel(row, text=sol, font=("Consolas", 10), text_color="#4caf50").pack(side="left", padx=10)
        
        # Final Button
        ctk.CTkButton(frame, text="← VOLVER AL INICIO", fg_color="#37474f", height=40,
                      command=lambda: self._show_linux_step(0)).pack(pady=15)

    def _step_header(self, parent, num, title, desc):
        header = ctk.CTkFrame(parent, fg_color="#1a237e", corner_radius=10)
        header.pack(fill="x", padx=0, pady=0)
        
        inner = ctk.CTkFrame(header, fg_color="transparent")
        inner.pack(fill="x", padx=15, pady=12)
        
        # Badge
        badge = ctk.CTkFrame(inner, width=40, height=40, corner_radius=20, fg_color="#3f51b5")
        badge.pack(side="left")
        badge.pack_propagate(False)
        ctk.CTkLabel(badge, text=num, font=(FONT_MAIN, 18, "bold")).place(relx=0.5, rely=0.5, anchor="center")
        
        # Text
        txt = ctk.CTkFrame(inner, fg_color="transparent")
        txt.pack(side="left", padx=15)
        ctk.CTkLabel(txt, text=title, font=(FONT_MAIN, 16, "bold")).pack(anchor="w")
        ctk.CTkLabel(txt, text=desc, font=(FONT_MAIN, 11), text_color="#b0bec5").pack(anchor="w")

    def _show_linux_step(self, step_index):
        # Hide all
        for f in self.linux_steps_frames:
            f.pack_forget()
        
        # Show requested step
        self.linux_steps_frames[step_index].pack(fill="x", pady=10)
        self.linux_current_step = step_index
        
        # Trigger step-specific logic
        if step_index == 1:
            self._populate_sysinfo()
        elif step_index == 2:
            self._populate_scheme()

    def _populate_sysinfo(self):
        # Clear and populate system info
        for w in self.sysinfo_grid.winfo_children(): w.destroy()
        
        # Detect system
        import subprocess
        
        # RAM
        try:
            r = subprocess.run(["powershell", "-Command", 
                "(Get-CimInstance Win32_PhysicalMemory | Measure-Object -Property capacity -Sum).Sum / 1GB"],
                capture_output=True, text=True, timeout=10, creationflags=SUBPROCESS_FLAGS)
            ram_gb = int(float(r.stdout.strip()))
        except:
            ram_gb = 8
        
        swap_gb = min(ram_gb, 8)
        self.detected_ram = ram_gb
        self.detected_swap = swap_gb
        
        # Firmware
        try:
            r = subprocess.run(["powershell", "-Command", 
                "if (Test-Path 'HKLM:\\System\\CurrentControlSet\\Control\\SecureBoot\\State') {'UEFI'} else {'BIOS'}"],
                capture_output=True, text=True, timeout=5, creationflags=SUBPROCESS_FLAGS)
            firmware = r.stdout.strip() or "UEFI"
        except:
            firmware = "Desconocido"
        
        # Secure Boot
        try:
            r = subprocess.run(["powershell", "-Command", "Confirm-SecureBootUEFI"], capture_output=True, text=True, timeout=5, creationflags=SUBPROCESS_FLAGS)
            if "True" in r.stdout: secboot = "✅ Activado"
            elif "False" in r.stdout: secboot = "❌ Desactivado"
            else: secboot = "N/A"
        except:
            secboot = "N/A"
        
        # Display
        info_items = [
            ("RAM Detectada", f"{ram_gb} GB"),
            ("SWAP Recomendado", f"{swap_gb} GB (máximo 8 GB)"),
            ("Firmware", firmware),
            ("Secure Boot", secboot),
            ("Distro Seleccionada", self.distro_var.get()),
            ("Tipo Instalación", self.install_type_var.get().replace("dual", "Dual-Boot").replace("separate", "Disco Separado").replace("replace", "Reemplazar")),
        ]
        
        for label, value in info_items:
            row = ctk.CTkFrame(self.sysinfo_grid, fg_color="transparent")
            row.pack(fill="x", padx=15, pady=4)
            ctk.CTkLabel(row, text=f"{label}:", font=(FONT_MAIN, 12), text_color="gray", width=180, anchor="w").pack(side="left")
            ctk.CTkLabel(row, text=value, font=(FONT_MAIN, 12, "bold")).pack(side="left")

    def _populate_scheme(self):
        # Clear and generate partition scheme
        for w in self.scheme_table.winfo_children(): w.destroy()
        
        install_type = self.install_type_var.get()
        swap_gb = getattr(self, 'detected_swap', 4)
        
        # Header
        h = ctk.CTkFrame(self.scheme_table, fg_color="#37474f")
        h.pack(fill="x")
        for col in ["Partición", "Tamaño", "Formato", "Montaje"]:
            ctk.CTkLabel(h, text=col, font=(FONT_MAIN, 11, "bold"), width=110).pack(side="left", padx=8, pady=6)
        
        # Scheme based on type
        if install_type == "dual":
            scheme = [
                ("EFI (existente)", "100 MB", "FAT32", "/boot/efi"),
                ("Linux Root", "50-80 GB", "ext4", "/"),
                ("SWAP", f"{swap_gb} GB", "swap", "[swap]"),
                ("Home (opc)", "Resto", "ext4", "/home"),
            ]
        elif install_type == "separate":
            scheme = [
                ("EFI", "512 MB", "FAT32", "/boot/efi"),
                ("Boot", "1 GB", "ext4", "/boot"),
                ("Root", "50 GB", "ext4", "/"),
                ("SWAP", f"{swap_gb} GB", "swap", "[swap]"),
                ("Home", "Resto", "ext4", "/home"),
            ]
        else:
            scheme = [
                ("EFI", "512 MB", "FAT32", "/boot/efi"),
                ("Root", "Todo", "ext4", "/"),
                ("SWAP", f"{swap_gb} GB", "swap", "[swap]"),
            ]
        
        for i, (name, size, fmt, mount) in enumerate(scheme):
            color = "#2b2b2b" if i % 2 == 0 else "#1f1f1f"
            row = ctk.CTkFrame(self.scheme_table, fg_color=color)
            row.pack(fill="x")
            ctk.CTkLabel(row, text=name, font=(FONT_MAIN, 11), width=110).pack(side="left", padx=8, pady=5)
            ctk.CTkLabel(row, text=size, font=(FONT_MAIN, 11), width=110).pack(side="left", padx=8, pady=5)
            ctk.CTkLabel(row, text=fmt, font=(FONT_MONO, 11), width=110).pack(side="left", padx=8, pady=5)
            ctk.CTkLabel(row, text=mount, font=(FONT_MONO, 11), width=110).pack(side="left", padx=8, pady=5)

    def _do_shrink(self):
        letter = self.shrink_part.get().replace(":", "")
        try:
            gb = int(self.shrink_gb.get())
        except:
            self.shrink_status.configure(text="❌ Ingresa un número válido", text_color="red")
            return
        
        if not messagebox.askyesno("Confirmar", f"¿Reducir {letter}: en {gb} GB?\n\nAsegúrate de tener backup."):
            return
        
        self.shrink_status.configure(text="⏳ Reduciendo partición...", text_color="yellow")
        
        def _work():
            ok, err = self.sys_tool.shrink_partition(letter, gb * (1024**3))
            if ok:
                self.after(0, lambda: [
                    self.shrink_status.configure(text=f"✅ ¡Listo! Se liberaron {gb} GB", text_color="green"),
                    messagebox.showinfo("Éxito", f"Partición reducida. Ahora tienes {gb} GB libres para Linux.")
                ])
            else:
                self.after(0, lambda: self.shrink_status.configure(text=f"❌ Error: {err}", text_color="red"))
            self._refresh_data()
        
        threading.Thread(target=_work, daemon=True).start()

# Register custom file-header validators on the App class.
# These structurally parse the file's own header bytes to (a) reject random sync-byte
# coincidences for short signatures like 'BM' / 'MZ' and (b) extract the precise file
# size encoded inside the format itself.
DiskManagerApp._CUSTOM_VALIDATORS = {
    'bmp':  DiskManagerApp._validate_bmp,
    'pe':   DiskManagerApp._validate_pe,
    'gzip': DiskManagerApp._validate_gzip,
    'ico':  DiskManagerApp._validate_ico,
    'midi': DiskManagerApp._validate_midi,
    'ape':  DiskManagerApp._validate_ape,
}

# ========================================================
# CLASE FORENSE DEDICADA (PARETO: 80% Valor en este Módulo)
# ========================================================
class ForensicHexWindow(ctk.CTkToplevel):
    def __init__(self, parent, disk_info, sys_tool):
        super().__init__(parent)
        self.d = disk_info
        self.sys_tool = sys_tool
        self.current_sector = 0
        self.sector_data = b""
        
        self.title(f"FORENSIC ANALYZER | Disco {self.d['index']} ({self.d['model']})")
        self.geometry("1100x700")
        self.configure(fg_color="#0d0d0d")
        
        # --- TOOLBAR (Top) ---
        tools = ctk.CTkFrame(self, fg_color="#1a1a1a", height=50)
        tools.pack(fill="x", side="top")
        
        ctk.CTkLabel(tools, text="SECTOR (LBA):", font=("Segoe UI", 12, "bold")).pack(side="left", padx=(15, 5))
        
        self.ent_lba = ctk.CTkEntry(tools, width=100, font=("Consolas", 14), border_color="#333")
        self.ent_lba.pack(side="left")
        self.ent_lba.bind("<Return>", lambda e: self._jump_lba())
        
        self._btn(tools, "GO", self._jump_lba, "#283593")
        self._btn(tools, "< PREV", lambda: self._nav(-1))
        self._btn(tools, "NEXT >", lambda: self._nav(1))
        self._btn(tools, "MBR (0)", lambda: self._load_sector(0), "#424242")
        self._btn(tools, "GPT (1)", lambda: self._load_sector(1), "#424242")
        
        # --- SPLIT VIEW (Main) ---
        container = ctk.CTkFrame(self, fg_color="transparent")
        container.pack(fill="both", expand=True, padx=10, pady=10)
        
        # VISTA HEX (Izquierda)
        self.hex_text = ctk.CTkTextbox(container, font=("Consolas", 13), fg_color="#000000", text_color="#00ff00", width=700)
        self.hex_text.pack(side="left", fill="both", expand=True)
        
        # DECODIFICADOR (Derecha)
        self.decoder_frame = ctk.CTkScrollableFrame(container, width=350, fg_color="#141414", label_text="STRUCTURE DECODER", label_font=("Segoe UI", 12, "bold"))
        self.decoder_frame.pack(side="right", fill="both", padx=(10, 0))
        
        # Cargar Sector 0 Inicial
        self._load_sector(0)

    def _btn(self, p, t, c, col="#1e1e1e"):
        ctk.CTkButton(p, text=t, command=c, width=60, fg_color=col, hover_color="#555").pack(side="left", padx=2)

    def _nav(self, direction):
        self._load_sector(self.current_sector + direction)

    def _jump_lba(self):
        try: self._load_sector(int(self.ent_lba.get()))
        except: pass

    def _load_sector(self, lba):
        if lba < 0: lba = 0
        self.current_sector = lba
        self.ent_lba.delete(0, "end"); self.ent_lba.insert(0, str(lba))
        
        def _bg():
            data = self.sys_tool.read_disk_bytes(self.d['index'], 512, lba * 512)
            self.after(0, lambda: self._render(data))
        threading.Thread(target=_bg, daemon=True).start()

    def _render(self, data):
        self.sector_data = data
        self.hex_text.delete("1.0", "end")
        
        if not data:
            self.hex_text.insert("end", "ERROR: UNREADABLE SECTOR")
            return

        # 1. Render HEX View
        lines = []
        lines.append(f"OFFSET(h) | 00 01 02 03 04 05 06 07 08 09 0A 0B 0C 0D 0E 0F | ASCII")
        lines.append("-" * 78)
        
        for i in range(0, len(data), 16):
            chunk = data[i:i+16]
            hex_s = " ".join(f"{b:02X}" for b in chunk)
            asc_s = "".join((chr(b) if 32 <= b < 127 else ".") for b in chunk)
            lines.append(f"{i:08X}  | {hex_s:<47} | {asc_s}")
            
        self.hex_text.insert("end", "\n".join(lines))
        
        # 2. Render Decoder (AI Logic)
        self._analyze_structure(data)

    def _analyze_structure(self, data):
        # Limpiar Panel Derecho
        for w in self.decoder_frame.winfo_children(): w.destroy()
        
        # Analisis Contextual
        self._add_info("CONTEXTO LBA", str(self.current_sector))
        
        # MBR ANALYSIS (Sector 0)
        if self.current_sector == 0:
            sig = data[510:512]
            valid = sig == b'\x55\xaa'
            color = "#00e676" if valid else "#ff1744"
            self._add_info("BOOT SIGNATURE", f"0x55AA ({'VALID' if valid else 'INVALID'})", color)
            
            # Partition Table (New Pareto Value: Decode Table)
            self._add_separator("TABLA DE PARTICIONES (MBR)")
            for i in range(4):
                offset = 446 + (i * 16)
                entry = data[offset:offset+16]
                p_type = entry[4]
                if p_type == 0: continue # Vacia
                
                # Decode
                status = "Bootable" if entry[0] == 0x80 else "Inactive"
                start_lba = int.from_bytes(entry[8:12], 'little')
                size_sec = int.from_bytes(entry[12:16], 'little')
                size_gb = (size_sec * 512) / (1024**3)
                
                type_name = f"0x{p_type:02X}"
                if p_type == 0x07: type_name = "NTFS/exFAT"
                if p_type == 0xEE: type_name = "GPT PROTECTIVE"
                
                card = ctk.CTkFrame(self.decoder_frame, fg_color="#212121")
                card.pack(fill="x", pady=2)
                ctk.CTkLabel(card, text=f"PART #{i+1} ({type_name})", font=("Consolas", 11, "bold"), text_color="#4fc3f7").pack(anchor="w", padx=5)
                ctk.CTkLabel(card, text=f"Start: {start_lba}", font=("Consolas", 10)).pack(anchor="w", padx=5)
                ctk.CTkLabel(card, text=f"Size:  {size_gb:.2f} GB", font=("Consolas", 10)).pack(anchor="w", padx=5)

        # GPT HEADER (Sector 1)
        elif self.current_sector == 1:
            signature = data[0:8]
            if signature == b'EFI PART':
                self._add_info("GPT HEADER", "DETECTADO", "#00e676")
                rev = int.from_bytes(data[8:12], 'little')
                self._add_info("Revisión", f"v{rev >> 16}.{rev & 0xFFFF}")
                header_size = int.from_bytes(data[12:16], 'little')
                self._add_info("Header Size", str(header_size))
            else:
                self._add_info("GPT HEADER", "NO ENCONTRADO", "gray")

        # RAW DATA INTERPRETER (First 8 bytes)
        self._add_separator("INTERPRETE (Primeros bytes)")
        val_int32 = int.from_bytes(data[0:4], 'little')
        val_int64 = int.from_bytes(data[0:8], 'little')
        self._add_info("Int32 (LE)", str(val_int32))
        self._add_info("Int64 (LE)", str(val_int64))


    def _add_info(self, lbl, val, col="#e0e0e0"):
        f = ctk.CTkFrame(self.decoder_frame, fg_color="transparent")
        f.pack(fill="x", pady=2)
        ctk.CTkLabel(f, text=lbl, font=("Segoe UI", 10, "bold"), text_color="gray", width=100, anchor="w").pack(side="left")
        ctk.CTkLabel(f, text=val, font=("Consolas", 11), text_color=col, anchor="w").pack(side="left")

    def _add_separator(self, txt):
        ctk.CTkLabel(self.decoder_frame, text=txt, font=("Segoe UI", 10, "bold"), text_color="#333").pack(anchor="w", pady=(10,2))

if __name__ == "__main__":
    # Phase-1 entry point. The new Material 3 shell (GRKApp) is the default;
    # pass --classic to launch the legacy DiskManagerApp window while the
    # remaining migration phases land. Only one ctk.CTk root can exist per
    # process, so the choice is made here.
    if "--classic" in sys.argv:
        app = DiskManagerApp()
    else:
        try:
            from app_v2 import GRKApp
            app = GRKApp()
        except Exception as _e:
            # If the new shell fails to import (unexpected), fall back so the
            # user is never left without a UI.
            print(f"[GRK] No se pudo cargar el nuevo shell ({_e!r}); cargando vista clásica.")
            app = DiskManagerApp()
    app.mainloop()
