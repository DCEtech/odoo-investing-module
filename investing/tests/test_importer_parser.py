from pathlib import Path

from odoo.tests import BaseCase, tagged

from ..services.importers import ImportFormatError, get_parser
from ..services.importers.base import parse_number

FIXTURE = Path(__file__).parent / "fixtures" / "trade_republic_synthetic.csv"
# Corrected dividend (original, reversal, corrected), a reversal whose
# original is not in the file and a booking of a Junior account.
CORRECTIONS = FIXTURE.with_name("trade_republic_corrections.csv")


@tagged("post_install", "-at_install")
class TestTradeRepublicParser(BaseCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.result = get_parser("trade_republic").parse(FIXTURE.read_bytes())
        cls.ops = {op.external_id: op for op in cls.result.operations}

    def test_savings_plan_buy(self):
        # Real exports type it TRADING/BUY: only the description tells it.
        op = self.ops["tx-0002"]
        self.assertEqual(op.op_type, "buy")
        self.assertTrue(op.savings_plan)
        self.assertEqual(op.isin, "IE00B4L5Y983")
        self.assertAlmostEqual(op.shares, 2.5)
        self.assertAlmostEqual(op.price, 80.0)

    def test_sell_has_positive_quantity_and_fee(self):
        op = self.ops["tx-0005"]
        self.assertEqual(op.op_type, "sell")
        self.assertAlmostEqual(op.shares, 1.0)
        self.assertAlmostEqual(op.fee, 1.0)
        self.assertAlmostEqual(op.tax, 3.5)

    def test_dividend_with_withholding(self):
        op = self.ops["tx-0004"]
        self.assertEqual(op.op_type, "dividend")
        self.assertAlmostEqual(op.amount, 0.22)
        self.assertAlmostEqual(op.tax, 0.03)

    def test_unsupported_rows_are_reported_not_dropped(self):
        self.assertEqual(self.ops["tx-0006"].op_type, "unsupported")  # split

    def _corrections(self):
        result = get_parser("trade_republic").parse(CORRECTIONS.read_bytes())
        return {op.external_id: op for op in result.operations}

    def test_reversed_dividend_cancels_the_original(self):
        # Original, its reversal and the corrected dividend: only the last counts.
        ops = self._corrections()
        self.assertEqual(ops["tx-0009"].op_type, "unsupported")
        self.assertIn("cancelled by a later correction", ops["tx-0009"].message)
        self.assertEqual(ops["tx-0010"].op_type, "unsupported")
        self.assertIn("Reversal of a dividend", ops["tx-0010"].message)
        corrected = ops["tx-0011"]
        self.assertEqual(corrected.op_type, "dividend")
        self.assertAlmostEqual(corrected.amount, 30.0)
        self.assertAlmostEqual(corrected.tax, 4.5)

    def test_reversal_without_original_needs_review(self):
        op = self._corrections()["tx-0012"]
        self.assertEqual(op.op_type, "unsupported")
        self.assertEqual(op.message, "Negative dividend (reversal): review manually.")

    def test_other_account_is_not_imported(self):
        op = self._corrections()["tx-0013"]
        self.assertEqual(op.op_type, "unsupported")
        self.assertIn("another Trade Republic account", op.message)

    def test_crypto_by_symbol(self):
        op = self.ops["tx-0007"]
        self.assertEqual(op.op_type, "buy")
        self.assertEqual((op.isin, op.crypto_symbol), ("", "BTC"))

    def test_crypto_by_trade_republic_pseudo_isin(self):
        content = (
            b"datetime,category,type,symbol,shares,amount,currency,transaction_id\n"
            b"2025-07-01T10:00:00Z,TRADING,BUY,XF000BTC0017,0.001,-60,EUR,c1\n"
        )
        op = get_parser("trade_republic").parse(content).operations[0]
        self.assertEqual((op.isin, op.crypto_symbol), ("", "BTC"))

    def test_cash_rows_ignored_and_duplicates_skipped(self):
        self.assertNotIn("tx-0001", self.ops)
        self.assertEqual(sum(self.result.ignored.values()), 2)
        self.assertEqual(self.result.duplicated_in_file, 1)

    def test_dates_are_naive_utc_and_sorted(self):
        dates = [op.date for op in self.result.operations]
        self.assertEqual(dates, sorted(dates))
        self.assertIsNone(dates[0].tzinfo)

    def test_semicolon_and_decimal_comma(self):
        content = (
            b"datetime;category;type;symbol;shares;amount;fee;currency;transaction_id\n"
            b"2025-05-02 10:00:00;TRADING;BUY;US0378331005;1,5;-300,75;-1,00;EUR;x1\n"
        )
        op = get_parser("trade_republic").parse(content).operations[0]
        self.assertAlmostEqual(op.shares, 1.5)
        self.assertAlmostEqual(op.price, 200.5)  # derived from amount / shares
        self.assertEqual(op.date.hour, 8)  # 10:00 Berlin (CEST) = 08:00 UTC

    def test_foreign_file_is_rejected(self):
        with self.assertRaises(ImportFormatError):
            get_parser("trade_republic").parse(b"Datum;Typ;Wert;Notiz;ISIN\n")

    def test_parse_number_variants(self):
        self.assertEqual(parse_number("1.234,56"), 1234.56)
        self.assertEqual(parse_number("1,234.56"), 1234.56)
        self.assertEqual(parse_number("-0,25"), -0.25)
        self.assertEqual(parse_number(""), 0.0)
