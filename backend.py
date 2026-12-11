import hmac
import io
import json
import math
import os
import re
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from threading import Lock

import requests
import pandas as pd
import yfinance as yf
from flask import Flask, jsonify, request, Response, send_from_directory
from werkzeug.exceptions import HTTPException

# -----------------------------------------------------------------------------
# ACERVO MESTRE DE DADOS & CATEGORIAS (TRADFI & CRYPTO)
# -----------------------------------------------------------------------------
CATEGORIES_TRADFI = {
    "1 - Bancos e Seguradoras": {
        "tag": "Banking & Ins.",
        "assets": [("ITUB4", "ITUB4.SA", "R$"), ("BBAS3", "BBAS3.SA", "R$"), ("BBDC4", "BBDC4.SA", "R$"), ("BBSE3", "BBSE3.SA", "R$")]
    },
    "2 - Energia": {
        "tag": "Energy",
        "assets": [("PETR4", "PETR4.SA", "R$"), ("PRIO3", "PRIO3.SA", "R$"), ("EQTL3", "EQTL3.SA", "R$"), ("CPFE3", "CPFE3.SA", "R$")]
    },
    "3 - Tech": {
        "tag": "Technology",
        "assets": [("TOTVS3", "TOTS3.SA", "R$"), ("NVDA", "NVDA", "$"), ("AAPL", "AAPL", "$"), ("MSFT", "MSFT", "$")]
    },
    "4 - Commodities": {
        "tag": "Commodities",
        "assets": [("VALE3", "VALE3.SA", "R$"), ("GGBR4", "GGBR4.SA", "R$"), ("CMIG4", "CMIG4.SA", "R$"), ("KLBN11", "KLBN11.SA", "R$")]
    },
    "5 - Varejo": {
        "tag": "Retail",
        "assets": [("ASAI3", "ASAI3.SA", "R$"), ("LREN3", "LREN3.SA", "R$"), ("MGLU3", "MGLU3.SA", "R$"), ("RADL3", "RADL3.SA", "R$")]
    },
    "6 - Logística e Infra.": {
        "tag": "Infra & Log",
        "assets": [("RAIL3", "RAIL3.SA", "R$"), ("WEGE3", "WEGE3.SA", "R$"), ("CCRO3", "CCRO3.SA", "R$"), ("EMBR3", "EMBR3.SA", "R$")]
    },
    "7 - Agro e Indústria": {
        "tag": "Agri & Industry",
        "assets": [("SLCE3", "SLCE3.SA", "R$"), ("BRFS3", "BRFS3.SA", "R$"), ("ABEV3", "ABEV3.SA", "R$"), ("JBSS3", "JBSS3.SA", "R$")]
    },
    "8 - Crypto e Digital Assets": {
        "tag": "Digital Assets",
        "assets": [("BTCUSDT", "BTC-USD", "$"), ("ETHUSDT", "ETH-USD", "$"), ("SOLUSDT", "SOL-USD", "$"), ("BNBUSDT", "BNB-USD", "$")]
    }
}

MACRO_BENCHMARKS = [
    {"key": "SPX", "ticker": "^GSPC", "label": "1. S&P 500 / SPX", "unit": "pts", "prefix": "", "badge": "Direct API"},
    {"key": "IBOV", "ticker": "^BVSP", "label": "2. Ibovespa / IBOV", "unit": "pts", "prefix": "", "badge": "Direct API"},
    {"key": "BRENT", "ticker": "BZ=F", "label": "3. Petróleo Brent", "unit": "USD", "prefix": "$ ", "badge": "Direct API"},
    {"key": "GOLD", "ticker": "GC=F", "label": "4. Ouro Spot", "unit": "USD", "prefix": "$ ", "badge": "Direct API"},
    {"key": "USDBRL", "ticker": "BRL=X", "label": "5. USD / BRL / Dólar Real", "unit": "pts", "prefix": "R$ ", "badge": "Direct API"}
]

