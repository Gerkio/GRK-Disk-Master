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

> Las versiones están fijadas en `requirements.txt` para builds reproducibles.
> Para desarrollar (tests + linters) instala también `requirements-dev.txt`
> (ver [Desarrollo y calidad](#desarrollo-y-calidad)).

## Uso

**Lanzador (recomendado) — eleva permisos automáticamente:**

```bat
run_as_admin.bat            # modo normal
run_as_admin.bat /debug     # con salida de consola
run_as_admin.bat /clean     # limpia caché y logs antes de iniciar
```

**Directamente con Python:**

```powershell
python main.py              # inicia la app
python main.py --version    # muestra la versión y sale
```

## Compilar ejecutable

```powershell
pyinstaller GRK_Disk_Master.spec --clean --noconfirm
```

Genera `dist/GRK_Disk_Master.exe` con elevación UAC, sin ventana de consola y todas las dependencias empaquetadas.

## Desarrollo y calidad

Instala las herramientas de desarrollo y ejecuta la batería de comprobaciones:

```powershell
# Dependencias de desarrollo (incluye runtime)
.venv\Scripts\python.exe -m pip install -r requirements-dev.txt

# Linter (ruff)
.venv\Scripts\python.exe -m ruff check .

# Type checking (mypy, sobre los módulos core)
.venv\Scripts\python.exe -m mypy

# Tests (pytest)
.venv\Scripts\python.exe -m pytest
```

Las tres comprobaciones se ejecutan automáticamente en cada push y pull request
mediante GitHub Actions (`.github/workflows/ci.yml`), sobre Python 3.10 y 3.12.
La configuración de las herramientas vive en `pyproject.toml`.

Los tests cubren el motor de carving (firmas, índice de escaneo, matching,
sizing), la persistencia de checkpoints, los lectores de disco y los helpers de
formato. Los módulos UI heredados aplican por ahora solo las reglas de detección
de bugs del linter; el resto se irá endureciendo según se refactoricen.

## Arquitectura

La lógica del núcleo (`core/`) es **pura y sin GUI** — testeable sin tkinter ni
disco real. Las vistas orquestan y delegan en el núcleo. Regla de capas y guía
de contribución en [CONTRIBUTING.md](CONTRIBUTING.md).

```mermaid
flowchart TD
    main["main.py — lanzador"] --> app["app_v2 · Shell Material 3"]
    app --> views["Vistas: disks / forensics / usb / linux"]
    app --> ops["OperationManager · bus de eventos"]
    views --> FE["forensic_engine · fachada + scan async"]
    views --> sys["core.sys_tools · backend de disco"]
    FE --> CE["core.carving_engine · motor puro"]
    FE --> AR["async_reader · OVERLAPPED I/O"]
    views --> helpers["core: format · errors · results · preview · i18n · ntfs"]

    subgraph nucleo ["core/ — puro · testeado · sin GUI"]
        CE
        helpers
        sys
    end
```

## Estructura del proyecto

```
├── main.py               # Entrada principal, UI legacy (DiskManagerApp)
├── app_v2.py             # Shell v2: layout, settings, event bus
├── forensic_engine.py    # Fachada del motor + escaneo async (run_parallel_scan_v2)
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
│   ├── sys_tools.py      # Utilidades de sistema (elevación, rutas)
│   ├── carving_engine.py # Motor de carving puro (firmas, walkers, escaneo)
│   ├── ntfs.py           # Parser de registros MFT de NTFS (recuperación por FS)
│   ├── results.py        # Filtro de resultados de carving
│   ├── preview.py        # Builders de previsualización (hex/texto)
│   ├── format.py         # Helpers de formato (tamaños, duración, progreso)
│   ├── errors.py         # Mensajes de error accionables
│   ├── i18n.py           # Internacionalización (ES/EN)
│   └── locales/          # Catálogos de traducción (es.json, en.json)
├── tests/                # Suite de pytest (carving, checkpoints, I/O, formato)
├── bench/                # Bancos de rendimiento (carving hot-path)
├── pyproject.toml        # Metadata + config de ruff / mypy / pytest
├── requirements.txt      # Dependencias runtime (fijadas)
├── requirements-dev.txt  # Herramientas de desarrollo (pytest, ruff, mypy)
├── .github/workflows/    # CI (lint + type check + tests + build)
├── installer.iss         # Instalador Inno Setup
├── CHANGELOG.md          # Historial de cambios
├── CONTRIBUTING.md       # Guía de contribución
└── GRK_Disk_Master.spec  # Configuración de PyInstaller
```

## Configuración

La app guarda preferencias en `%APPDATA%\GRKDataRecovery\settings.json` (tema, modo, estado del sidebar).

Los logs de error se guardan en `logs/` (excluido del repositorio).

## Requisitos

- Windows 10 / 11
- Python 3.10+
- Ejecutar como Administrador
