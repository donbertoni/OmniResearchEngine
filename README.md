# OmniResearchEngine
Engine to automatize the creation of Financial Reports

## Security configuration (backend.py)
- `OMNI_CORS_ORIGINS`: comma-separated allowed origins for `/api/*` (default `http://localhost:8501,http://127.0.0.1:8501`; `*` is ignored).
- `OMNI_CRM_PUSH_TOKEN`: required to enable `POST /api/crm/push`; send it as `Authorization: Bearer <token>` or `X-Omni-Token`.
- `OMNI_CRM_WEBHOOK` / `OMNI_CRM_API_KEY`: CRM webhook and its API key, kept server-side only (never in the browser).

## Free market data for the MVP

Yahoo Finance is tried first for quotes, followed by the applicable providers
below. No paid provider is needed. Set `BRAPI_TOKEN` to a **free** BRAPI token
in the environment of either Flask or Streamlit for broader B3 coverage.

| Provider | Free access and limits |
| --- | --- |
| Yahoo Finance (yfinance) | No key or published quota/SLA for this unofficial access. The app uses a single bounded-concurrency batch instead of retrying every missing ticker. U.S. equities, ETFs and unrelated macro/futures symbols have no independent fallback. |
| [BRAPI](https://brapi.dev/pricing) | Free plan: 1,000 requests/month, one asset per request. Without a token the test symbols are PETR4, MGLU3, VALE3 and ITUB4 only. Broad B3/FII recovery during a sustained Yahoo outage can consume that quota quickly. |
| [CoinGecko](https://docs.coingecko.com/docs/errors-and-rate-limits) | Keyless public `simple/price` and `global` are best-effort with variable IP throttling; the separate registered Demo plan documents about 30 calls/minute. OMNI doesn't require that key. |
| [Binance.US](https://docs.binance.us/) | Public USD spot ticker, no key. The VM's `exchangeInfo` listed 6,000 request weight/minute per IP; weight depends on endpoint and batch size. Only mapped USD pairs are used, not USDT proxies. Regional/pair availability can vary. |
| [AwesomeAPI](https://docs.awesomeapi.com.br/api-de-moedas) | Keyless FX quotes are shared/rate limited. The docs advertise up to 100,000 free requests with a key; OMNI uses the unauthenticated endpoint and doesn't assume that quota. |
| [Frankfurter](https://frankfurter.dev/) | No key or stated quota; abuse limits apply. Fallback prices are daily reference rates, not intraday quotes, and no percent change is assumed. |
| [Alternative.me](https://alternative.me/crypto/fear-and-greed-index/#api) | No key or published numeric quota; the index updates daily and requires attribution. |
| [CoinPaprika](https://coinpaprika.com/api/) | Public free tier: 20,000 calls/month and 10 requests/s per IP, subject to its usage terms. BTC dominance comes from `/v1/global`; USDT dominance is its USD market cap divided by the global USD market cap. No 24-hour dominance change is assumed. |
| [Deribit](https://docs.deribit.com/) | Public BTC perpetual depth, no key. Subject to public endpoint/IP throttling. Shown as order-book depth, not open interest. |

HTTP fallbacks use a 3-second request timeout and at most one retry with
backoff (including `Retry-After` capped at 2 seconds). Two consecutive failed
requests after retries trigger a 60-second provider cooldown. Last-known-good
values keep their original source and timestamp and are marked stale when all
applicable providers fail. Both the cache and cooldown are process-local.
An empty cache shows unavailable data instead of synthetic quotes or liquidity.

Tests (mocked): `.venv/bin/python -m unittest discover -s tests -v`.
