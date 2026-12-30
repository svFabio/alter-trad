# Descarga y Verificación de Histórico de Velas (B-06)

## Script principal

```bash
./scripts/download_candles.sh
```

Variables configurables por entorno:

- `TIMEFRAMES` (default `"5m 1h 1d"`)
- `DAYS` (default `30`)
- `PAIRS` (default `"BTC/USDT ETH/USDT"`)
- `CONFIG_PATH` (default `config/config_bybit_dryrun.json`)

Ejemplo rápido para descargar 180 días en `1h` y `5m`:

```bash
DAYS=180 TIMEFRAMES="5m 1h" ./scripts/download_candles.sh
```

## Verificación de integridad

`scripts/download_candles.sh` ejecuta automáticamente `scripts/verify_candles.py` sobre `user_data/data/bybit`, validando:

1. Presencia de columnas OHLCV requeridas (`date`, `open`, `high`, `low`, `close`, `volume`) sin valores `NaN`.
2. Timestamps UTC estrictamente crecientes y sin duplicados.
3. Precios estrictamente positivos, volumen no negativo y `high >= low`.

Los archivos descargados en `user_data/data/` permanecen ignorados por `.gitignore`.
