# Contexto y Objetivos del Proyecto (`alter-trad`)

Este documento centraliza el objetivo, las decisiones de arquitectura, las reglas no negociables y el estado operativo de **alter-trad** (*Ecosistema de trading con variables alternativas*). Está diseñado para que cualquier nueva sesión o colaborador pueda retomar el trabajo en `/home/svfabio/Projects/10-altertrad` sin perder el contexto acumulado.

## Camino rápido para retomar

1. Abrir la sesión directamente en `/home/svfabio/Projects/10-altertrad` y leer este archivo junto con `transcripcion-reunion.md` y `.scrum/STATE.md`.
2. Verificar el estado real en GitHub antes de delegar o codificar:
   ```bash
   git status -sb
   gh issue list --repo svFabio/alter-trad --state open
   gh pr list --repo svFabio/alter-trad --state open
   gh project item-list 13 --owner svFabio --format json --limit 50
   ```
3. Tomar las tareas bloqueantes en `Ready` (`A-01`, `A-02`, `A-03`, `B-03`) creando una rama y un worktree aislado por cada issue.

## Objetivo y arquitectura

Construir sobre Freqtrade un ecosistema en Python (3.12+) para investigar y operar criptomonedas usando **variables alternativas** (sociales, atención, tiempo y mercado) en **dry-run estricto sobre Bybit**, con validación estadística anti-sesgo de futuro y monitoreo operativo.

```text
Fuentes (mercado, atención, tiempo, sociales)
  -> Almacén temporal (store.py: ts + available_at)
  -> Banco de pruebas (research/: 70% diseño / 30% datos nuevos, con costos)
  -> Estrategia Freqtrade (solo variables validadas)
  -> Bybit en dry-run 1x (Telegram + FreqUI local)
  -> Registro de operaciones simuladas de vuelta al almacén
```

## Decisiones tomadas

| Área | Decisión | Motivo y contexto |
|---|---|---|
| Base de código | Importar `freqtrade/freqtrade` (`stable`, actualizado a `2026.11` / `5defb92`) directamente en `svFabio/alter-trad` | El objetivo es partir de un repositorio existente para extenderlo/mejorarlo. Se aceptó el costo futuro de sincronización upstream. |
| Historial Git inicial | Commit raíz huérfano (`5cfc906`) en `main` en lugar de push shallow | GitHub rechazó el push con `--depth 1` (`did not receive expected object`). El commit huérfano conserva el 100% de los archivos con historial limpio y `upstream` configurado a Freqtrade oficial. |
| Separación modular | Capas propias en `store.py`, `collectors/`, `features/`, `research/` y estrategias en `user_data/strategies/` | Aísla la lógica de datos alternativos y la validación estadística respecto al núcleo de Freqtrade, permitiendo `mypy` y `pytest` focalizados. |
| Gestión Scrum y GitHub | Tablero en GitHub Project `#13` (`alter-trad-kanb`, ID `PVT_kwHOCk-mm84Bq3gL`) | 4 Épicos y 28 tareas creadas como sub-issues nativos en `svFabio/alter-trad`, con especificaciones en `.scrum/tasks/<ID>.md` e IDs en `.scrum/gh-ids.json`. |
| Estado en disco | `.scrum/STATE.md` (ignorado en `.gitignore`) + documentación en `docs/` | El estado no depende del historial de chat; todo cambio relevante queda en archivos o en GitHub. |

## Reglas no negociables del proyecto

Todo cambio y toda revisión de QA debe verificar el cumplimiento estricto de estas reglas (detalladas en `transcripcion-reunion.md`):

| # | Regla | Criterio de verificación |
|---|---|---|
| 1 | **Regla de oro del tiempo** | Todo registro lleva `ts` (ocurrencia) y `available_at` (disponibilidad real). Prohibido usar datos con `available_at > tiempo_de_vela` o `available_at < ts`. |
| 2 | **Solo dry-run** | Prohibido operar con dinero real o dejar rutas habilitadas para ello (`dry_run: true` forzado). |
| 3 | **Sin claves en el código** | Credenciales exclusivamente en `.env` (ignorado en `.gitignore`), nunca impresas ni subidas en PRs/issues. Permisos sin retiros. |
| 4 | **Validar con datos nuevos** | 70% inicial para diseño y 30% final para evaluación out-of-sample. Si falla fuera de muestra, se descarta. |
| 5 | **Una variable a la vez** | Hipótesis escrita antes de probar la variable. |
| 6 | **Costos incluidos** | Todo backtest incluye comisiones y deslizamiento. |
| 7 | **Honestidad técnica** | Lo no probado contra servicio real o suite ejecutable se declara explícitamente como no probado. |
| 8 | **Solo repositorios oficiales** | Freqtrade se toma únicamente de `freqtrade/freqtrade`. |
| 9 | **Sin apalancamiento** | Operación limitada a `1x`. |
| 10 | **LLM y sesgo de futuro** | Prohibido puntuar textos históricos con LLM en backtest (el modelo ya conoce el futuro). Histórico usa tono GDELT; textos propios se puntúan solo hacia adelante con `captured_at`. |

