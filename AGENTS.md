# AGENTS.md — Reglas del Repositorio `svFabio/alter-trad`

Guía operativa obligatoria para cualquier agente o colaborador que trabaje en este repositorio.

## 1. Reglas No Negociables

1. **Regla de Oro del Tiempo (`ts` vs `available_at`)**: Todo dato alternativo debe registrar `ts` (cuándo ocurrió el hecho) y `available_at` (cuándo pudo conocerse realmente). Está prohibido usar un dato antes de su `available_at` o con `available_at < ts`. Ante duda, asumir la hora más tardía.
2. **Solo Dry-Run**: Ningún script, agente ni configuración opera con dinero real ni habilita rutas hacia producción real (`dry_run: true` obligatorio, verificado por `dryrun_guard.py`).
3. **Sin Claves en el Código**: Credenciales exclusivamente en `.env` (ignorado en `.gitignore`). Nunca imprimir ni pegar claves o tokens en código, logs, issues, PRs o reportes.
4. **Validar Out-of-Sample (70/30)**: Las hipótesis y variables se diseñan con el 70% inicial de los datos y se evalúan en el 30% final sin tocar. Si no funciona en el 30% nuevo, se descarta.
5. **Una Variable a la Vez**: Toda prueba en `research/` debe contar con hipótesis escrita previa antes de medir resultados.
6. **Costos Incluidos**: Todo backtest y evaluación estadística incluye comisiones y deslizamiento realistas.
7. **Honestidad Técnica**: Lo que requiere internet o credenciales externas y no pudo probarse contra el servicio real se reporta explícitamente como **sin probar**.
8. **Solo Repositorios Oficiales**: Freqtrade proviene exclusivamente de `freqtrade/freqtrade`.
9. **Sin Apalancamiento**: Operación spot limitada a `1x` (`trading_mode: "spot"`).
10. **LLM y Sesgo de Futuro**: Prohibido usar un LLM para puntuar textos históricos en backtest. Para histórico se usa tono de GDELT; los modelos de sentimiento propios se aplican únicamente hacia adelante con `captured_at` real.

## 2. Arquitectura y Límites Modulares

- `store.py`: Almacén SQLite temporal con validación estricta UTC (`available_at_us >= ts_us`).
- `collectors/`: Recolectores independientes (Fear & Greed, Bybit funding, GDELT, Reddit).
- `features/`: Transformaciones puras de variables temporales y alternativas.
- `research/`: Banco de pruebas walk-forward, cálculo estadístico, scorer hacia adelante y registro de hipótesis (`research/log/`).
- `user_data/strategies/`: Estrategias de Freqtrade que consumen únicamente variables validadas.
- `config/config_bybit_dryrun.json`, `env_loader.py`, `dryrun_guard.py`, `scripts/check_secrets.py`: Capa de seguridad y configuración.

## 3. Flujo de Git, Ramas y Commits

- **Aislamiento**: Una tarea = un issue = una rama (`<N>-<id>-<slug>`) = un worktree (`../wt-<ID>`) = un PR hacia `main`.
- **Commits**: Formato convencional `<tipo>(<ID>): <mensaje>` (ej. `fix(B-01): enforce next-day available_at in fear and greed collector`). Prohibido incluir atribución de IA o `Co-Authored-By`.
- **Pull Requests**: Incluir `Closes #<N>`, evidencia exacta de comandos y nivel de riesgo/QA. Merge únicamente vía `--squash --delete-branch` tras QA OK.

## 4. Comandos de Verificación

```bash
.venv/bin/ruff check .
.venv/bin/mypy collectors features research store.py env_loader.py dryrun_guard.py scripts/check_secrets.py
.venv/bin/python scripts/check_secrets.py
.venv/bin/pytest -q tests/test_environment.py tests/test_secrets.py tests/test_dryrun_guard.py tests/test_store.py
```
