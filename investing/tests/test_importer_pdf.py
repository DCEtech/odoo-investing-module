from odoo.tests import BaseCase, tagged

from ..services.importers import ImportFormatError, get_parser
from ..services.importers.trade_republic_pdf import TradeRepublicPdfParser
from . import pdf_samples
from .common import requires_pdf_reader


@tagged("post_install", "-at_install")
class TestTradeRepublicPdfParser(BaseCase):
    def _parse(self, text):
        return TradeRepublicPdfParser().parse_text(text).operations[0]

    def test_buy_with_time_and_fee(self):
        op = self._parse(pdf_samples.BUY_APPLE)
        self.assertEqual(op.op_type, "buy")
        self.assertEqual(op.isin, "US0378331005")
        self.assertEqual(op.name, "Apple Inc.")
        self.assertAlmostEqual(op.shares, 1)
        self.assertAlmostEqual(op.price, 180.0)
        self.assertAlmostEqual(op.fee, 1.0)
        self.assertEqual(op.external_id, "pdf:b001-0001")
        self.assertEqual((op.date.hour, op.date.minute), (10, 15))  # 11:15 Berlin (CET)

    def test_sell(self):
        op = self._parse(pdf_samples.SELL_WORLD)
        self.assertEqual(op.op_type, "sell")
        self.assertAlmostEqual(op.amount, 95.5)
        self.assertAlmostEqual(op.fee, 1.0)

    def test_savings_plan_2026_layout(self):
        # No "tít." and ISO dates in the Spanish branch documents.
        op = self._parse(pdf_samples.SAVINGS_PLAN_2026)
        self.assertEqual(op.op_type, "buy")
        self.assertTrue(op.savings_plan)
        self.assertAlmostEqual(op.shares, 13.812155)
        self.assertEqual(op.date.date().isoformat(), "2026-02-02")

    def test_foreign_dividend_converted_to_eur(self):
        op = self._parse(pdf_samples.DIVIDEND_USD)
        self.assertEqual(op.op_type, "dividend")
        self.assertEqual(op.currency, "EUR")
        self.assertAlmostEqual(op.amount, 8.0)  # 10 USD / 1.25
        self.assertAlmostEqual(op.tax, 1.2)  # 1.50 USD / 1.25
        self.assertAlmostEqual(op.amount - op.tax, 6.8)  # = TOTAL of the document
        self.assertEqual(op.external_id, "pdf:87654321-d1d1-0004")

    def test_crypto_buy_identified_by_symbol(self):
        op = self._parse(pdf_samples.CRYPTO_BUY_BTC)
        self.assertEqual(op.op_type, "buy")
        self.assertEqual(op.isin, "")
        self.assertEqual(op.crypto_symbol, "BTC")
        self.assertEqual(op.asset_key, "CRYPTO:BTC")
        self.assertEqual(op.name, "Bitcoin")
        self.assertAlmostEqual(op.shares, 0.001)
        self.assertAlmostEqual(op.price, 60000.0)  # "60.000,00": dot as thousands
        self.assertAlmostEqual(op.fee, 1.0)
        self.assertEqual(op.external_id, "pdf:c0c0-0005")

    @requires_pdf_reader
    def test_real_pdf_bytes(self):
        content = pdf_samples.to_pdf(pdf_samples.BUY_APPLE)
        op = get_parser("trade_republic", "compra.pdf").parse(content).operations[0]
        self.assertEqual(op.isin, "US0378331005")
        self.assertAlmostEqual(op.fee, 1.0)

    def test_foreign_document_rejected(self):
        with self.assertRaises(ImportFormatError):
            TradeRepublicPdfParser().parse_text("Factura de la luz\nTOTAL 50,00 EUR")

    def test_corrupt_pdf_rejected(self):
        with self.assertRaises(ImportFormatError):
            get_parser("trade_republic", "x.pdf").parse(b"%PDF-1.4 broken")
