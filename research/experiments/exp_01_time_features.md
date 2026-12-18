# Experimento EXP-01: Variables de Tiempo y Sesión de Mercado (`C-02`)

## 1. Hipótesis (escrita antes de medir)
- **Variable evaluada:** `time_session_signal` (`features/time_features.py`)
- **Fuente y regla temporal (`ts` vs `available_at`):** Timestamp UTC de apertura de vela (`available_at == ts`, cero dependencia externa ni lookahead).
- **Mecanismo económico esperado:** La sesión americana (`13:00–20:59 UTC`) concentra mayor liquidez institucional (`+1`), mientras que fines de semana (`-1`) presentan menor profundidad y reversión; sesiones restantes neutrales (`0`).
- **Horizontes evaluados:** `1h`, `4h`, `12h` sobre `BTC/USDT` `1h` (`1,456` velas, `2026-10-31` a `2026-12-30`).

## 2. Datos y Criterios de Éxito
- **Partición:** `70%` in-sample (`1,019` barras) / `30%` out-of-sample (`437` barras).
- **Costos aplicados:** `10 bps` comisión + `5 bps` deslizamiento por lado (`30 bps` ida y vuelta).
- **Corrección por tests múltiples:** Holm-Bonferroni considerando los 3 horizontes más 3 hipótesis hermanas (`extra_tests_count=3`).
- **Criterio:** `IS Sharpe > 0`, `OOS Sharpe > 0`, `OOS Net Return > 0` y `adj_p < 0.05`.

## 3. Resultados In-Sample (70%)

| Horizonte | N | Retorno Bruto | Retorno Neto | Sharpe Neto | Max DD | IC |
|---|---|---|---|---|---|---|
| `1h` | 1018 | `-27.24%` | `-34.80%` | `-6.227` | `35.52%` | `-0.0589` |
| `4h` | 254 | `-21.82%` | `-29.94%` | `-5.057` | `31.47%` | `-0.1038` |
| `12h` | 84 | `-5.63%` | `-7.30%` | `-1.498` | `13.51%` | `-0.1830` |

## 4. Resultados Out-of-Sample (30%)

| Horizonte | N | Retorno Bruto | Retorno Neto | Sharpe Neto | Max DD | IC | p-value | p-value ajustado |
|---|---|---|---|---|---|---|---|---|
| `1h` | 436 | `+11.39%` | `+6.32%` | `+3.259` | `5.84%` | `+0.0418` | `0.4676` | `1.0000` |
| `4h` | 109 | `+9.13%` | `+4.32%` | `+2.169` | `5.02%` | `+0.0945` | `0.6295` | `1.0000` |
| `12h` | 36 | `+8.59%` | `+7.61%` | `+7.530` | `1.77%` | `+0.2044` | `0.1034` | `0.6203` |

## 5. Veredicto Final
- **Estado:** `DESCARTADA` (`REJECTED`)
- **Motivo:** Falla tanto en diseño in-sample (`IS Sharpe = -1.498` en el mejor horizonte `12h`, `wf_sharpe_mean = -7.182`) como en significancia estadística out-of-sample (`adj_p = 0.6203 >= 0.05`). No se promueve a estrategia.
