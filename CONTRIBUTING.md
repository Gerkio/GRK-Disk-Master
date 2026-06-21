# Guía de contribución

Gracias por contribuir a **GRK Disk Master Pro**. Esta guía resume el flujo de
trabajo, la arquitectura y las convenciones del proyecto.

## Puesta en marcha

```powershell
py -3 -m venv .venv
.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
```

## Comprobaciones (deben pasar antes de un PR)

```powershell
.venv\Scripts\python.exe -m ruff check .     # lint
.venv\Scripts\python.exe -m mypy             # type-check (módulos core)
.venv\Scripts\python.exe -m pytest           # tests
```

Las tres se ejecutan en CI (GitHub Actions) sobre Python 3.10 y 3.12. La
configuración vive en `pyproject.toml`.

## Arquitectura y regla de capas

```
core/   →  Lógica PURA, sin GUI (carving, NTFS, formato, errores, filtros, i18n).
           Todo lo de aquí debe ser testeable sin tkinter ni disco real.
*_view  →  Vistas de la GUI (CustomTkinter). Orquestan; delegan la lógica a core/.
app_v2  →  Shell: layout, settings, OperationManager (bus de eventos), dock.
main.py →  Lanzador mínimo del shell v2.
```

**Regla de oro:** la lógica nueva va en `core/` con tests. Las vistas solo
construyen widgets y llaman a `core/`. Esto mantiene el motor importable y
verificable sin display (clave: el entorno de CI no tiene GUI).

Diagrama completo: ver la sección *Arquitectura* en [README.md](README.md).

## Convenciones

- **Estilo**: lo aplica `ruff` (config en `pyproject.toml`). El código nuevo se
  somete al conjunto completo de reglas; los módulos UI heredados tienen
  excepciones documentadas que se retiran a medida que se limpian.
- **Tipado**: `mypy` cubre los módulos `core/` puros. Añade los nuevos a la
  lista `files` de `[tool.mypy]`.
- **Tests**: todo `core/` nuevo necesita tests en `tests/`. Para lógica que
  parsea bytes (firmas, NTFS) construye datos sintéticos en el test.

### Añadir una firma de carving

1. Añade la entrada a `FILE_SIGNATURES` en `core/carving_engine.py`. Si el
   formato es corto/común, marca `requires_validation` y escribe un validador
   estructural (mira `_validate_elf`/`_validate_tiff`).
2. Registra el validador en `_CUSTOM_VALIDATORS`.
3. Añade tests en `tests/test_carving.py` (firma reconocida + validador acepta/
   rechaza + integración con `classify_recovered`).

### Internacionalización (i18n)

El proyecto usa un modelo estilo *gettext*: **la cadena en español es su propio
identificador**. Para hacer traducible un texto de la UI:

1. Envuélvelo: `i18n.t("Mi texto")` (import: `from core import i18n`).
2. Añade su traducción a `core/locales/en.json` (`"Mi texto": "My text"`).

Lo no traducido degrada con elegancia al español, así que se puede migrar de
forma incremental sin romper nada. El idioma se aplica al reiniciar (los widgets
capturan su texto al construirse).

## Commits

- Mensajes claros e imperativos. Agrupa por intención.
- No hagas commit de `dist/`, `build/`, `.venv/` ni `logs/` (ya en `.gitignore`).
