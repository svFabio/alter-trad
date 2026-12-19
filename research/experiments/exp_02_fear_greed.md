# Experimento EXP-02: Fear & Greed Index Contrarian (`C-03`)

## 1. Hipótesis (escrita antes de medir)
- **Variable evaluada:** `fear_greed_contrarian` (`features/fear_greed_features.py`)
- **Fuente y regla temporal (`ts` vs `available_at`):** API Alternative.me (`89` días en `TemporalStore`), alineada estrictamente con `available_at <= candle_time` donde `available_at` corresponde a la medianoche UTC del día siguiente (`00:00:00 UTC`).
- **Mecanismo económico esperado:** Sentimiento de miedo extremo (`<= 25`) anticipa rebotes por capitulación (`+1`), mientras que codicia extrema (`>= 75`) anticipa correcciones (`-1`).
- **Horizontes evaluados:** `1h`, `4h`, `12h` sobre `BTC/USDT` `1h` (`1,456` velas, `2026-10-31` a `2026-12-30`).

## 2. Datos y Criterios de Éxito
- **Partición:** `70%` in-sample / `30%` out-of-sample.
- **Costos aplicados:** `10 bps` comisión + `5 bps` deslizamiento por lado.
- **Corrección por tests múltiples:** Holm-Bonferroni (`extra_tests_count=3`).

## 3. Resultados In-Sample (70%)

| Horizonte | N | Retorno Bruto | Retorno Neto | Sharpe Neto | Max DD | IC |
|---|---|---|---|---|---|---|
| `1h` | 1018 | `-30.70%` | `-31.01%` | `-4.333` | `40.36%` | `-0.0193` |
| `4h` | 254 | `-30.91%` | `-31.22%` | `-4.016` | `40.29%` | `-0.0044` |
| `12h` | 84 | `-31.47%` | `-31.78%` | `-3.821` | `40.29%` | `-0.0307` |

## 4. Resultados Out-of-Sample (30%)

| Horizonte | N | Retorno Bruto | Retorno Neto | Sharpe Neto | Max DD | IC | p-value | p-value ajustado |
|---|---|---|---|---|---|---|---|---|
| `1h` | 436 | `+2.56%` | `+2.41%` | `+1.128` | `12.23%` | `0.0000` | `0.8015` | `1.0000` |
| `4h` | 109 | `+2.56%` | `+2.41%` | `+1.092` | `11.94%` | `0.0000` | `0.8080` | `1.0000` |
| `12h` | 36 | `+2.12%` | `+1.96%` | `+0.995` | `7.79%` | `0.0000` | `0.8264` | `1.0000` |

## 5. Veredicto Final
- **Estado:** `DESCARTADA` (`REJECTED`)
- **Motivo:** En la muestra real evaluada la señal permaneció casi constante en miedo extremo (`IC OOS = 0.0000`), generando fuertes pérdidas en diseño (`-31.01%` neto IS, `wf_sharpe_mean = -4.876`) y ninguna significancia estadística en OOS (`adj_p = 1.0000`). No se promueve a estrategia.