CATEGORIES_CRYPTO = {
    "1 - ETFs": {
        "tag": "ETFs",
        "assets": [("IBIT (BlackRock)", "IBIT", "$"), ("FBTC (Fidelity)", "FBTC", "$"), ("ETHA (Ethereum)", "ETHA", "$"), ("BITO (Futures)", "BITO", "$")]
    },
    "2 - Treasury": {
        "tag": "Treasury",
        "assets": [("MicroStrategy", "MSTR", "$"), ("Marathon Digital", "MARA", "$"), ("Riot Platforms", "RIOT", "$"), ("Coinbase Global", "COIN", "$")]
    },
    "3 - Mineração e Hashrate": {
        "tag": "Mining",
        "assets": [("CleanSpark", "CLSK", "$"), ("Hut 8", "HUT", "$"), ("Bitfarms", "BITF", "$"), ("Iris Energy", "IREN", "$")]
    },
    "4 - Volume Spot (24 hs)": {
        "tag": "Spot Vol",
        "assets": [("BTCUSDT", "BTC-USD", "$"), ("ETHUSDT", "ETH-USD", "$"), ("SOLUSDT", "SOL-USD", "$"), ("BNBUSDT", "BNB-USD", "$")]
    },
    "5 - Volume Futuros (24 hs)": {
        "tag": "Derivatives",
        "assets": [("BTC Perp", "BTC-USD", "$"), ("ETH Perp", "ETH-USD", "$"), ("SOL Perp", "SOL-USD", "$"), ("BNB Perp", "BNB-USD", "$")]
    },
    "6 - Open Interest": {
        "tag": "Open Interest",
        "assets": [("BTC OI Base", "BTC-USD", "$"), ("ETH OI Base", "ETH-USD", "$"), ("SOL OI Base", "SOL-USD", "$"), ("AVAX OI Base", "AVAX-USD", "$")]
    },
    "7 - DeFi e Layer 1s": {
        "tag": "DeFi & L1",
        "assets": [("UNI (Uniswap)", "UNI7083-USD", "$"), ("AAVE (Aave)", "AAVE-USD", "$"), ("LINK (Chainlink)", "LINK-USD", "$"), ("AVAX (Avalanche)", "AVAX-USD", "$")]
    },
    "8 - Stablecoins": {
        "tag": "Stablecoins",
        "assets": [("USDT / USD", "USDT-USD", "$"), ("USDC / USD", "USDC-USD", "$"), ("USDT / BRL", "BRL=X", "R$"), ("DAI / USD", "DAI-USD", "$")]
    }
}

CRYPTO_BENCHMARKS = [
    {"key": "BTC", "ticker": "BTC-USD", "label": "1. Bitcoin / BTC", "prefix": "$ ", "badge": "Direct API"},
    {"key": "ETH", "ticker": "ETH-USD", "label": "2. Ethereum / ETH", "prefix": "$ ", "badge": "Direct API"},
    {"key": "BTC_D", "type": "global_api", "sub_key": "btc_d", "label": "3. Bitcoin Dominance / BTC.D", "badge": "CoinGecko API"},
    {"key": "USDT_D", "type": "global_api", "sub_key": "usdt_d", "label": "4. Tether Dominance / USDT.D", "badge": "CoinGecko API"},
    {"key": "FEAR_GREED", "type": "fng_api", "label": "5. Bitcoin Fear & Greed Index", "badge": "Alternative.me API"}
]

# -----------------------------------------------------------------------------
# FUNÇÕES AUXILIARES E DE INGESTÃO
# -----------------------------------------------------------------------------
def fmt_num(val, dec=2):
    if val is None or pd.isna(val) or val == 0.0:
        return "--"
    s = f"{val:,.{dec}f}"
    return s.replace(",", "X").replace(".", ",").replace("X", ".")

def fmt_pct(val):
    if val is None or pd.isna(val):
        return "--"
    sign = "+" if val > 0 else ""
    return f"{sign}{val:.2f}%".replace(".", ",")

def generate_pdf_report(text_content, company, timestamp):
    try:
        from reportlab.lib.pagesizes import letter
        from reportlab.pdfgen import canvas
        buffer = io.BytesIO()
        c = canvas.Canvas(buffer, pagesize=letter)
        width, height = letter
        
        c.drawString(50, height - 50, f"=== {company} ===")
        c.drawString(50, height - 70, f"Gerado em: {timestamp}")
        
        y = height - 100
        for line in text_content.split("\n"):
            if y < 50:
                c.showPage()
                y = height - 50
            c.drawString(50, y, line[:90])
            y = y - 15
        c.save()
        buffer.seek(0)
        return buffer.getvalue()
    except Exception:
        return text_content.encode('utf-8')

HTTP_TIMEOUT = 3
MAX_RETRY_DELAY = 2
PROVIDER_FAILURE_LIMIT = 2
PROVIDER_COOLDOWN = 60
_provider_failures = {}
_provider_lock = Lock()
_last_good = {}