## Estado actual y backlog

Último estado local verificado (2026-11-29): repositorio en `main` en el commit `5d613f0` (*"chore: setup scrum board, tasks specifications and parameters"*), **Ciclo 0 (Preflight completado)**. Aún no existe código implementado de `store.py`, `collectors/`, `features/`, `research/` ni `AGENTS.md`.

### Épicos y tareas bloqueantes (`Ready`)

| ID | Issue | Épico | Riesgo | Alcance inmediato |
|---|---|---|---|---|
| **A-01** | `#2` | `[EPIC A]` `#1` | MEDIO | Verificar Python 3.12+, TA-Lib y `freqtrade --version`; documentar versión instalada. |
| **A-02** | `#3` | `[EPIC A]` `#1` | ALTO | `.env` + `.gitignore` + carga por entorno + chequeo automático anti-leaks de claves. |
| **A-03** | `#4` | `[EPIC A]` `#1` | ALTO | Configuración Bybit con `dry_run: true` forzado y test automático que falle si `dry_run: false`. |
| **B-03** | `#10` | `[EPIC B]` `#9` | ALTO | `store.py`: rechazar registros sin `ts`/`available_at`, con `available_at < ts`, duplicados o huecos, con pruebas. |

### Orden de ejecución recomendado

1. **Bloqueantes**: `A-01` (`#2`), `A-02` (`#3`), `A-03` (`#4`), `B-03` (`#10`).
2. **En paralelo tras bloqueantes**: `A-04` (`#5`), `A-05` (`#6` - `ruff`, `pytest`, `mypy`, CI), `B-01` (`#11`), `B-02` (`#12`).
3. **Siguiente ola**: `A-06` (`#7`), `A-07` (`#8`), `B-04` (`#13`), `B-05` (`#14`), `B-06` (`#15`), `B-08` (`#17`), `C-01` (`#19`).
4. **Cierre de investigación y operación**: `C-02` a `C-07` (`#20`–`#25`), `B-07` (`#16`) y `[EPIC D]` (`#26`, tareas `#27`–`#33`) únicamente con variables validadas en C.

## Flujo de trabajo (ramas, worktrees y QA)

1. **Una tarea = un issue = una rama = un worktree = un PR**:
   ```bash
   gh issue develop <N> --name "<N>-<id-minúsculas>-<slug>" --base main
   git fetch origin
   git worktree add ../wt-<ID> "<N>-<id-minúsculas>-<slug>"
   ```
2. **Commits**: formato convencional `<tipo>(<ID>): <mensaje>` (sin `Co-Authored-By`).
3. **Pull Requests**: apuntan a `main` e incluyen `Closes #<N>`, evidencia de comandos ejecutados, nivel de riesgo y QA requerido.
4. **Niveles de QA antes de merge**:
   - **BAJO**: lint/typecheck/test y lectura estructural.
   - **MEDIO**: QA estático enfocado (seguridad, correctitud o legibilidad).
   - **ALTO**: QA independiente 4R (Riesgo, Resiliencia, Readability, Reliability), test RED->GREEN cuando aplique, verificación anti-leaks, anti-dinero real y anti-sesgo de futuro.
5. **Merge**: únicamente `--squash --delete-branch` tras QA aprobado y checks en verde, limpiando el worktree (`git worktree remove ../wt-<ID>`) y actualizando `.scrum/STATE.md` y el Project `#13`.

## Siguiente paso

Al iniciar la nueva sesión en `/home/svfabio/Projects/10-altertrad`, ejecutar la verificación de GitHub del camino rápido para confirmar que no haya PRs ni issues movidos en remoto y comenzar por **`A-02`** (`#3`), **`A-03`** (`#4`), **`A-01`** (`#2`) y **`B-03`** (`#10`).
