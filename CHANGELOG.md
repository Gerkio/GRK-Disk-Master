# Changelog

Todas las novedades relevantes de este proyecto se documentan aquí.
El formato sigue [Keep a Changelog](https://keepachangelog.com/es/1.1.0/) y el
proyecto usa [Versionado Semántico](https://semver.org/lang/es/).

## [Unreleased]

Refactor y endurecimiento integral (Sprints 1–6). Núcleo desacoplado de la GUI,
con tests y CI.

### Added
- **Tooling & CI**: `pyproject.toml` (ruff + mypy + pytest), `requirements.txt`
  y `requirements-dev.txt` con versiones fijadas, y CI en GitHub Actions
  (lint + type-check + tests en Python 3.10 y 3.12, build en tags).
- **Suite de tests** (`tests/`): >190 tests sobre el motor de carving,
  persistencia de checkpoints, lectores de disco, formato, errores, filtros,
  preview, i18n y el parser NTFS.
- **`core/carving_engine.py`**: motor de carving puro (sin GUI), extraído de
  `main.py` — fuente única de verdad para `forensic_engine` y la UI.
- **Firmas de carving** nuevas: TIFF/RAW (CR2/NEF/ARW/DNG), PSD, ELF, PST/OST y
  fotos modernas vía ftyp (HEIC/HEIF, AVIF, CR3, M4V), con validadores
  estructurales que reducen falsos positivos.
- **`core/ntfs.py`**: parser de registros MFT de NTFS (fixup, atributos,
  data runs) — base para recuperación por sistema de archivos con nombres y
  fechas originales.
- **`core/format.py`**, **`core/errors.py`**, **`core/results.py`**,
  **`core/preview.py`**: helpers puros (formato, errores accionables, filtros de
  resultados, previsualización hex/texto).
- **`core/i18n.py`** + catálogos ES/EN y selector de idioma (estilo gettext).
- **UX**: errores accionables (qué pasó + qué hacer), progreso/ETA enriquecido
  en el dock, confirmación con frase tipeada para "Inicializar disco", y
  cambio de tema en vivo (`ThemeManager`).
- **Distribución**: `installer.iss` (Inno Setup), `CHANGELOG.md`,
  `CONTRIBUTING.md`, diagrama de arquitectura y `bench/` (banco de rendimiento).

### Changed
- `forensic_engine.py` ya no importa `main` (ni arrastra customtkinter): el
  motor es importable y testeable sin la GUI.
- Helpers `fmt_size`/`fmt_duration` deduplicados (6 copias → `core.format`).
- `DiskSystem.format_size` delega en `core.format`.
- Profundidad de cola de I/O del lector asíncrono ajustada para saturar
  SSD/NVMe (con tope de RAM); banco de medición en `bench/`.
- `.spec`: excludes de módulos de test para reducir el binario; catálogos i18n
  empaquetados.

### Removed
- **UI clásica legacy v1** (`DiskManagerApp`, `ForensicHexWindow`) y el flag
  `--classic`. `main.py` es ahora un lanzador mínimo del shell v2. (~3.000
  líneas eliminadas.)

### Fixed
- 14 `NameError` latentes en rutas de error: lambdas diferidas que referenciaban
  la variable `e` de `except` tras su borrado (`lambda e=e:`).
- Bug de preferencia de nombre en NTFS: se prioriza el nombre largo Win32 sobre
  el alias 8.3 DOS.

[Unreleased]: https://github.com/Gerkio/GRKDataRecovery/compare/v1.0.0...HEAD