CRYPTO_IDS = {
    "BTC-USD": "bitcoin", "ETH-USD": "ethereum", "SOL-USD": "solana",
    "BNB-USD": "binancecoin", "AVAX-USD": "avalanche-2", "UNI-USD": "uniswap",
    "UNI7083-USD": "uniswap", "AAVE-USD": "aave", "LINK-USD": "chainlink",
    "USDT-USD": "tether", "USDC-USD": "usd-coin", "DAI-USD": "dai",
}
BINANCE_PAIRS = {symbol: symbol.replace("-", "") for symbol in CRYPTO_IDS if symbol not in {"DAI-USD", "UNI7083-USD"}}
BINANCE_PAIRS["UNI7083-USD"] = "UNIUSD"
BRAPI_PUBLIC_SYMBOLS = {"PETR4.SA", "MGLU3.SA", "VALE3.SA", "ITUB4.SA"}


def _provider_ready(provider):
    with _provider_lock:
        return time.monotonic() >= _provider_failures.get(provider, (0, 0))[1]


def _provider_failed(provider):
    with _provider_lock:
        count, until = _provider_failures.get(provider, (0, 0))
        now = time.monotonic()
        if until and now >= until:
            count = 0
        count += 1
        _provider_failures[provider] = (count, now + PROVIDER_COOLDOWN if count >= PROVIDER_FAILURE_LIMIT else 0)


def _provider_succeeded(provider):
    with _provider_lock:
        _provider_failures.pop(provider, None)


def _retry_delay(value):
    if value:
        try:
            seconds = float(value)
        except ValueError:
            try:
                seconds = parsedate_to_datetime(value).timestamp() - time.time()
            except (TypeError, ValueError, OverflowError):
                seconds = 0.25
        if math.isfinite(seconds):
            return min(MAX_RETRY_DELAY, max(0, seconds))
    return 0.25


def fetch_provider_json(provider, url, *, params=None, headers=None, response_type=dict):
    if not _provider_ready(provider):
        return None
    for attempt in range(2):
        delay = None
        try:
            response = requests.get(url, params=params, headers=headers, timeout=HTTP_TIMEOUT)
            if response.ok:
                data = response.json()
                if isinstance(data, response_type):
                    _provider_succeeded(provider)
                    return data
                break
            if response.status_code == 429 or 500 <= response.status_code < 600:
                delay = _retry_delay(response.headers.get("Retry-After"))
            elif response.status_code in (401, 403, 451):
                break
            else:
                return None
        except (requests.Timeout, requests.ConnectionError):
            delay = _retry_delay(None)
        except (requests.RequestException, ValueError):
            break
        if attempt or delay is None:
            break
        time.sleep(delay)
    _provider_failed(provider)
    return None


def _number(value):
    try:
        number = float(value)
        return number if math.isfinite(number) else None
    except (TypeError, ValueError, OverflowError):
        return None


def _object(value):
    return value if isinstance(value, dict) else {}


def _rows(value):
    return [row for row in value if isinstance(row, dict)] if isinstance(value, list) else []


def _as_of(value, unit="s", *, date_only=False):
    try:
        number = _number(value)
        timestamp = (pd.Timestamp(number, unit=unit, tz="UTC") if number is not None
                     else pd.to_datetime(value, utc=not date_only))
        if pd.notna(timestamp):
            return timestamp.date().isoformat() if date_only else timestamp.isoformat()
    except (TypeError, ValueError, OverflowError, AttributeError):
        pass
    return _utc_now()


def _quote(price, change, source, timestamp=None, *, unit="s", date_only=False):
    price = _number(price)
    if price is not None and price > 0:
        return {"price": price, "change": _number(change), "source": source, "stale": False,
                "as_of": _as_of(timestamp, unit, date_only=date_only)}
    return None


def with_last_good(key, value):
    if value is not None:
        _last_good[key] = dict(value, stale=False)
        return dict(value, stale=False)
    if key in _last_good:
        return dict(_last_good[key], stale=True)
    return None


def download_yahoo(tickers, **kwargs):
    provider = "Yahoo Finance"
    if not _provider_ready(provider):
        return None
    try:
        data = yf.download(tickers, progress=False, timeout=HTTP_TIMEOUT, threads=4, **kwargs)
        if data is not None and not data.dropna(how="all").empty:
            _provider_succeeded(provider)
            return data
    except Exception:
        pass
    _provider_failed(provider)
    return None


