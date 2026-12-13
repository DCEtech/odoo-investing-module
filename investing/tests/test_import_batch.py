from pathlib import Path

from odoo.exceptions import UserError
from odoo.tests import TransactionCase, tagged

from . import pdf_samples
from .common import requires_pdf_reader

FIXTURE = Path(__file__).parent / "fixtures" / "trade_republic_synthetic.csv"


@tagged("post_install", "-at_install")
class TestImportBatch(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.env = cls.env(context=dict(cls.env.context, tracking_disable=True))
        cls.content = FIXTURE.read_bytes()

    def _preview(self, content=None, filename="export.csv", files=None, **vals):
        files = files or [(filename, content or self.content)]
        attachments = self.env["ir.attachment"].create(
            [{"name": name, "raw": raw} for name, raw in files]
        )
        wizard = self.env["investing.import.statement.wizard"].create(
            {
                "attachment_ids": [(6, 0, attachments.ids)],
                **vals,
            }
        )
        action = wizard.action_preview()
        return self.env["investing.import.batch"].browse(action["res_id"])

    def test_preview_writes_nothing(self):
        batch = self._preview()
        self.assertEqual(batch.state, "preview")
        self.assertEqual(batch.count_new, 5)  # 2 buys, 1 crypto buy, 1 dividend, 1 sell
        self.assertEqual(batch.count_unsupported, 1)
        self.assertFalse(
            self.env["investing.buy.sell.history"].search([("source", "!=", False)])
        )
        self.assertTrue(batch.attachment_ids)

    def test_import_creates_operations_with_fees_in_fifo(self):
        batch = self._preview()
        batch.action_import()
        self.assertEqual(batch.state, "done")
        self.assertEqual(batch.count_imported, 5)
        self.assertEqual(batch.count_error, 0)
        apple = self.env["investing.company"].search([("isin", "=", "US0378331005")])
        self.assertEqual(apple.ticker, "US0378331005")
        sale = self.env["investing.buy.sell.history"].search(
            [("external_id", "=", "tx-0005")]
        )
        # (200 - 180) * 1 - buy fee 1 - sell fee 1
        self.assertAlmostEqual(sale.realized_profit, 18.0)
        plan = self.env["investing.buy.sell.history"].search(
            [("external_id", "=", "tx-0002")]
        )
        self.assertTrue(plan.savings_plan)
        dividend = self.env["investing.dividend"].search(
            [("external_id", "=", "tx-0004")]
        )
        self.assertAlmostEqual(dividend.net_amount, 0.19)

    def test_reimport_is_idempotent(self):
        self._preview().action_import()
        History = self.env["investing.buy.sell.history"]
        before = History.search_count([])
        second = self._preview()
        self.assertEqual(second.count_new, 0)
        self.assertEqual(second.count_duplicate, 5)
        second.action_import()  # nothing new: no error, nothing written
        self.assertEqual(second.state, "preview")
        self.assertIn("Nothing new", second.summary)
        self.assertEqual(History.search_count([]), before)

    def test_unknown_asset_when_creation_disabled(self):
        batch = self._preview(create_missing_assets=False)
        self.assertEqual(batch.count_unknown_asset, 5)
        self.assertEqual(batch.count_new, 0)

    def test_sell_without_position_is_an_error_not_a_crash(self):
        content = (
            b"datetime,category,type,symbol,shares,amount,fee,currency,transaction_id\n"
            b"2025-06-20T14:45:00Z,TRADING,SELL,US0378331005,-1,200,-1,EUR,only-sell\n"
        )
        batch = self._preview(content)
        batch.action_import()
        self.assertEqual(batch.count_error, 1)
        self.assertFalse(
            self.env["investing.buy.sell.history"].search(
                [("external_id", "=", "only-sell")]
            )
        )

    def test_rejects_non_csv(self):
        with self.assertRaises(UserError):
            self._preview(filename="export.pdf")

    @requires_pdf_reader
    def test_pdf_repeating_csv_operation_in_same_upload_is_duplicate(self):
        batch = self._preview(
            files=[
                ("compra_apple.pdf", pdf_samples.to_pdf(pdf_samples.BUY_APPLE)),
                ("export.csv", self.content),
            ]
        )
        pdf_line = batch.line_ids.filtered(
            lambda line: line.external_id == "pdf:b001-0001"
        )
        self.assertEqual(pdf_line.status, "duplicate")  # CSV is read first and wins
        self.assertEqual(batch.count_new, 5)

    @requires_pdf_reader
    def test_pdf_after_csv_import_is_duplicate(self):
        self._preview().action_import()
        batch = self._preview(
            files=[
                ("compra_apple.pdf", pdf_samples.to_pdf(pdf_samples.BUY_APPLE)),
            ]
        )
        self.assertEqual(batch.line_ids.status, "duplicate")

    @requires_pdf_reader
    def test_pdf_import_links_supporting_document(self):
        self._preview().action_import()  # gives the MSCI World position to sell
        batch = self._preview(
            files=[
                ("venta_world.pdf", pdf_samples.to_pdf(pdf_samples.SELL_WORLD)),
                ("dividendo_ko.pdf", pdf_samples.to_pdf(pdf_samples.DIVIDEND_USD)),
            ]
        )
        self.assertEqual(batch.count_new, 2)
        batch.action_import()
        self.assertEqual(batch.count_imported, 2)
        sale = self.env["investing.buy.sell.history"].search(
            [("external_id", "=", "pdf:5e11-0002")]
        )
        self.assertEqual(sale.document_id.name, "venta_world.pdf")
        # (95.50 - 80) * 1 - sell fee 1 (the savings plan buy had no fee)
        self.assertAlmostEqual(sale.realized_profit, 14.5)
        dividend = self.env["investing.dividend"].search(
            [("external_id", "=", "pdf:87654321-d1d1-0004")]
        )
        self.assertAlmostEqual(dividend.net_amount, 6.8)
        self.assertEqual(dividend.document_id.name, "dividendo_ko.pdf")

    def test_unreadable_file_is_reported_not_fatal(self):
        batch = self._preview(
            files=[
                ("export.csv", self.content),
                ("roto.pdf", b"%PDF-1.4 broken"),
            ]
        )
        self.assertEqual(batch.count_new, 5)
        self.assertIn("roto.pdf", batch.summary)

    def test_fake_pdf_rejected(self):
        with self.assertRaises(UserError):
            self._preview(files=[("virus.pdf", b"MZ not a pdf")])

    @requires_pdf_reader
    def test_crypto_asset_created_and_matched_between_csv_and_pdf(self):
        batch = self._preview(
            files=[
                ("export.csv", self.content),
                ("bitcoin.pdf", pdf_samples.to_pdf(pdf_samples.CRYPTO_BUY_BTC)),
            ]
        )
        pdf_line = batch.line_ids.filtered(
            lambda line: line.external_id == "pdf:c0c0-0005"
        )
        self.assertEqual(pdf_line.status, "duplicate")
        batch.action_import()
        btc = self.env["investing.company"].search([("crypto_symbol", "=", "BTC")])
        self.assertEqual(btc.asset_type, "crypto")
        self.assertEqual(btc.ticker, "BTC-EUR")
        self.assertFalse(btc.isin)
        # A later PDF of the same buy is recognized against the database too.
        again = self._preview(
            files=[
                ("bitcoin.pdf", pdf_samples.to_pdf(pdf_samples.CRYPTO_BUY_BTC)),
            ]
        )
        self.assertEqual(again.line_ids.status, "duplicate")

    @requires_pdf_reader
    def test_same_pdf_previewed_twice_and_imported_twice(self):
        # Both previews were made before any import: both lines look new.
        btc_pdf = pdf_samples.to_pdf(pdf_samples.CRYPTO_BUY_BTC)
        first = self._preview(files=[("a.pdf", btc_pdf)])
        second = self._preview(files=[("b.pdf", btc_pdf)])
        self.assertEqual((first.count_new, second.count_new), (1, 1))
        first.action_import()
        second.action_import()  # re-checked at import time: no crash, no duplicate
        self.assertEqual(second.count_duplicate, 1)
        self.assertEqual(second.count_imported, 0)
        self.assertEqual(
            self.env["investing.buy.sell.history"].search_count(
                [("external_id", "=", "pdf:c0c0-0005")]
            ),
            1,
        )
