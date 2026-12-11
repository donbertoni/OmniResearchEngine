import json
import os
import shutil
import subprocess
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

import pandas as pd
import requests
import streamlit as st
from streamlit.testing.v1 import AppTest

import backend


def response(status, payload=None, retry_after=None):
    return Mock(status_code=status, ok=status < 400,
                headers={"Retry-After": retry_after} if retry_after else {},
                json=Mock(return_value=payload))


class MarketFallbackTests(unittest.TestCase):
    def setUp(self):
        for cache in (backend._last_good, backend._market_cache, backend._provider_failures):
            cache.clear()
            self.addCleanup(cache.clear)
        for target in ("backend.requests.get", "backend.yf.download"):
            patcher = patch(target)
            mock = patcher.start()
            self.addCleanup(patcher.stop)
            setattr(self, target.rsplit(".", 1)[-1], mock)
        self.sleep = Mock()
        clock = patch("backend.time", SimpleNamespace(
            sleep=self.sleep, monotonic=backend.time.monotonic, time=backend.time.time,
        ))
        clock.start()
        self.addCleanup(clock.stop)
        self.addCleanup(st.cache_data.clear)
        self.download.return_value = pd.DataFrame()
        self.get.return_value = response(404)

    def test_http_retries_timeout_5xx_and_429_with_capped_delay(self):
        self.get.side_effect = [
            requests.Timeout(), response(200, {"value": 1}),
            response(503), response(200, {"value": 2}),
            response(429, retry_after="60"), response(200, {"value": 3}),
        ]
        for value in (1, 2, 3):
            self.assertEqual(backend.fetch_provider_json("provider", "https://example.test"), {"value": value})
        self.assertEqual([call.args[0] for call in self.sleep.call_args_list], [0.25, 0.25, 2])
        self.assertTrue(all(call.kwargs["timeout"] == 3 for call in self.get.call_args_list))

    def test_http_cooldown_skips_only_failing_provider_and_recovers(self):
        self.get.return_value = response(503)
        with patch("backend.time.monotonic", return_value=100) as clock:
            for _ in range(3):
                self.assertIsNone(backend.fetch_provider_json("limited", "https://example.test"))
            self.assertEqual(self.get.call_count, 4)
            self.get.return_value = response(200, {})
            self.assertEqual(backend.fetch_provider_json("healthy", "https://example.test"), {})
            clock.return_value = 160
            self.assertEqual(backend.fetch_provider_json("limited", "https://example.test"), {})
            self.assertNotIn("limited", backend._provider_failures)

    def test_independent_fallback_order_and_provenance(self):
        date = 1700000000
        self.get.side_effect = [
            response(200, {"bitcoin": {"usd": 50000, "usd_24h_change": 0, "last_updated_at": date}}),
            response(200, [{"symbol": "ETHUSD", "lastPrice": "2000", "priceChangePercent": "1", "closeTime": date * 1000}]),
            response(200, {"USDBRL": {"bid": "5", "timestamp": str(date)}}),
            response(200, {"rates": {"USD": 1.12}, "date": "2023-11-13"}),
            response(200, {"results": [{"symbol": "HGLG11", "regularMarketPrice": 150, "regularMarketTime": date}]}),
        ]
        quotes = backend.fetch_realtime_quotes(
            ("BTC-USD", "ETH-USD", "BRL=X", "EURUSD=X", "HGLG11.SA", "NVDA"), brapi_token="free-token",
        )
        self.download.assert_called_once()
        self.assertEqual(self.download.call_args.kwargs["threads"], 4)
        urls = [call.args[0] for call in self.get.call_args_list]
        self.assertEqual(urls, [
            "https://api.coingecko.com/api/v3/simple/price", "https://api.binance.us/api/v3/ticker/24hr",
            "https://economia.awesomeapi.com.br/json/last/USD-BRL,EUR-USD", "https://api.frankfurter.dev/v1/latest",
            "https://brapi.dev/api/quote/HGLG11",
        ])
        self.assertEqual(json.loads(self.get.call_args_list[1].kwargs["params"]["symbols"]), ["ETHUSD"])
        self.assertEqual(self.get.call_args_list[3].kwargs["params"], {"base": "EUR", "symbols": "USD"})
        self.assertEqual(self.get.call_args.kwargs["headers"], {"Authorization": "Bearer free-token"})
        self.assertEqual([q["source"] for q in quotes.values()],
                         ["CoinGecko", "Binance.US", "AwesomeAPI", "Frankfurter", "BRAPI", "Unavailable"])
        self.assertEqual(quotes["BTC-USD"]["change"], 0)
        self.assertEqual(quotes["BTC-USD"]["as_of"], "2023-11-14T22:13:20+00:00")
        self.assertEqual(quotes["ETH-USD"]["as_of"], quotes["BTC-USD"]["as_of"])
        self.assertIsNone(quotes["EURUSD=X"]["change"])
        self.assertEqual(quotes["EURUSD=X"]["as_of"], "2023-11-13")

    def test_yahoo_success_skips_fallback_and_failures_preserve_last_good(self):
        self.download.return_value = pd.DataFrame(
            {("BTC-USD", "Close"): [95, 100]}, index=pd.to_datetime(["2024-01-01", "2024-01-02"]),
        )
        live = backend.fetch_realtime_quotes(("BTC-USD",))["BTC-USD"]
        self.assertEqual(live["source"], "Yahoo Finance")
        self.assertEqual(live["as_of"], "2024-01-02")
        self.assertFalse(live["stale"])
        self.get.assert_not_called()
        self.download.return_value = pd.DataFrame()
        for _ in range(3):
            stale = backend.fetch_realtime_quotes(("BTC-USD",))["BTC-USD"]
            self.assertEqual(stale, dict(live, stale=True))

    def test_daily_quote_preserves_provider_calendar_date(self):
        timestamp = pd.Timestamp("2024-01-02 00:00", tz="Asia/Tokyo")
        self.download.return_value = pd.DataFrame({("BTC-USD", "Close"): [100]}, index=[timestamp])
        self.assertEqual(backend.fetch_realtime_quotes(("BTC-USD",))["BTC-USD"]["as_of"], "2024-01-02")

    def test_dominance_fallback_and_indicator_cache(self):
        self.get.side_effect = [
            response(200, {"data": {"market_cap_percentage": {"btc": 51}, "updated_at": 1700000000}}),
            response(200, {"bitcoin_dominance_percentage": 52, "market_cap_usd": 1000, "last_updated": 1700000000}),
            response(200, {"quotes": {"USD": {"market_cap": 45}}}),
            response(200, {"data": [{"value": "0", "value_classification": "Extreme Fear", "timestamp": "1700000000"}]}),
            response(404), response(404), response(404),
        ]
        dominance = backend.fetch_global_crypto_data()
        self.assertEqual(dominance["BTC_D"]["source"], "CoinGecko")
        self.assertEqual(dominance["USDT_D"]["source"], "CoinPaprika")
        self.assertEqual(dominance["USDT_D"]["price"], 4.5)
        self.assertIsNone(dominance["USDT_D"]["change"])
        sentiment = backend.fetch_btc_fng()
        self.assertEqual(sentiment["price"], 0)
        self.assertEqual(sentiment["classification"], "Extreme Fear")
        self.assertEqual(backend.fetch_global_crypto_data()["USDT_D"], dict(dominance["USDT_D"], stale=True))
        self.assertEqual(backend.fetch_btc_fng(), dict(sentiment, stale=True))

    def test_flask_coverage_and_benchmark_contract(self):
        client = backend.app.test_client()
        cold = client.get("/api/market/overview?module=crypto").get_json()
        self.assertEqual(cold["coverageStatus"], "unavailable")
        benchmarks = {row["symbol"]: row for row in cold["benchmarks"]}
        self.assertEqual(set(benchmarks), {"BTC-USD", "ETH-USD", "BTC_D", "USDT_D", "FEAR_GREED"})
        self.assertIsNone(benchmarks["BTC_D"]["price"])
        self.assertIsNone(benchmarks["BTC_D"]["changePercent"])
        self.download.return_value = pd.DataFrame(
            {("BTC-USD", "Close"): [99, 100]}, index=pd.to_datetime(["2024-01-01", "2024-01-02"]),
        )
        partial = client.post("/api/market/refresh", json={"module": "crypto"}).get_json()
        self.assertEqual(partial["coverageStatus"], "partial")
        self.assertEqual(set(cold), set(partial))
        self.assertTrue(partial["isStale"])
        self.download.return_value = pd.DataFrame()
        stale = client.get("/api/market/overview?module=crypto&refresh=1").get_json()
        self.assertEqual(stale["coverageStatus"], "stale")
        btc = next(row for row in stale["benchmarks"] if row["symbol"] == "BTC-USD")
        self.assertTrue(btc["stale"])
        self.assertEqual(btc["timestamp"], btc["as_of"])
        self.assertEqual(btc["source"], "Yahoo Finance")

    def test_all_rows_available_marks_live_and_reads_free_token(self):
        def quotes(symbols, brapi_token):
            self.assertEqual(brapi_token, "free-token")
            return {symbol: backend._quote(8, None, "BRAPI", 1700000000) for symbol in symbols}

        with patch.dict(backend.os.environ, {"BRAPI_TOKEN": "free-token"}), patch(
            "backend.fetch_realtime_quotes", side_effect=quotes
        ):
            overview, _ = backend.build_market_overview("tradfi", [("FIIs", [("FII", "HGLG11.SA")])])
        self.assertEqual(overview["coverageStatus"], "live")
        self.assertFalse(overview["isStale"])
        self.assertEqual(overview["assets"][0]["symbol"], "HGLG11.SA")
        self.assertFalse(overview["assets"][0]["hasChange"])

    def test_alternate_streamlit_preserves_cached_quote_provenance(self):
        original_time = "2024-01-02T21:00:00+00:00"
        quote = {"price": 100, "change": None, "source": "Yahoo Finance",
                 "as_of": original_time, "stale": True}
        with patch("backend.fetch_realtime_quotes", return_value={"ITUB4.SA": quote, "^GSPC": quote}):
            app = AppTest.from_file(str(Path(__file__).resolve().parents[1] / ".streamlit" / "app.py")).run()
        self.assertFalse(app.exception)
        html = app.get("iframe")[0].proto.srcdoc
        bootstrap = html.split("window.__OMNI_BOOTSTRAP__ = ", 1)[1]
        overview = json.JSONDecoder().raw_decode(bootstrap)[0]["tradfi"]
        self.assertEqual(overview["dataStatus"], "stale")
        self.assertTrue(overview["isStale"])
        for symbol in ("ITUB4.SA", "^GSPC"):
            row = next(row for row in overview["assets"] if row["symbol"] == symbol)
            self.assertEqual((row["dataStatus"], row["source"], row["timestamp"], row["as_of"]),
                             ("stale", "Yahoo Finance", original_time, original_time))
            self.assertTrue(row["stale"])

    def test_alternate_streamlit_imports_backend_without_pythonpath(self):
        repo = Path(__file__).resolve().parents[1]
        subprocess.run(
            [sys.executable, "-I", "-c", """
import sys
from pathlib import Path
from unittest.mock import patch

from streamlit.testing.v1 import AppTest

path = Path(sys.argv[1])
assert str(path.parents[1]) not in sys.path
assert "backend" not in sys.modules
with patch("yfinance.download", return_value=None), patch("requests.get") as get:
    get.return_value.ok = False
    get.return_value.status_code = 404
    app = AppTest.from_file(str(path)).run()
assert not app.error and not app.exception, list(app.error) + list(app.exception)
assert app.get("iframe")
""", str(repo / ".streamlit" / "app.py")],
            check=True, env={key: value for key, value in os.environ.items() if key != "PYTHONPATH"},
        )

    @unittest.skipUnless(shutil.which("node"), "Node.js is needed to exercise the dashboard JavaScript")
    def test_root_dashboard_distinguishes_partial_stale_and_unavailable(self):
        source = (Path(__file__).resolve().parents[1] / "app.py").read_text()
        script = source.split("      const formatTime =", 1)[1].split("      const quoteFor", 1)[0]
        subprocess.run(["node", "-"], input=r"""
const assert = require("node:assert/strict");
const escapeHtml = String;
""" + "const formatTime =" + script + r"""
assert.equal(formatTime("2024-01-02"), "02/01/2024");
assert.equal(coverageLabel({coverageStatus: "partial", isStale: true}), "PARTIAL");
assert.equal(coverageLabel({coverageStatus: "stale", isStale: true}), "STALE");
assert.equal(coverageLabel({coverageStatus: "unavailable", isStale: true}), "UNAVAILABLE");
const unavailable = statusMarkup({dataStatus: "unavailable", isStale: true}, {}, "TEST");
assert.match(unavailable, />UNAVAILABLE<\/span>/);
assert.doesNotMatch(unavailable, /STALE/);
assert.match(statusMarkup({dataStatus: "stale"}, {}), />STALE<\/span>/);
""", text=True, check=True, env={**os.environ, "TZ": "America/Sao_Paulo"})

    @unittest.skipUnless(shutil.which("node"), "Node.js is needed to exercise the dashboard JavaScript")
    def test_liquidity_header_uses_series_source_and_status(self):
        source = (Path(__file__).resolve().parents[1] / "app.py").read_text()
        self.assertIn('id="heatmap-source"', source)
        script = source.split("      function renderHeatmap()", 1)[1].split("      function brazilHoliday", 1)[0]
        subprocess.run(["node", "-"], input="""
const assert = require("node:assert/strict");
const marketState = {};
const elements = {};
const $ = (selector) => elements[selector] ??= {};
const escapeHtml = String, formatNumber = String, formatTime = String;
""" + "function renderHeatmap()" + script + """
const series = {prices: [100], volumes: [10]};
for (const [overview, expected] of [
    [null, "CONNECTING"],
    [{source: "Yahoo Finance", heatmap: {...series, source: "Deribit"}}, "DERIBIT"],
    [{heatmap: {...series, source: "Deribit", stale: true}}, "DERIBIT · STALE"],
    [{heatmap: {prices: [], source: "Unavailable"}}, "UNAVAILABLE"],
    [{heatmap: {...series, source: "Yahoo Finance"}}, "YAHOO FINANCE"],
]) {
    marketState.data = overview;
    renderHeatmap();
    assert.equal($("#heatmap-source").textContent, "SOURCE · " + expected);
}
""", text=True, check=True)

    @unittest.skipUnless(shutil.which("node"), "Node.js is needed to exercise the dashboard JavaScript")
    def test_alternate_dashboard_labels_partial_coverage_and_only_cached_rows_stale(self):
        script_path = Path(__file__).resolve().parents[1] / ".streamlit" / "app.py"
        app = AppTest.from_file(str(script_path)).run()
        self.assertFalse(app.exception)
        html = app.get("iframe")[0].proto.srcdoc
        helpers = html.split("      const coverageLabel =", 1)[1].split("      const quoteFor", 1)[0]
        render = html.split("      function renderModule()", 1)[1].split("      async function loadMarketData", 1)[0]
        subprocess.run(["node", "-"], input="""
const assert = require("node:assert/strict");
const marketState = {data: {dataStatus: "partial", isStale: true}};
const elements = {};
const $ = (selector) => elements[selector] ??= {classList: {toggle() {}}};
const currentModule = () => "tradfi";
const escapeHtml = String, formatTime = String;
const renderCategories = () => {}, renderMetrics = () => {}, renderReport = () => {}, renderHeatmap = () => {};
""" + "const coverageLabel =" + helpers + "function renderModule()" + render + """
renderModule();
assert.equal($("#health").textContent, "● DATA HEALTH · PARTIAL");
assert.match($("#api-status").innerHTML, /API STATUS · PARTIAL/);
assert.doesNotMatch($("#auto-status").innerHTML, /stale data visible/);
for (const quote of [undefined, {dataStatus: "unavailable", isStale: true}]) {
    const markup = statusMarkup(quote);
    assert.ok(markup.includes(">UNAVAILABLE</span>"));
    assert.ok(!markup.includes("STALE"));
}
assert.ok(statusMarkup({dataStatus: "stale"}).includes(">STALE</span>"));
""", text=True, check=True)