def _yahoo_quotes(symbols):
    aliases = {symbol: "UNI7083-USD" if symbol == "UNI-USD" else symbol for symbol in symbols}
    tickers = list(dict.fromkeys(aliases.values()))
    data = download_yahoo(tickers, period="5d", interval="1d", group_by="ticker")
    quotes = {}
    if data is None:
        return quotes
    for symbol, ticker in aliases.items():
        frame = data.get(ticker) if isinstance(data.columns, pd.MultiIndex) else data if len(tickers) == 1 else None
        if frame is None or "Close" not in frame:
            continue
        close = frame["Close"].dropna()
        if not close.empty:
            price = _number(close.iloc[-1])
            prev = _number(close.iloc[-2]) if len(close) >= 2 else None
            change = (price / prev - 1) * 100 if price and prev and prev > 0 else None
            quote = _quote(price, change, "Yahoo Finance", close.index[-1], date_only=True)
            if quote:
                quotes[symbol] = quote
    return quotes


def fetch_brapi_fallback(failed_symbols, token=""):
    token = token.strip()
    symbols = [symbol for symbol in failed_symbols if token or symbol in BRAPI_PUBLIC_SYMBOLS]
    if not symbols:
        return {}

    def fetch(symbol):
        ticker = symbol.removesuffix(".SA")
        data = fetch_provider_json("BRAPI", f"https://brapi.dev/api/quote/{ticker}",
                                   headers={"Authorization": f"Bearer {token}"} if token else None)
        for row in _rows((data or {}).get("results")):
            if row.get("symbol") == ticker:
                return symbol, _quote(row.get("regularMarketPrice"), row.get("regularMarketChangePercent"),
                                      "BRAPI", row.get("regularMarketTime"))
        return symbol, None

    with ThreadPoolExecutor(max_workers=4) as executor:
        return {symbol: quote for symbol, quote in executor.map(fetch, symbols) if quote}


def _coingecko_quotes(symbols):
    ids = {symbol: CRYPTO_IDS[symbol] for symbol in symbols if symbol in CRYPTO_IDS}
    if not ids:
        return {}
    data = fetch_provider_json(
        "CoinGecko", "https://api.coingecko.com/api/v3/simple/price",
        params={"ids": ",".join(dict.fromkeys(ids.values())), "vs_currencies": "usd",
                "include_24hr_change": "true", "include_last_updated_at": "true"},
    ) or {}
    quotes = {}
    for symbol, coin_id in ids.items():
        row = _object(data.get(coin_id))
        quote = _quote(row.get("usd"), row.get("usd_24h_change"), "CoinGecko", row.get("last_updated_at"))
        if quote:
            quotes[symbol] = quote
    return quotes


def _binance_quotes(symbols):
    pairs = {symbol: BINANCE_PAIRS[symbol] for symbol in symbols if symbol in BINANCE_PAIRS}
    if not pairs:
        return {}
    data = fetch_provider_json(
        "Binance.US", "https://api.binance.us/api/v3/ticker/24hr",
        params={"symbols": json.dumps(list(dict.fromkeys(pairs.values())), separators=(",", ":"))},
        response_type=list,
    )
    by_pair = {row["symbol"]: row for row in _rows(data) if isinstance(row.get("symbol"), str)}
    quotes = {}
    for symbol, pair in pairs.items():
        row = by_pair.get(pair, {})
        quote = _quote(row.get("lastPrice"), row.get("priceChangePercent"),
                       "Binance.US", row.get("closeTime"), unit="ms")
        if quote:
            quotes[symbol] = quote
    return quotes


def _fx_pairs(symbols):
    pairs = {}
    for symbol in symbols:
        match = re.fullmatch(r"([A-Z]{3})?([A-Z]{3})=X", symbol)
        if match:
            base, target = match.groups()
            pairs[symbol] = (base or "USD", target)
    return pairs


def _awesome_quotes(symbols):
    pairs = _fx_pairs(symbols)
    if not pairs:
        return {}
    tickers = ",".join("-".join(pair) for pair in dict.fromkeys(pairs.values()))
    data = fetch_provider_json("AwesomeAPI", f"https://economia.awesomeapi.com.br/json/last/{tickers}") or {}
    quotes = {}
    for symbol, pair in pairs.items():
        row = _object(data.get("".join(pair)))
        quote = _quote(row.get("bid"), row.get("pctChange"), "AwesomeAPI", row.get("timestamp"))
        if quote:
            quotes[symbol] = quote
    return quotes


