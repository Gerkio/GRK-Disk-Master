# GRK Disk Master

Herramienta profesional de recuperación forense de datos para Windows. Escanea discos, unidades USB y particiones Linux para recuperar archivos borrados mediante carving de firmas, con una interfaz moderna de tema oscuro.

Requiere **privilegios de administrador** para acceder a los discos a nivel de sectores.

---

## Características

- **Escáner forense** — recuperación de archivos por firma (audio, video, documentos, imágenes)
- **Validación de audio** — análisis de cabeceras MP3, FLAC, OGG, MP4/ADTS
- **I/O asíncrono** — lectura con Win32 OVERLAPPED de 4 hilos paralelos (~2× throughput vs. síncrono)
- **Gestión de discos** — visualización de particiones, capacidad y operaciones de clonado
- **Soporte USB** — detección y operaciones sobre dispositivos USB
- **Soporte Linux** — detección y análisis de particiones Linux desde Windows
- **Checkpoint de escaneo** — reanuda escaneos interrumpidos desde el último punto guardado
- **Modo Avanzado / Principiante** — UI adaptable según el nivel del usuario
- **Tema Obsidian Glass** — UI oscura con diseño modular y barra de actividad

## Stack técnico

| Componente | Tecnología |
|---|---|
| UI | CustomTkinter |
| Sistema | psutil, WMI, pywin32 (Win32 API) |
| Imágenes | Pillow |
| Compilación | PyInstaller |
| Python | 3.x |
| OS | Windows 10 / 11 |

## Instalación

```powershell
# Crear entorno virtual
py -3 -m venv .venv

# Instalar dependencias
.venv\Scripts\python.exe -m pip install -r requirements.txt
```

## Uso

**Lanzador (recomendado) — eleva permisos automáticamente:**

```bat
run_as_admin.bat            # modo normal
run_as_admin.bat /debug     # con salida de consola
run_as_admin.bat /clean     # limpia caché y logs antes de iniciar
run_as_admin.bat --classic  # UI legacy (v1)
```

**Directamente con Python:**

```powershell
python main.py              # shell v2 (por defecto)
python main.py --classic    # UI v1 legacy
```

## Compilar ejecutable

```powershell
pyinstaller GRK_Disk_Master.spec --clean --noconfirm
```

Genera `dist/GRK_Disk_Master.exe` con elevación UAC, sin ventana de consola y todas las dependencias empaquetadas.

## Estructura del proyecto

```
├── main.py               # Entrada principal, UI legacy (DiskManagerApp)
├── app_v2.py             # Shell v2: layout, settings, event bus
├── forensic_engine.py    # Motor de carving y firmas de archivo
├── async_reader.py       # Lectura asíncrona OVERLAPPED Win32
├── scan_state.py         # Persistencia de checkpoint de escaneo
├── disk_ops.py           # Operaciones de disco (clonado, lectura de sectores)
├── disks_view.py         # Vista de discos y particiones
├── forensics_view.py     # Vista del escáner forense
├── usb_view.py           # Vista de dispositivos USB
├── linux_view.py         # Vista de particiones Linux
├── stepper.py            # Componente wizard de pasos
├── theme.py              # Tokens de tema (colores, tipografía, espaciado)
├── palette.py            # Paleta de colores base
├── toasts.py             # Notificaciones toast
├── core/
│   └── sys_tools.py      # Utilidades de sistema (elevación, rutas)
├── requirements.txt
└── GRK_Disk_Master.spec  # Configuración de PyInstaller
```

## Configuración

La app guarda preferencias en `%APPDATA%\GRKDataRecovery\settings.json` (tema, modo, estado del sidebar).

Los logs de error se guardan en `logs/` (excluido del repositorio).

## Requisitos

- Windows 10 / 11
- Python 3.10+
- Ejecutar como Administrador
