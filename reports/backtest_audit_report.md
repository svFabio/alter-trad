# Reporte de Auditoría de Backtesting, Lookahead y Recursive Analysis (D-03)

Auditoría ejecutada el `2026-12-30` con **Freqtrade `2026.11`** sobre velas reales `BTC/USDT` `1h` de Bybit spot (`fee = 0.10%` por operación, `dry_run_wallet = 1000 USDT`, `stake_amount = 30 USDT`, `max_open_trades = 3`, `1x` spot sin apalancamiento).

## 1. Resultados In-Sample (70%: `2026-11-02 02:00` → `2026-12-12 00:00`)

Cambio del mercado (`BTC/USDT`): `-39.85%`.

| Estrategia | Trades | Retorno Total (USDT) | Retorno Total (%) | Win Rate | Sharpe (Wallet) | Max Drawdown |
|---|---|---|---|---|---|---|
| `BenchmarkStrategy` | 23 | `-6.753 USDT` | `-0.68%` | `21.7%` (5W / 18L) | `-5.26` | `6.817 USDT` (`0.68%`) |
| `AlternativeVariablesStrategy` | 23 | `-6.753 USDT` | `-0.68%` | `21.7%` (5W / 18L) | `-5.26` | `6.817 USDT` (`0.68%`) |

*Nota: `AlternativeVariablesStrategy` coincide con `BenchmarkStrategy` porque ninguna variable alternativa (`C-02`..`C-05`) superó la validación out-of-sample en el Epic C (`VALIDATED_ALTERNATIVE_FEATURES = ()`).*

## 2. Resultados Out-of-Sample (30%: `2026-12-12 00:00` → `2026-12-30 00:00`)

Cambio del mercado (`BTC/USDT`): `+2.13%`.

| Estrategia | Trades | Retorno Total (USDT) | Retorno Total (%) | Win Rate | Sharpe (Wallet) | Max Drawdown |
|---|---|---|---|---|---|---|
| `BenchmarkStrategy` | 13 | `-0.219 USDT` | `-0.02%` | `38.5%` (5W / 8L) | `-0.93` | `1.818 USDT` (`0.18%`) |
| `AlternativeVariablesStrategy` | 13 | `-0.219 USDT` | `-0.02%` | `38.5%` (5W / 8L) | `-0.93` | `1.818 USDT` (`0.18%`) |

## 3. Auditoría Anti-Sesgo (`lookahead-analysis`)

Comando ejecutado (`--timerange 20261110-20261230 --minimum-trade-amount 5`, `20` señales auditadas):

| Estrategia | `has_bias` | `total_signals` | `biased_entry_signals` | `biased_exit_signals` | `biased_indicators` |
|---|---|---|---|---|---|
| `BenchmarkStrategy` | `No` | 20 | 0 | 0 | Ninguno |
| `AlternativeVariablesStrategy` | `No` | 20 | 0 | 0 | Ninguno |

## 4. Auditoría de Estabilidad (`recursive-analysis`)

Comando ejecutado (`--timerange 20261110-20261230 --startup-candle 50`):

| Indicador | Variación (`BenchmarkStrategy`) | Variación (`AlternativeVariablesStrategy`) | Diagnóstico |
|---|---|---|---|
| `ema_fast` (12) | `0.000%` | `0.000%` | Sin deriva recursiva. |
| `ema_slow` (26) | `-0.028%` | `-0.028%` | Despreciable. |
| `rsi` (14) | `-2.905%` | `-2.905%` | Variación estándar de warmup de Wilder EMA con 50 velas; sin lookahead de indicadores. |

## 5. Conclusión de Auditoría

- Cero sesgo de futuro confirmado tanto por `freqtrade lookahead-analysis` como por `freqtrade recursive-analysis` (`No lookahead bias on indicators found`).
- El costo de comisiones (`0.1%`) + régimen bajista de noviembre-diciembre deja retorno ligeramente negativo en la estrategia técnica base; queda protegida contra sobreajuste al bloquear la entrada de las 4 variables descartadas en Epic C.