def _frankfurter_quotes(symbols):
    pairs = _fx_pairs(symbols)
    quotes = {}
    for base in dict.fromkeys(pair[0] for pair in pairs.values()):
        targets = {symbol: target for symbol, (origin, target) in pairs.items() if origin == base}
        data = fetch_provider_json(
            "Frankfurter", "https://api.frankfurter.dev/v1/latest",
            params={"base": base, "symbols": ",".join(dict.fromkeys(targets.values()))},
        ) or {}
        for symbol, target in targets.items():
            quote = _quote(_object(data.get("rates")).get(target), None, "Frankfurter", data.get("date"), date_only=True)
            if quote:
                quotes[symbol] = quote
    return quotes


def fetch_realtime_quotes(symbols_tuple, brapi_token=""):
    symbols = tuple(dict.fromkeys(symbols_tuple))
    if not symbols:
        return {}
    quotes = _yahoo_quotes(symbols)
    for fallback in (_coingecko_quotes, _binance_quotes, _awesome_quotes, _frankfurter_quotes):
        quotes.update(fallback([symbol for symbol in symbols if symbol not in quotes]))
    b3 = [symbol for symbol in symbols if symbol not in quotes and symbol.endswith(".SA")]
    quotes.update(fetch_brapi_fallback(b3, token=brapi_token))
    unavailable = {"price": 0.0, "change": None, "source": "Unavailable", "stale": False, "as_of": None}
    return {symbol: with_last_good(("quote", symbol), quotes.get(symbol)) or unavailable.copy() for symbol in symbols}


def _indicator(key, value, source, timestamp, *, classification=None):
    value = _number(value)
    current = None
    if value is not None and 0 <= value <= 100:
        current = {"price": value, "change": None, "source": source,
                   "as_of": _as_of(timestamp), "classification": classification}
    return with_last_good(("indicator", key), current)


def fetch_btc_fng():
    data = fetch_provider_json("Alternative.me", "https://api.alternative.me/fng/") or {}
    rows = _rows(data.get("data"))
    row = rows[0] if rows else {}
    return _indicator("FEAR_GREED", row.get("value"), "Alternative.me", row.get("timestamp"),
                      classification=row.get("value_classification"))


def fetch_global_crypto_data():
    gecko = fetch_provider_json("CoinGecko", "https://api.coingecko.com/api/v3/global") or {}
    global_data = _object(gecko.get("data"))
    shares = _object(global_data.get("market_cap_percentage"))
    values = {key: _number(shares.get(coin)) for key, coin in (("BTC_D", "btc"), ("USDT_D", "usdt"))}
    sources = {key: ("CoinGecko", global_data.get("updated_at")) for key in values}
    missing = [key for key, value in values.items() if value is None or not 0 <= value <= 100]
    if missing:
        paprika = fetch_provider_json("CoinPaprika", "https://api.coinpaprika.com/v1/global") or {}
        for key in missing:
            sources[key] = ("CoinPaprika", paprika.get("last_updated"))
            if key == "BTC_D":
                values[key] = paprika.get("bitcoin_dominance_percentage")
            elif (total := _number(paprika.get("market_cap_usd"))) and total > 0:
                ticker = fetch_provider_json("CoinPaprika", "https://api.coinpaprika.com/v1/tickers/usdt-tether") or {}
                cap = _number(_object(_object(ticker.get("quotes")).get("USD")).get("market_cap"))
                values[key] = 100 * cap / total if cap is not None else None
    return {key: _indicator(key, value, *sources[key]) for key, value in values.items()}


# -----------------------------------------------------------------------------
# OMNI RESEARCH ENGINE - API FLASK
# -----------------------------------------------------------------------------
try:
    from flask_cors import CORS
except ImportError:
    CORS = None

app = Flask(__name__)
app.config["JSON_SORT_KEYS"] = False
DEFAULT_CORS_ORIGINS = "http://localhost:8501,http://127.0.0.1:8501"


def _cors_origins():
    raw = os.getenv("OMNI_CORS_ORIGINS", DEFAULT_CORS_ORIGINS)
    origins = [origin.strip() for origin in raw.split(",") if origin.strip()]
    if "*" in origins:
        app.logger.warning("Ignoring wildcard '*' in OMNI_CORS_ORIGINS; list explicit origins instead.")
        origins = [origin for origin in origins if origin != "*"]
    return origins


