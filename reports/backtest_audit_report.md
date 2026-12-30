# Reporte de Auditoría de Backtesting, Lookahead y Recursive Analysis (D-03)

Auditoría ejecutada el `2026-12-30` con **Freqtrade `2026.11`** sobre velas reales `BTC/USDT` `1h` de Bybit spot (`dry_run_wallet = 1000 USDT`, `stake_amount = 30 USDT`, `max_open_trades = 3`, `1x` spot sin apalancamiento).

**Modelo de costos (Regla 6 / `research/walk_forward.py`):**
- **Escenario base (solo comisión):** `--fee 0.0010` (`10 bps` por lado).
- **Escenario realista (comisión + slippage):** `--fee 0.0015` (`10 bps` comisión Bybit spot + `5 bps` slippage estimado por lado = `15 bps` por lado / `30 bps` ida y vuelta).

## 1. Resultados In-Sample (70%: `2026-11-02 02:00` → `2026-12-12 00:00`)

Cambio del mercado (`BTC/USDT`): `-39.85%`.

Comando reproducible (comisión + slippage):
```bash
.venv/bin/freqtrade backtesting --config config/config_bybit_dryrun.json --strategy-path user_data/strategies --strategy-list BenchmarkStrategy AlternativeVariablesStrategy --timeframe 1h --pairs BTC/USDT --timerange 20261102-20261212 --fee 0.0015 --dry-run-wallet 1000 --cache none
```

| Estrategia | Escenario Costos | Trades | Retorno Total (USDT) | Retorno Total (%) | Win Rate | Sharpe (Wallet) | Max Drawdown (Closed) |
|---|---|---|---|---|---|---|---|
| `BenchmarkStrategy` | Solo fee (`0.10%`/lado) | 23 | `-6.753 USDT` | `-0.68%` | `21.7%` (5W / 18L) | `-5.26` | `6.817 USDT` (`0.68%`) |
| `AlternativeVariablesStrategy` | Solo fee (`0.10%`/lado) | 23 | `-6.753 USDT` | `-0.68%` | `21.7%` (5W / 18L) | `-5.26` | `6.817 USDT` (`0.68%`) |
| `BenchmarkStrategy` | **Fee + slippage (`0.15%`/lado)** | 23 | `-7.317 USDT` | `-0.73%` | `21.7%` (5W / 18L) | `-5.60` | `7.352 USDT` (`0.74%`) |
| `AlternativeVariablesStrategy` | **Fee + slippage (`0.15%`/lado)** | 23 | `-7.317 USDT` | `-0.73%` | `21.7%` (5W / 18L) | `-5.60` | `7.352 USDT` (`0.74%`) |

*Nota: `AlternativeVariablesStrategy` coincide con `BenchmarkStrategy` porque ninguna variable alternativa (`C-02`..`C-05`) superó la validación out-of-sample en el Epic C (`VALIDATED_ALTERNATIVE_FEATURES = ()`).*

## 2. Resultados Out-of-Sample (30%: `2026-12-12 00:00` → `2026-12-30 00:00`)

Cambio del mercado (`BTC/USDT`): `+2.13%`.

Comando reproducible (comisión + slippage):
```bash
.venv/bin/freqtrade backtesting --config config/config_bybit_dryrun.json --strategy-path user_data/strategies --strategy-list BenchmarkStrategy AlternativeVariablesStrategy --timeframe 1h --pairs BTC/USDT --timerange 20261212-20261230 --fee 0.0015 --dry-run-wallet 1000 --cache none
```

| Estrategia | Escenario Costos | Trades | Retorno Total (USDT) | Retorno Total (%) | Win Rate | Sharpe (Wallet) | Max Drawdown (Closed) |
|---|---|---|---|---|---|---|---|
| `BenchmarkStrategy` | Solo fee (`0.10%`/lado) | 13 | `-0.219 USDT` | `-0.02%` | `38.5%` (5W / 8L) | `-0.93` | `1.818 USDT` (`0.18%`) |
| `AlternativeVariablesStrategy` | Solo fee (`0.10%`/lado) | 13 | `-0.219 USDT` | `-0.02%` | `38.5%` (5W / 8L) | `-0.93` | `1.818 USDT` (`0.18%`) |
| `BenchmarkStrategy` | **Fee + slippage (`0.15%`/lado)** | 13 | `-0.579 USDT` | `-0.06%` | `38.5%` (5W / 8L) | `-1.58` | `1.937 USDT` (`0.19%`) |
| `AlternativeVariablesStrategy` | **Fee + slippage (`0.15%`/lado)** | 13 | `-0.579 USDT` | `-0.06%` | `38.5%` (5W / 8L) | `-1.58` | `1.937 USDT` (`0.19%`) |

En ventana completa (`20261102-20261230`, cambio de mercado `-38.57%`) con `fee + slippage` (`0.15%`/lado): `36` trades, `-7.896 USDT` (`-0.79%`), Win Rate `27.8%` (`10W / 26L`), Sharpe (Wallet) `-4.16`, Max Drawdown `7.896 USDT` (`0.79%`).

## 3. Auditoría Anti-Sesgo (`lookahead-analysis`)

Comando reproducible (`20` señales auditadas):
```bash
.venv/bin/freqtrade lookahead-analysis --config config/config_bybit_dryrun.json --strategy-path user_data/strategies --strategy-list BenchmarkStrategy AlternativeVariablesStrategy --timeframe 1h --pairs BTC/USDT --timerange 20261110-20261230 --minimum-trade-amount 5 --fee 0.0015
```

| Estrategia | `has_bias` | `total_signals` | `biased_entry_signals` | `biased_exit_signals` | `biased_indicators` |
|---|---|---|---|---|---|
| `BenchmarkStrategy` | `No` | 20 | 0 | 0 | Ninguno |
| `AlternativeVariablesStrategy` | `No` | 20 | 0 | 0 | Ninguno |

## 4. Auditoría de Estabilidad (`recursive-analysis`)

Comandos reproducibles (`recursive-analysis` acepta una estrategia por ejecución vía `--strategy`):
```bash
.venv/bin/freqtrade recursive-analysis --config config/config_bybit_dryrun.json --strategy-path user_data/strategies --strategy BenchmarkStrategy --timeframe 1h --pairs BTC/USDT --timerange 20261110-20261230 --startup-candle 50
.venv/bin/freqtrade recursive-analysis --config config/config_bybit_dryrun.json --strategy-path user_data/strategies --strategy AlternativeVariablesStrategy --timeframe 1h --pairs BTC/USDT --timerange 20261110-20261230 --startup-candle 50
```

| Indicador | Variación (`BenchmarkStrategy`) | Variación (`AlternativeVariablesStrategy`) | Diagnóstico |
|---|---|---|---|
| `ema_fast` (12) | `0.000%` | `0.000%` | Sin deriva recursiva. |
| `ema_slow` (26) | `-0.028%` | `-0.028%` | Despreciable. |
| `rsi` (14) | `-2.905%` | `-2.905%` | Variación estándar de warmup de Wilder EMA con 50 velas; sin lookahead de indicadores. |

## 5. Conclusión de Auditoría

- Cero sesgo de futuro confirmado tanto por `freqtrade lookahead-analysis` como por `freqtrade recursive-analysis` (`No lookahead bias on indicators found`).
- Incluso incluyendo comisiones y slippage (`0.15%` por lado = `30 bps` round-trip), las pérdidas en ventana IS/OOS (`-0.73%` / `-0.06%`) muestran el impacto realista de costos en régimen bajista (`-38.57%` de mercado) y protegen la estrategia contra sobreajuste al bloquear las 4 variables descartadas en Epic C.
