# Experimento EXP-XX: `<Nombre de la variable>`

## 1. Hipótesis (escrita antes de medir)
- **Variable evaluada:** `<nombre>`
- **Fuente y regla temporal (`ts` vs `available_at`):** `<descripción exacta de cuándo es conocible el dato>`
- **Mecanismo económico esperado:** `<por qué debería predecir retornos futuros netos>`
- **Horizontes evaluados:** `<ej. 1h, 4h, 12h>`

## 2. Datos y Criterios de Éxito
- **Activo y timeframe:** `<ej. BTC/USDT, 1h>`
- **Partición:** `70%` diseño (in-sample) / `30%` evaluación final intacta (out-of-sample).
- **Costos aplicados:** Comisión + deslizamiento (`fee_bps` + `slippage_bps`).
- **Criterio de aprobación:** `IS Sharpe > 0`, `OOS Sharpe > 0`, `OOS Net Return > 0` y `p_ajustado (Holm-Bonferroni) < 0.05`.

## 3. Resultados In-Sample (70%)

| Horizonte | N | Retorno Bruto | Retorno Neto | Sharpe Neto | Max DD | IC |
|---|---|---|---|---|---|---|

## 4. Resultados Out-of-Sample (30%)

| Horizonte | N | Retorno Bruto | Retorno Neto | Sharpe Neto | Max DD | p-value ajustado |
|---|---|---|---|---|---|---|

## 5. Veredicto Final
- **Estado:** `APROBADA` / `DESCARTADA`
- **Motivo:** `<evidencia numérica exacta>`
