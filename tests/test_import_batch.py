import base64
from pathlib import Path

from odoo.exceptions import UserError
from odoo.tests import TransactionCase, tagged

FIXTURE = Path(__file__).parent / "fixtures" / "trade_republic_synthetic.csv"


@tagged("post_install", "-at_install")
class TestImportBatch(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.env = cls.env(context=dict(cls.env.context, tracking_disable=True))
        cls.content = FIXTURE.read_bytes()

    def _preview(self, content=None, filename="export.csv", **vals):
        wizard = self.env["investing.import.statement.wizard"].create({
            "file": base64.b64encode(content or self.content),
            "filename": filename,
            **vals,
        })
        action = wizard.action_preview()
        return self.env["investing.import.batch"].browse(action["res_id"])

    def test_preview_writes_nothing(self):
        batch = self._preview()
        self.assertEqual(batch.state, "preview")
        self.assertEqual(batch.count_new, 4)  # 2 buys, 1 dividend, 1 sell
        self.assertEqual(batch.count_unsupported, 2)
        self.assertFalse(self.env["investing.buy.sell.history"].search([("source", "!=", False)]))
        self.assertTrue(batch.attachment_id)

    def test_import_creates_operations_with_fees_in_fifo(self):
        batch = self._preview()
        batch.action_import()
        self.assertEqual(batch.state, "done")
        self.assertEqual(batch.count_imported, 4)
        self.assertEqual(batch.count_error, 0)
        apple = self.env["investing.company"].search([("isin", "=", "US0378331005")])
        self.assertEqual(apple.ticker, "US0378331005")
        sale = self.env["investing.buy.sell.history"].search(
            [("external_id", "=", "tx-0005")]
        )
        # (200 - 180) * 1 - buy fee 1 - sell fee 1
        self.assertAlmostEqual(sale.realized_profit, 18.0)
        plan = self.env["investing.buy.sell.history"].search([("external_id", "=", "tx-0002")])
        self.assertTrue(plan.savings_plan)
        dividend = self.env["investing.dividend"].search([("external_id", "=", "tx-0004")])
        self.assertAlmostEqual(dividend.net_amount, 0.19)

    def test_reimport_is_idempotent(self):
        self._preview().action_import()
        History = self.env["investing.buy.sell.history"]
        before = History.search_count([])
        second = self._preview()
        self.assertEqual(second.count_new, 0)
        self.assertEqual(second.count_duplicate, 4)
        with self.assertRaises(UserError):
            second.action_import()  # nothing to import -> button hidden; still guarded
        self.assertEqual(History.search_count([]), before)

    def test_unknown_asset_when_creation_disabled(self):
        batch = self._preview(create_missing_assets=False)
        self.assertEqual(batch.count_unknown_asset, 4)
        self.assertEqual(batch.count_new, 0)

    def test_sell_without_position_is_an_error_not_a_crash(self):
        content = (
            b"datetime,category,type,symbol,shares,amount,fee,currency,transaction_id\n"
            b"2025-06-20T14:45:00Z,TRADING,SELL,US0378331005,-1,200,-1,EUR,only-sell\n"
        )
        batch = self._preview(content)
        batch.action_import()
        self.assertEqual(batch.count_error, 1)
        self.assertFalse(self.env["investing.buy.sell.history"].search(
            [("external_id", "=", "only-sell")]
        ))

    def test_rejects_non_csv(self):
        with self.assertRaises(UserError):
            self._preview(filename="export.pdf")