if CORS:
    CORS(app, resources={r"/api/*": {"origins": _cors_origins()}})

CACHE_TTL = int(os.getenv("OMNI_CACHE_TTL", "60"))
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DASHBOARD_DIR = os.getenv("OMNI_DASHBOARD_DIR", BASE_DIR)
DASHBOARD_FILE = "Omnidashboard.html"
CRM_MAX_FIELD_LENGTH = 2000
CRM_MAX_PAYLOAD_BYTES = 64 * 1024
_market_cache = {}


def _utc_now():
    return datetime.now(timezone.utc).isoformat()


def _module_name(value):
    return "crypto" if str(value or "tradfi").lower() == "crypto" else "tradfi"


def _module_catalog(module):
    source = CATEGORIES_CRYPTO if module == "crypto" else {
        key: value for key, value in CATEGORIES_TRADFI.items()
        if "Crypto" not in key and "Digital" not in value.get("tag", "")
    }
    categories = []
    for category, data in source.items():
        assets = []
        for item in data.get("assets", []):
            name, symbol = item[0], item[1]
            assets.append((name, symbol))
        categories.append((category, assets))
    return categories


def _quote_payload(name, symbol, quote, timestamp, source, status, error=None, sparkline=None):
    change = quote.get("change")
    as_of = quote.get("as_of")
    return {
        "name": name, "symbol": symbol, "price": quote.get("price", 0.0),
        "changePercent": change if change is not None or symbol in {"BTC_D", "USDT_D", "FEAR_GREED"} else 0.0,
        "hasChange": change is not None,
        "assetClass": "crypto" if ("-USD" in symbol or symbol in {"BTC-USD", "ETH-USD"}) else "equity",
        "source": source, "dataStatus": status, "isStale": status != "live", "stale": status == "stale",
        "timestamp": as_of or timestamp, "as_of": as_of, "sparkline": sparkline or [], "error": error,
    }


def _market_row(name, symbol, quote, timestamp, *, indicator=False):
    quote = quote or {}
    status = ("stale" if quote.get("stale") else "live") if quote.get("source") not in (None, "Unavailable") else "unavailable"
    row = _quote_payload(name, symbol, quote, timestamp, quote.get("source", "Unavailable"), status)
    if indicator:
        row["assetClass"] = "crypto"
        if status == "unavailable":
            row["price"] = None
    return row


def build_market_overview(module, categories=None):
    if categories is None:
        categories = _module_catalog(module)
    benchmark_defs = MACRO_BENCHMARKS if module == "tradfi" else CRYPTO_BENCHMARKS
    symbols = tuple(dict.fromkeys(
        [symbol for _, items in categories for _, symbol in items]
        + [item["ticker"] for item in benchmark_defs if "ticker" in item]
    ))
    raw_quotes = fetch_realtime_quotes(symbols, brapi_token=os.getenv("BRAPI_TOKEN", ""))
    indicators = {}
    if module == "crypto":
        indicators = fetch_global_crypto_data()
        indicators["FEAR_GREED"] = fetch_btc_fng()
    timestamp = _utc_now()
    assets = [_market_row(name, symbol, raw_quotes.get(symbol), timestamp)
              for _, items in categories for name, symbol in items]
    benchmarks = []
    metrics = []
    for definition in benchmark_defs:
        key = definition["key"]
        symbol = definition.get("ticker", key)
        is_indicator = "ticker" not in definition
        quote = indicators.get(key) if is_indicator else raw_quotes.get(symbol)
        row = _market_row(definition["label"], symbol, quote, timestamp, indicator=is_indicator)
        benchmarks.append(row)
        value = "NO DATA"
        change = f"{row['changePercent']:+.2f}%" if row["hasChange"] else "—"
        if row["dataStatus"] != "unavailable":
            if key == "FEAR_GREED":
                value = f"{row['price']:.0f} / 100"
                classification = quote.get("classification")
                if classification:
                    change = f"Sentiment: {classification}"
            elif is_indicator:
                value = f"{row['price']:.2f}%"
            else:
                value = f"{definition.get('prefix', '')}{row['price']:,.2f}"
        metrics.append(dict(row, label=row["name"], value=value, change=change,
                            changeValue=row["changePercent"] if row["hasChange"] else None,
                            ticker={"BTC_D": "BTC.D", "USDT_D": "USDT.D"}.get(key, symbol), key=key))
    all_quotes = assets + benchmarks
    available = [item for item in all_quotes if item["dataStatus"] != "unavailable"]
    live = sum(item["dataStatus"] == "live" for item in available)
    stale = len(available) - live
    missing = len(all_quotes) - len(available)
    status = ("unavailable" if not available else "stale" if not live
              else "partial" if stale or missing else "live")
    sources = sorted({item["source"] for item in available})
    errors = []
    if missing:
        errors.append(f"{missing} market entries unavailable.")
    if stale:
        errors.append(f"{stale} market entries use last-known-good data.")
    overview = {
        "module": module, "asOf": timestamp,
        "source": " / ".join(sources) or "Unavailable",
        "dataStatus": status, "coverageStatus": status,
        "isStale": status != "live", "assets": all_quotes,
        "categories": [{"name": name, "assets": [{"name": n, "symbol": s} for n, s in items]} for name, items in categories],
        "benchmarks": benchmarks, "metrics": metrics,
        "kpis": {"advancing": sum(x["hasChange"] and x["changePercent"] > 0 for x in available),
                 "declining": sum(x["hasChange"] and x["changePercent"] < 0 for x in available),
                 "total": len(all_quotes), "available": len(available),
                 "live": live, "stale": stale, "unavailable": missing},
        "errors": errors,
    }
    return overview, raw_quotes


