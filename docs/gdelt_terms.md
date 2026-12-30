# Términos de Uso de GDELT para `alter-trad` (B-04)

## Fuente y Licencia

- **Proveedor:** The GDELT Project (`https://www.gdeltproject.org/`, DOC 2.0 API en `https://api.gdeltproject.org/api/v2/doc/doc`).
- **Términos públicos de GDELT:** El conjunto de datos y sus APIs públicas son de acceso libre para investigación, análisis y uso comercial/no comercial, sujeto a atribución al **GDELT Project** (`https://www.gdeltproject.org/about.html`).
- **Nota de alcance en `alter-trad`:** Este proyecto opera exclusivamente en modo investigación y simulación `dry_run: true`, sin servicio redistribuido ni reventa de feeds.

## Restricciones Operativas y Rate Limit

1. **Límite estricto de frecuencia:** La API DOC 2.0 impone un límite de **1 consulta cada 5 segundos** (`min_interval_seconds=5.0` implementado en `collectors/gdelt_tone.py` mediante `RateLimiter`).
2. **Sintaxis de consulta:** Las expresiones con `OR` deben ir entre paréntesis (verificado contra la API real el `2026-12-30`, ej. `(bitcoin OR cryptocurrency)`).
3. **Integridad temporal (`ts` / `available_at` / `captured_at`):**
   - `ts` corresponde al inicio del bloque reportado por GDELT (resolución típica `15m`).
   - `available_at` se fija al cierre del bloque (`ts + 15m`), evitando sesgo intrabloque.
   - `captured_at` registra la hora UTC exacta en que el recolector obtuvo la respuesta.
