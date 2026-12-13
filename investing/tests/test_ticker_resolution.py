from pathlib import Path
from unittest.mock import patch

from odoo.tests import BaseCase, TransactionCase, tagged

from ..services.ticker_resolver import choose_ticker
from ..services.yfinance_service import YFinanceService

FIXTURE = Path(__file__).parent / "fixtures" / "trade_republic_synthetic.csv"

# Shape of Yahoo search results (real responses are validated on the server).
MSCI_WORLD = [
    {"symbol": "IWDA.AS", "quoteType": "ETF"},
    {"symbol": "EUNL.DE", "quoteType": "ETF"},
    {"symbol": "SWDA.L", "quoteType": "ETF"},
]
APPLE = [
    {"symbol": "AAPL", "quoteType": "EQUITY"},
    {"symbol": "^AAPL", "quoteType": "INDEX"},
]


@tagged("post_install", "-at_install")
class TestChooseTicker(BaseCase):
    def test_prefers_xetra_eur_listing(self):
        choice = choose_ticker(MSCI_WORLD)
        self.assertEqual(choice.symbol, "EUNL.DE")
        self.assertTrue(choice.confident)

    def test_non_eur_listing_needs_review(self):
        choice = choose_ticker(APPLE)
        self.assertEqual(choice.symbol, "AAPL")
        self.assertFalse(choice.confident)

    def test_quote_type_is_returned(self):
        self.assertEqual(choose_ticker(MSCI_WORLD).quote_type, "ETF")
        self.assertEqual(choose_ticker(APPLE).quote_type, "EQUITY")

    def test_nothing_tradable(self):
        self.assertIsNone(choose_ticker([{"symbol": "^GSPC", "quoteType": "INDEX"}]))
        self.assertIsNone(choose_ticker([]))


@tagged("post_install", "-at_install")
class TestTickerResolution(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.Asset = cls.env["investing.company"]

    def _search(self, isin):
        return {"IE00B4L5Y983": MSCI_WORLD, "US0378331005": APPLE}.get(isin, [])

    def test_imported_assets_are_pending_then_resolved_by_cron(self):
        attachment = self.env["ir.attachment"].create(
            {"name": "export.csv", "raw": FIXTURE.read_bytes()}
        )
        wizard = self.env["investing.import.statement.wizard"].create(
            {"attachment_ids": [(6, 0, attachment.ids)]}
        )
        batch = self.env["investing.import.batch"].browse(
            wizard.action_preview()["res_id"]
        )
        batch.action_import()
        world = self.Asset.search([("isin", "=", "IE00B4L5Y983")])
        apple = self.Asset.search([("isin", "=", "US0378331005")])
        btc = self.Asset.search([("crypto_symbol", "=", "BTC")])
        self.assertEqual(
            (world.ticker_state, world.ticker), ("pending", "IE00B4L5Y983")
        )
        # First guess from the name, before Yahoo answers.
        self.assertEqual((world.asset_type, apple.asset_type), ("etf", "stock"))
        self.assertEqual(btc.ticker_state, "ok")  # BTC-EUR is already a Yahoo ticker

        with (
            patch.object(YFinanceService, "search_isin", side_effect=self._search),
            patch.object(type(self.Asset), "action_sync_data") as sync,
        ):
            self.Asset._cron_resolve_pending_tickers()
        self.assertEqual((world.ticker, world.ticker_state), ("EUNL.DE", "ok"))
        self.assertEqual((apple.ticker, apple.ticker_state), ("AAPL", "review"))
        # Yahoo's quoteType confirms the type; both listed -> 2-month window.
        self.assertEqual((world.asset_type, apple.asset_type), ("etf", "stock"))
        self.assertEqual((world.listing, apple.listing), ("regulated", "regulated"))
        # World + Apple after resolving, and BTC (valid ticker, never synced).
        self.assertEqual(sync.call_count, 3)

    def test_yahoo_failure_keeps_asset_pending(self):
        asset = self.Asset.create(
            {
                "name": "X",
                "ticker": "IE00B4L5Y983",
                "isin": "IE00B4L5Y983",
            }
        )
        asset.ticker_state = "pending"
        with (
            patch.object(
                YFinanceService, "search_isin", side_effect=ConnectionError("down")
            ),
            self.assertLogs(
                "odoo.addons.investing.models.company", level="WARNING"
            ) as logs,
        ):
            self.Asset._cron_resolve_pending_tickers()
        self.assertIn("Ticker/price sync failed for X: down", logs.output[0])
        self.assertEqual(asset.ticker_state, "pending")
        self.assertIn("down", asset.ticker_note)

    def test_sync_all_skips_pending(self):
        pending = self.Asset.create(
            {"name": "P", "ticker": "IE00B4L5Y983", "isin": "IE00B4L5Y983"}
        )
        pending.ticker_state = "pending"
        with patch.object(type(self.Asset), "action_sync_data", autospec=True) as sync:
            self.Asset.action_sync_all_companies()
        self.assertNotIn(pending, [call.args[0] for call in sync.call_args_list])

    def test_manual_ticker_edit_confirms(self):
        asset = self.Asset.create(
            {"name": "A", "ticker": "AAPL", "isin": "US0378331005"}
        )
        asset.write({"ticker_state": "review"})
        asset.ticker = "APC.DE"
        self.assertEqual(asset.ticker_state, "ok")

    def test_never_synced_crypto_gets_synced(self):
        btc = self.Asset.create(
            {
                "name": "Bitcoin",
                "ticker": "BTC-EUR",
                "asset_type": "crypto",
                "crypto_symbol": "BTC",
            }
        )
        with patch.object(type(self.Asset), "action_sync_data", autospec=True) as sync:
            self.Asset._cron_resolve_pending_tickers()
        self.assertIn(btc, [call.args[0] for call in sync.call_args_list])
