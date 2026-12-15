# Capa de IA de Sentimiento y Política Anti-Lookahead (C-06)

## Por qué NO se puntúan textos históricos con un LLM

Los modelos de lenguaje grandes (LLMs) fueron entrenados sobre noticias, redes sociales y precios de años pasados. Si se le pide a un LLM puntuar una noticia de 2022 o 2024 durante un backtest, el modelo **ya conoce el desenlace de mercado posterior** (sesgo de conocimiento previo / *lookahead bias* implícito).

Por regla no negociable de `alter-trad`:
1. **Histórico / backtest:** Se utiliza exclusivamente el tono histórico calculado en su momento por **GDELT DOC 2.0** (`collectors/gdelt_tone.py`).
2. **Hacia adelante (forward-only):** La capa `research/sentiment_scorer.py` solo puntúa textos nuevos capturados en tiempo real, registrando `captured_at` y fijando `available_at = max(ts, captured_at)`.
3. **Bloqueo programático:** `score_forward_only()` lanza `HistoricalLookaheadError` si `captured_at - post_ts > max_age` (24 horas por defecto).

## Selección técnica de modelo

| Opción | Latencia | Costo | Uso en `alter-trad` |
|---|---|---|---|
| `LocalCryptoSentimentScorer` (lexicón local determinista) | `< 1 ms` | `$0` | Scorer por defecto en dry-run y CI sin dependencias externas ni cuota. |
| `ApiLLMSentimentScorer` (API externa vía `LLM_API_KEY`) | `300–1500 ms` | Por token | Opcional hacia adelante cuando `LLM_API_KEY` está configurado en `.env`. |

## Seguridad de credenciales

`ApiLLMSentimentScorer.from_env()` lee `LLM_API_KEY` mediante `env_loader.require_env` y nunca imprime ni almacena la clave en el `TemporalStore`.
