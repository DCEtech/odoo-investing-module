# Copyright 2026 Daniel Cejudo Echeverry
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
from datetime import date, datetime
from unittest.mock import patch

from odoo import fields
from odoo.tests import BaseCase, TransactionCase, tagged

from ..services.performance import Movement, build_series
from ..services.yfinance_service import YFinanceService
from .common import InvestingUiCase


class TestSeriesEndState(BaseCase):
    def test_holdings_and_valuation_price_on_last_day(self):
        series = build_series(
            [
                Movement(
                    date(2025, 1, 1), "buy", 1, shares=2.0, price=100.0, cash=200.0
                ),
                Movement(date(2025, 1, 1), "buy", 2, shares=1.0, price=50.0, cash=50.0),
                Movement(
                    date(2025, 1, 2), "sell", 2, shares=1.0, price=60.0, cash=60.0
                ),
            ],
            {1: [(date(2025, 1, 2), 120.0)]},
            date(2025, 1, 3),
        )
        self.assertEqual(series.holdings, {1: 2.0})  # asset 2 sold out
        self.assertEqual(
            series.prices, {1: 120.0}
        )  # last close, not the execution price


@tagged("post_install", "-at_install")
class TestLivePriceServer(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.Asset = cls.env["investing.company"]
        cls.btc = cls.Asset.create(
            {
                "name": "Bitcoin",
                "ticker": "BTC-EUR",
                "asset_type": "crypto",
                "crypto_symbol": "BTC",
                "currency": "EUR",
                "current_price": 80000.0,
                "last_update": fields.Datetime.now(),
            }
        )
        cls.etf = cls.Asset.create(
            {
                "name": "ETF",
                "ticker": "EUNL.DE",
                "currency": "EUR",
                "current_price": 100.0,
                "last_update": fields.Datetime.now(),
            }
        )

    def test_live_symbol_only_for_clean_eur_crypto(self):
        self.assertEqual(self.btc.live_symbol, "BTC/EUR")
        self.assertFalse(self.etf.live_symbol)
        weird = self.Asset.create(
            {
                "name": "X",
                "ticker": "X",
                "asset_type": "crypto",
                "crypto_symbol": 'BT"C<x>',
            }
        )
        self.assertFalse(weird.live_symbol)  # never sent to the browser
        usd = self.Asset.create(
            {
                "name": "ETH",
                "ticker": "ETH-USD",
                "asset_type": "crypto",
                "crypto_symbol": "ETH",
                "currency": "USD",
            }
        )
        self.assertFalse(usd.live_symbol)  # Kraken pair is quoted in EUR

    def test_series_lists_crypto_positions_for_live_valuation(self):
        Portfolio = self.env["investing.portfolio"]
        Portfolio._register_buy(self.btc, datetime(2025, 1, 10, 10), 0.5, 40000.0)
        Portfolio._register_buy(self.etf, datetime(2025, 1, 10, 10), 10, 100.0)
        live = self.env["investing.performance"].get_series()["live"]
        self.assertEqual(live, [{"symbol": "BTC/EUR", "shares": 0.5, "price": 40000.0}])

    def test_refresh_updates_price_and_today_point(self):
        today = fields.Date.context_today(self.Asset)
        History = self.env["investing.price.history"]
        History.create({"company_id": self.etf.id, "date": today, "close_price": 99.0})
        prices = {"BTC-EUR": 85000.0, "EUNL.DE": 101.5}
        with patch.object(
            YFinanceService, "get_last_price", side_effect=prices.__getitem__
        ):
            self.Asset._cron_refresh_prices()
        self.assertEqual(self.btc.current_price, 85000.0)
        point = History.search([("company_id", "=", self.btc.id), ("date", "=", today)])
        self.assertEqual(point.close_price, 85000.0)  # created
        point = History.search([("company_id", "=", self.etf.id), ("date", "=", today)])
        self.assertEqual(len(point), 1)
        self.assertEqual(point.close_price, 101.5)  # updated, not duplicated

    def test_refresh_failure_keeps_price_and_continues(self):
        def last_price(ticker):
            if ticker == "BTC-EUR":
                raise ConnectionError("down")
            return 102.0

        with (
            patch.object(YFinanceService, "get_last_price", side_effect=last_price),
            self.assertLogs(
                "odoo.addons.investing.models.company", level="WARNING"
            ) as logs,
        ):
            self.Asset._cron_refresh_prices()
        self.assertIn("Price refresh failed for Bitcoin: down", logs.output[0])
        self.assertEqual(self.btc.current_price, 80000.0)
        self.assertEqual(self.etf.current_price, 102.0)

    def test_refresh_skips_pending_and_never_synced(self):
        pending = self.Asset.create(
            {
                "name": "New",
                "ticker": "IE00B4L5Y983",
                "isin": "IE00B4L5Y983",
                "ticker_state": "pending",
            }
        )
        with patch.object(YFinanceService, "get_last_price", return_value=1.0) as call:
            self.Asset._cron_refresh_prices()
        self.assertNotIn(pending.ticker, [args.args[0] for args in call.call_args_list])


# Replaces the browser WebSocket with a fake one the test drives by hand.
FAKE_SOCKET = r"""
const service = odoo.loader.modules.get("@investing/live_price/live_price_service.esm");
window.__sockets = [];
service.liveConfig.WebSocket = class {
    constructor(url) {
        this.url = url; this.sent = []; this.readyState = 0;
        window.__sockets.push(this);
        setTimeout(() => { this.readyState = 1; this.onopen?.(); }, 10);
    }
    send(data) { this.sent.push(JSON.parse(data)); }
    close() { this.readyState = 3; }
    push(obj) { this.onmessage?.({ data: typeof obj === "string" ? obj : JSON.stringify(obj) }); }
};
const ticker = (symbol, last) => ({ channel: "ticker", type: "update", data: [{ symbol, last }] });
const digits = (text) => text.replace(/\D/g, "");  // locale-agnostic amounts
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
const wait = async (check, what) => {
    for (let i = 0; i < 100; i++) {
        const value = check();
        if (value) { return value; }
        await sleep(100);
    }
    throw new Error("Timeout: " + what);
};
"""


@tagged("post_install", "-at_install")
class TestLivePriceUi(InvestingUiCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.env.ref("base.user_admin").group_ids += cls.env.ref(
            "investing.group_investing_manager"
        )
        btc = cls.env["investing.company"].create(
            {
                "name": "Bitcoin",
                "ticker": "BTC-EUR",
                "asset_type": "crypto",
                "crypto_symbol": "BTC",
                "currency": "EUR",
                "current_price": 40000.0,
            }
        )
        cls.env["investing.portfolio"]._register_buy(
            btc, datetime(2025, 1, 10, 10), 0.5, 40000.0
        )
        # Tiny quantity (no live price: quoted in USD) to check the 8 decimals shown.
        dust = cls.env["investing.company"].create(
            {
                "name": "Dust",
                "ticker": "DUST-USD",
                "asset_type": "crypto",
                "crypto_symbol": "DUST",
                "currency": "USD",
                "current_price": 1.0,
            }
        )
        cls.env["investing.portfolio"]._register_buy(
            dust, datetime(2025, 1, 10, 10), 0.00000442, 1.0
        )

    def _run(self, url, body):
        # The service is loaded before the action renders: patch it, then open the action.
        self.browser_js(
            "/odoo",
            "(async () => {"
            + FAKE_SOCKET
            + f"""
                await wait(() => odoo.__WOWL_DEBUG__?.root, "web client");
                const env = odoo.__WOWL_DEBUG__.root.env;
                await env.services.action.doAction("{url}");
                {body}
                console.log("test successful");
            }})();""",
            login="admin",
        )

    def test_chart_follows_live_price_and_rejects_bad_messages(self):
        self._run(
            "investing.investing_performance_action",
            """
            const ws = await wait(() => window.__sockets[0], "socket opened");
            if (ws.url !== "wss://ws.kraken.com/v2") { throw new Error("Unexpected URL " + ws.url); }
            await wait(() => ws.sent.length, "subscription");
            const sub = ws.sent[0];
            if (sub.method !== "subscribe" || sub.params.channel !== "ticker"
                    || sub.params.symbol.join() !== "BTC/EUR") {
                throw new Error("Bad subscription " + JSON.stringify(sub));
            }
            const invested = () => digits(document.querySelectorAll(".o_investing_performance .fs-3")[1].textContent);
            const before = invested();
            // Garbage that must be ignored.
            ws.push("<img src=x onerror=alert(1)>");
            ws.push({ channel: "ticker", data: [{ symbol: "ETH/EUR", last: 1 }] });
            ws.push({ channel: "ticker", data: [{ symbol: "BTC/EUR", last: "90000" }] });
            ws.push(ticker("BTC/EUR", -5));
            ws.push(ticker("BTC/EUR", 1));  // -99.99 %: implausible first price
            ws.push({ channel: "heartbeat" });
            await sleep(1300);
            if (invested() !== before) { throw new Error("Invalid message changed the value"); }
            if (document.querySelector(".o_investing_live_status .is-live")) {
                throw new Error("Marked live without a valid price");
            }
            // Valid price: 0.5 BTC at 44000 -> invested 22000.
            ws.push(ticker("BTC/EUR", 44000));
            await wait(() => document.querySelector(".o_investing_live_status .is-live"), "live badge");
            if (invested() !== "2200000") { throw new Error("Not revalued: " + invested()); }
            // A sudden 50 % jump after a live price is discarded too.
            ws.push(ticker("BTC/EUR", 66000));
            await sleep(1300);
            if (invested() !== "2200000") { throw new Error("Jump accepted: " + invested()); }
        """,
        )

    def test_portfolio_list_shows_live_value(self):
        self._run(
            "investing.investing_portfolio_action",
            """
            const ws = await wait(() => window.__sockets[0], "socket opened");
            await wait(() => ws.sent.length, "subscription");
            ws.push(ticker("BTC/EUR", 42000));
            const cell = await wait(() => document.querySelector(".o_investing_live_value"), "live cell");
            if (!cell.closest(".o_data_row")) { throw new Error("Live value outside the list"); }
            const cells = [...document.querySelectorAll(".o_data_row td")].map((td) => digits(td.textContent));
            // 0.5 BTC x 42000 = 21000; bought for 20000 -> +1000, +5 %.
            // Quantities: up to 8 decimals, at least 2 (0.5 -> "0,50").
            for (const expected of ["2100000", "100000", "500", "050", "000000442"]) {
                if (!cells.includes(expected)) { throw new Error(`Missing ${expected} in: ${cells}`); }
            }
        """,
        )