def _load_overview(module, force=False):
    module = _module_name(module)
    cached = _market_cache.get(module)
    if cached and not force and time.monotonic() - cached["created"] < CACHE_TTL:
        return cached["data"]
    overview, _ = build_market_overview(module)
    now = time.monotonic()
    _market_cache[module] = {"created": now, "data": overview}
    return overview


def _report_text(module, selected_symbols=None):
    overview = _load_overview(module)
    selected = set(selected_symbols or [])
    assets = [x for x in overview["assets"] if not selected or x["symbol"] in selected]
    lines = [f"=== OMNI {module.upper()} REPORT ===", "Emissor: OMNIRESEARCH Engine | Modo: pesquisa e educação financeira", f"Gerado em: {overview['asOf']}", f"Status dos dados: {overview['dataStatus']}", "", "--- COTAÇÕES NORMALIZADAS ---"]
    for item in assets:
        price = fmt_num(item["price"]) if item["dataStatus"] != "unavailable" else "--"
        if item["symbol"] == "FEAR_GREED" and item["price"] is not None:
            price = f"{item['price']:.0f} / 100"
        elif item["symbol"] in {"BTC_D", "USDT_D"} and item["price"] is not None:
            price = f"{item['price']:.2f}%"
        change = fmt_pct(item["changePercent"]) if item["hasChange"] else "--"
        lines.append(f"{item['name']} ({item['symbol']}): {price} | {change} | {item['source']} | {item['dataStatus']}")
    lines += ["", f"Fontes: {overview['source']}", f"Amplitude: {overview['kpis']['advancing']} altas / {overview['kpis']['declining']} baixas"]
    if overview.get("errors"):
        lines += ["", "Avisos:"] + [f"- {error}" for error in overview["errors"]]
    return "\n".join(lines)


@app.get("/api/health")
def health():
    return jsonify({"ok": True, "service": "omni-research-engine", "timestamp": _utc_now()})


@app.get("/api/market/overview")
def market_overview():
    return jsonify(_load_overview(request.args.get("module"), request.args.get("refresh") == "1"))


@app.post("/api/market/refresh")
def market_refresh():
    payload = request.get_json(silent=True) or {}
    return jsonify(_load_overview(payload.get("module"), force=True))


@app.post("/api/report")
def create_report():
    payload = request.get_json(silent=True) or {}
    module = _module_name(payload.get("module"))
    return jsonify({"ok": True, "module": module, "generatedAt": _utc_now(), "content": _report_text(module, payload.get("symbols"))})


@app.post("/api/report/pdf")
def report_pdf():
    payload = request.get_json(silent=True) or {}
    module = _module_name(payload.get("module"))
    return Response(generate_pdf_report(_report_text(module, payload.get("symbols")), f"OMNI {module.upper()} REPORT", _utc_now()), mimetype="application/pdf", headers={"Content-Disposition": f"attachment; filename=OMNI_Report_{module}.pdf"})


