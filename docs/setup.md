# Guía de Instalación Reproducible (`alter-trad`)

Esta guía cubre la puesta en marcha reproducible del entorno de **alter-trad** sobre **Python 3.12+** con dependencias fijadas en `requirements.txt` (base Freqtrade `2026.11`).

## Requisitos previos

- **Python**: `3.12` o superior (`pyproject.toml` exige `>=3.12`; entorno verificado en `3.12.16`).
- **Git** y gestor **`uv`** (recomendado) o Docker.
- **TA-Lib**: incluido en los wheels de `requirements.txt` (`ta-lib==0.8.3`) para Linux x86_64; si se compila desde fuente, instalar `libta-lib` del sistema primero.

## Opción 1: Instalación local reproducible con `uv` (Recomendada)

1. Crear el entorno virtual con Python 3.12 e instalar las dependencias fijadas:
   ```bash
   uv venv --python 3.12 .venv
   uv pip install --python .venv/bin/python -e . --no-deps
   uv pip install --python .venv/bin/python -r requirements.txt
   ```
2. Instalar herramientas de calidad y pruebas (opcional para desarrollo):
   ```bash
   uv pip install --python .venv/bin/python pytest==9.2.0 pytest-asyncio==1.5.0 pytest-mock==3.17.0 pytest-xdist==3.9.0 ruff==0.17.8 mypy==2.5.0
   ```
3. Preparar variables de entorno locales sin versionar secretos:
   ```bash
   cp .env.example .env
   ```

## Opción 2: Ejecución con Docker

1. Construir la imagen local a partir del `Dockerfile` oficial incluido en el repositorio:
   ```bash
   docker compose build
   ```
2. Verificar la versión del motor dentro del contenedor:
   ```bash
   docker compose run --rm freqtrade --version
   ```

## Verificación de instalación

Ejecutar los siguientes comandos y confirmar salida limpia antes de desarrollar o correr recolectores:

```bash
.venv/bin/freqtrade --version
.venv/bin/python scripts/check_secrets.py
.venv/bin/ruff check .
.venv/bin/mypy collectors features research store.py env_loader.py dryrun_guard.py scripts/check_secrets.py
.venv/bin/pytest -q tests/test_environment.py tests/test_secrets.py tests/test_dryrun_guard.py tests/test_store.py
```

Resultado esperado: `freqtrade 2026.11`, cero hallazgos en `check_secrets.py`, `ruff` y `mypy` sin errores, y toda la suite de pruebas en verde.
