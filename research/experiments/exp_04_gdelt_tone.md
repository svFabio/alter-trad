# Experimento EXP-04: Tono Histórico de Noticias GDELT (`C-05`)

## 1. Hipótesis (escrita antes de medir)
- **Variable evaluada:** `gdelt_tone_momentum` (`features/gdelt_features.py`, `fast_window=4`, `slow_window=24`, `min_spread=0.25`)
- **Fuente y regla temporal (`ts` vs `available_at`):** API GDELT DOC 2.0 `timelinetone` (`28` puntos recientes de `(bitcoin OR cryptocurrency)` en `TemporalStore`), con `available_at = ts + resolución` para evitar lookahead intrabloque y sin uso de LLM sobre histórico.
- **Mecanismo económico esperado:** Aceleración positiva del tono medio de noticias (`fast > slow + 0.25`) refleja mejora de sentimiento mediático (`+1`), mientras que deterioro brusco anticipa presión bajista (`-1`).
- **Horizontes evaluados:** `1h`, `4h`, `12h` sobre `BTC/USDT` `1h` (`1,456` velas, `2026-10-31` a `2026-12-30`).

## 2. Datos y Criterios de Éxito
- **Partición:** `70%` in-sample / `30%` out-of-sample.
- **Costos aplicados:** `10 bps` comisión + `5 bps` deslizamiento por lado.
- **Corrección por tests múltiples:** Holm-Bonferroni (`extra_tests_count=3`).

## 3. Resultados In-Sample (70%)

| Horizonte | N | Retorno Bruto | Retorno Neto | Sharpe Neto | Max DD | IC |
|---|---|---|---|---|---|---|
| `1h` | 1018 | `+14.87%` | `+11.97%` | `+2.487` | `14.89%` | `+0.0427` |
| `4h` | 254 | `+1.89%` | `-0.67%` | `+0.195` | `19.26%` | `+0.0489` |
| `12h` | 84 | `-21.29%` | `-23.19%` | `-4.451` | `24.34%` | `+0.0567` |

## 4. Resultados Out-of-Sample (30%)

| Horizonte | N | Retorno Bruto | Retorno Neto | Sharpe Neto | Max DD | IC | p-value | p-value ajustado |
|---|---|---|---|---|---|---|---|---|
| `1h` | 436 | `-11.39%` | `-15.42%` | `-7.710` | `17.60%` | `-0.0581` | `1.0000` | `1.0000` |
| `4h` | 109 | `-9.64%` | `-13.75%` | `-6.657` | `14.92%` | `-0.1212` | `1.0000` | `1.0000` |
| `12h` | 36 | `-4.17%` | `-8.39%` | `-4.881` | `10.73%` | `+0.0281` | `1.0000` | `1.0000` |

## 5. Veredicto Final
- **Estado:** `DESCARTADA` (`REJECTED`)
- **Motivo:** Caso clásico de sobreajuste in-sample: en entrenamiento `1h` mostró `+11.97%` neto (`Sharpe +2.487`, `wf_sharpe_mean = 1.599`), pero en datos nuevos out-of-sample colapsó en todos los horizontes (`-15.42%` a `-8.39%`, `adj_p = 1.0000`). No se promueve a estrategia.
