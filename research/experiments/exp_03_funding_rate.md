# Experimento EXP-03: Bybit Perpetual Funding Rate Contrarian (`C-04`)

## 1. Hipótesis (escrita antes de medir)
- **Variable evaluada:** `funding_contrarian` (`features/funding_features.py`, `z_window=24`, `z_threshold=1.0`)
- **Fuente y regla temporal (`ts` vs `available_at`):** `bybit_funding` (`195` períodos reales de `8h` de `BTC/USDT:USDT`), alineado con `available_at == ts` al cierre de cada liquidación de funding.
- **Mecanismo económico esperado:** Tasas de financiamiento anormalmente altas (`z >= 1.0`) indican posicionamiento largo sobreapalancado con riesgo de *long squeeze* (`-1`), y tasas muy negativas (`z <= -1.0`) anticipan *short squeeze* (`+1`).
- **Horizontes evaluados:** `1h`, `4h`, `12h` sobre `BTC/USDT` `1h` (`1,456` velas, `2026-10-31` a `2026-12-30`).

## 2. Datos y Criterios de Éxito
- **Partición:** `70%` in-sample / `30%` out-of-sample.
- **Costos aplicados:** `10 bps` comisión + `5 bps` deslizamiento por lado.
- **Corrección por tests múltiples:** Holm-Bonferroni (`extra_tests_count=3`).

## 3. Resultados In-Sample (70%)

| Horizonte | N | Retorno Bruto | Retorno Neto | Sharpe Neto | Max DD | IC |
|---|---|---|---|---|---|---|
| `1h` | 1018 | `-13.40%` | `-28.22%` | `-4.922` | `30.21%` | `-0.0147` |
| `4h` | 254 | `-8.23%` | `-21.28%` | `-3.204` | `25.01%` | `-0.0042` |
| `12h` | 84 | `-1.09%` | `-11.62%` | `-2.943` | `17.85%` | `+0.0440` |

## 4. Resultados Out-of-Sample (30%)

| Horizonte | N | Retorno Bruto | Retorno Neto | Sharpe Neto | Max DD | IC | p-value | p-value ajustado |
|---|---|---|---|---|---|---|---|---|
| `1h` | 436 | `-12.50%` | `-19.20%` | `-9.124` | `19.44%` | `-0.0476` | `1.0000` | `1.0000` |
| `4h` | 109 | `-6.93%` | `-13.29%` | `-5.724` | `13.22%` | `-0.0583` | `1.0000` | `1.0000` |
| `12h` | 36 | `+1.09%` | `-3.24%` | `-1.244` | `11.22%` | `-0.0380` | `1.0000` | `1.0000` |

## 5. Veredicto Final
- **Estado:** `DESCARTADA` (`REJECTED`)
- **Motivo:** Retorno neto negativo en todos los horizontes tanto en entrenamiento (`wf_sharpe_mean = -5.547`) como fuera de muestra (`-19.20%` a `-3.24%`, `adj_p = 1.0000`). La rotación por cruces de z-score no compensa comisiones ni deslizamiento.
