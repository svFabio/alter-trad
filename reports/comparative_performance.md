# Reporte Comparativo: Dry-Run vs Backtest vs Buy & Hold (D-07)

Comparativa oficial sobre `BTC/USDT` (`1h`, Bybit spot `1x`) en la ventana de 60 días (`2026-10-31` a `2026-12-30`). Los backtests incluyen el escenario realista de **comisión + slippage** (`0.15%` por lado = `10 bps` fee + `5 bps` slippage, `30 bps` round-trip) junto con la referencia previa de solo comisión (`0.10%` por lado).

## Tabla Comparativa (Ventana Completa 60d y Out-of-Sample 30%)

| Enfoque / Estrategia | Período | Retorno Neto (%) | Sharpe | Max Drawdown (%) | Win Rate | Estado de Evidencia |
|---|---|---|---|---|---|---|
| **Buy & Hold (`BTC/USDT`)** | Completo (`2026-10-31` → `2026-12-30`, 1,456 velas) | `-36.93%` | `-3.78` | `48.80%` | N/A | Medido sobre velas reales |
| **Backtest `BenchmarkStrategy`** (solo fee `0.10%`/lado) | Completo (`2026-11-02` → `2026-12-30`, 37 trades) | `-0.69%` (`-6.857 USDT`) | `-3.61` (daily wallet) | `0.71%` | `29.7%` (11W/26L) | Ejecutado en Freqtrade `2026.11` |
| **Backtest `BenchmarkStrategy` / `AlternativeVariablesStrategy`** (fee+slippage `0.15%`/lado) | Completo (`2026-11-02` → `2026-12-30`, 36 trades) | `-0.79%` (`-7.896 USDT`) | `-4.16` (daily wallet) | `0.79%` | `27.8%` (10W/26L) | Ejecutado en Freqtrade `2026.11` |
| **Buy & Hold (`BTC/USDT`)** | Out-of-Sample 30% (`2026-12-12` → `2026-12-30`, 448 velas) | `+3.61%` | `+1.52` | `12.23%` | N/A | Medido sobre velas reales |
| **Backtest `BenchmarkStrategy` / `AlternativeVariablesStrategy`** (solo fee `0.10%`/lado) | Out-of-Sample 30% (`2026-12-12` → `2026-12-30`, 13 trades) | `-0.02%` (`-0.219 USDT`) | `-0.93` (daily wallet) | `0.18%` | `38.5%` (5W/8L) | Ejecutado en Freqtrade `2026.11` |
| **Backtest `BenchmarkStrategy` / `AlternativeVariablesStrategy`** (fee+slippage `0.15%`/lado) | Out-of-Sample 30% (`2026-12-12` → `2026-12-30`, 13 trades) | `-0.06%` (`-0.579 USDT`) | `-1.58` (daily wallet) | `0.19%` | `38.5%` (5W/8L) | Ejecutado en Freqtrade `2026.11` |
| **Dry-Run en Vivo (`Bybit`)** | Operación continua en vivo | **Sin probar** | **Sin probar** | **Sin probar** | **Sin probar** | Pendiente de ejecución continua tras cierre del repo |

## Observaciones Clave

1. **Preservación de capital vs Buy & Hold:** En un período donde `BTC/USDT` cayó `-36.93%` (drawdown máximo `48.80%`), las reglas de salida y sizing conservador (`30 USDT` por trade sobre `1000 USDT`) limitaron la caída del backtest a `-0.79%` incluyendo comisiones y slippage (`0.15%`/lado; drawdown `0.79%`).
2. **Paridad `BenchmarkStrategy` vs `AlternativeVariablesStrategy`:** Dado que `C-02`..`C-05` fueron descartadas por el banco estadístico (`Holm-Bonferroni`), ninguna variable alternativa sin evidencia fue promovida a producción dry-run.
3. **Honestidad sobre Dry-Run en vivo:** El pipeline de diario de operaciones (`store_trade_logger.py`), la configuración segura (`config/config_bybit_dryrun.json` + `dryrun_guard.py`) y la conectividad pública a Bybit están verificados; no se ejecutó una sesión prolongada de dry-run en vivo durante esta sesión de desarrollo, por lo que sus métricas reales se declaran explícitamente **sin probar**.