@app.post("/api/agents/run")
def run_agent():
    payload = request.get_json(silent=True) or {}
    module = _module_name(payload.get("module"))
    asset, agent, tone = payload.get("asset", ""), payload.get("agent", "script"), payload.get("tone", "Institucional / B2B")
    return jsonify({"ok": True, "status": "queued_for_review", "agent": agent, "module": module, "asset": asset, "tone": tone, "output": _report_text(module, [asset] if asset else None), "generatedAt": _utc_now()})


def _crm_push_authorized():
    expected = os.getenv("OMNI_CRM_PUSH_TOKEN", "").strip()
    if not expected:
        return None
    auth = request.headers.get("Authorization", "")
    provided = auth[7:].strip() if auth.lower().startswith("bearer ") else request.headers.get("X-Omni-Token", "").strip()
    return bool(provided) and hmac.compare_digest(provided.encode(), expected.encode())


def _validate_crm_payload(payload):
    if not isinstance(payload, dict):
        return None, "Payload must be a JSON object."
    if "dispatch" in payload and not isinstance(payload["dispatch"], bool):
        return None, "'dispatch' must be a boolean."
    clean = {}
    for key, value in payload.items():
        if not isinstance(key, str) or len(key) > 100:
            return None, "Payload keys must be strings of at most 100 characters."
        if isinstance(value, str) and len(value) > CRM_MAX_FIELD_LENGTH:
            return None, f"Field '{key}' exceeds {CRM_MAX_FIELD_LENGTH} characters."
        if not isinstance(value, (str, int, float, bool, list, dict)) and value is not None:
            return None, f"Field '{key}' has an unsupported type."
        clean[key] = value
    return clean, None


@app.post("/api/crm/push")
def crm_push():
    authorized = _crm_push_authorized()
    if authorized is None:
        return jsonify({"ok": False, "error": "CRM push is disabled: OMNI_CRM_PUSH_TOKEN is not configured."}), 503
    if not authorized:
        return jsonify({"ok": False, "error": "Unauthorized."}), 401
    request.max_content_length = CRM_MAX_PAYLOAD_BYTES
    if not request.is_json:
        return jsonify({"ok": False, "error": "Content-Type must be application/json."}), 415
    payload, error = _validate_crm_payload(request.get_json(silent=True))
    if error:
        return jsonify({"ok": False, "error": error}), 400
    webhook = os.getenv("OMNI_CRM_WEBHOOK", "").strip()
    crm_api_key = os.getenv("OMNI_CRM_API_KEY", "").strip()
    result = {"ok": True, "status": "preview", "message": "CRM payload prepared; no external request was sent.", "payload": payload}
    if webhook and payload.get("dispatch") is True:
        if crm_api_key and not webhook.lower().startswith("https://"):
            return jsonify({"ok": False, "error": "OMNI_CRM_WEBHOOK must use https when OMNI_CRM_API_KEY is set."}), 500
        headers = {"Authorization": f"Bearer {crm_api_key}"} if crm_api_key else {}
        try:
            response = requests.post(webhook, json=payload, headers=headers, timeout=8)
            result.update({"status": "sent" if response.ok else "error", "httpStatus": response.status_code})
        except Exception:
            app.logger.exception("CRM webhook dispatch failed")
            result.update({"ok": False, "status": "error", "message": "CRM webhook dispatch failed."})
    return jsonify(result)


@app.errorhandler(Exception)
def handle_error(error):
    if isinstance(error, HTTPException):
        response = error.get_response()
        response.set_data(json.dumps({"ok": False, "error": error.name}))
        response.content_type = "application/json"
        return response
    app.logger.exception("Unhandled API error")
    return jsonify({"ok": False, "error": "Internal server error."}), 500


@app.get("/")
def dashboard():
    if os.path.isfile(os.path.join(DASHBOARD_DIR, DASHBOARD_FILE)):
        return send_from_directory(DASHBOARD_DIR, DASHBOARD_FILE)
    return jsonify({"ok": True, "service": "omni-research-engine", "message": f"{DASHBOARD_FILE} not found; API is available under /api.", "health": "/api/health"})


if __name__ == "__main__":
    app.run(host=os.getenv("OMNI_HOST", "0.0.0.0"), port=int(os.getenv("PORT", "5000")), debug=os.getenv("FLASK_DEBUG", "0") == "1")
