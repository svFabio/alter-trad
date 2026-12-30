# Decisión Arquitectónica (A-04): Bybit Dry-Run con Datos Reales vs Bybit Demo

**Decisión:** Usar el modo **`dry_run: true` local de Freqtrade conectado al feed público real de Bybit mainnet (`sandbox: false`)**, y descartar Bybit Demo/Testnet para la simulación de estrategias.

## Evidencia empírica del spike

Prueba ejecutada el `2026-12-30` con `ccxt==4.5.94` consultando las últimas 3 velas `5m` de `BTC/USDT` en ambos entornos:

| Entorno | Velas recibidas | Último `ts` (ms) | Precio de cierre (`close`) | Latencia medida | Divergencia vs mercado |
|---|---|---|---|---|---|
| `bybit_mainnet_public` (`sandbox=False`) | 3 | `1798647000000` | `48836.5` | `12082.8 ms` | Referencia real |
| `bybit_demo_sandbox` (`sandbox=True`) | 3 | `1798647000000` | `48441.2` | `17689.7 ms` | `-395.3 USDT` (`~0.81%`) |

## Comparativa y tradeoffs

| Criterio | Freqtrade `dry_run` + Mainnet público (Elegido) | Bybit Demo / Sandbox (Descartado) |
|---|---|---|
| Fidelidad de precios y liquidez | Precios y libros reales del exchange | Liquidez artificial y desvíos observados de `~0.81%` |
| Comparabilidad (`D-07`) | Coincide 1:1 con histórico de backtest y buy & hold | Introduce ruido artificial entre dry-run y backtest |
| Aislamiento de fondos | 100% simulado en SQLite local; no envía órdenes privadas | Requiere claves API de demo y endpoints privados de orden |
| Exposición de credenciales | Cero claves de trading necesarias para operar en dry-run | Requiere gestionar API key/secret de entorno demo |
| Latencia y estabilidad | Más rápido en la prueba (`12.1 s` vs `17.7 s`) y alta disponibilidad | Testnets suelen sufrir reinicios y menor estabilidad |

## Garantías de seguridad aplicadas

- `config/config_bybit_dryrun.json` fija `dry_run: true`, `trading_mode: "spot"` (1x) y credenciales vacías.
- `dryrun_guard.py` y `tests/test_dryrun_guard.py` bloquean cualquier intento de pasar `dry_run` a `false`, habilitar futuros/margen o activar `sandbox` involuntariamente sin revisión.

## Alternativa descartada y criterio de revisión

- **Alternativa descartada:** Conectar Freqtrade a `bybit` con `sandbox: true` o API de Bybit Demo Trading.
- **Cuándo se revisaría:** Únicamente si en una fase futura fuera necesario probar comportamiento específico de rechazo/latencia de órdenes autenticadas en API privada; esa decisión permanece fuera del alcance actual de `alter-trad`.
