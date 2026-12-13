# Copyright 2026 Daniel Cejudo Echeverry
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
from lxml import etree

from odoo.exceptions import UserError, ValidationError
from odoo.tests import Form, tagged

from .common import InvestingCase


@tagged("post_install", "-at_install")
class TestOperationWizard(InvestingCase):
    def wizard(self, **vals):
        form = Form(self.env["investing.operation.wizard"])
        for field in ("operation_type", "company_id", "date", "shares", "price", "fee"):
            if field in vals:
                setattr(form, field, vals[field])
        return form

    def test_buy_with_fee(self):
        form = self.wizard(
            operation_type="buy",
            company_id=self.asset,
            date="2026-02-05 09:00:00",
            shares=0.5,
            price=100.0,
            fee=1.0,
        )
        self.assertAlmostEqual(form.total_cost, 51.0)
        form.save().action_confirm()
        lot = self.env["investing.buy.sell.history"].search(
            [("company_id", "=", self.asset.id)]
        )
        self.assertEqual(
            (lot.order_type, lot.shares, lot.price, lot.fee), ("buy", 0.5, 100.0, 1.0)
        )
        self.assertAlmostEqual(self._position().shares, 0.5)

    def test_buy_at_price_zero_is_rejected(self):
        wizard = self.wizard(
            operation_type="buy",
            company_id=self.asset,
            date="2026-02-05 09:00:00",
            shares=1,
            price=0.0,
        ).save()
        with self.assertRaises(UserError):
            wizard.action_confirm()
        with self.assertRaises(
            ValidationError
        ):  # also when the lot is written directly
            self.env["investing.buy.sell.history"].create(
                {
                    "company_id": self.asset.id,
                    "date": "2026-02-05 09:00:00",
                    "order_type": "buy",
                    "shares": 1,
                    "price": 0.0,
                    "remaining_shares": 1,
                }
            )

    def test_sell_preview_is_the_recorded_result(self):
        self._buy(10, 100.0, "2026-01-10 10:00:00")
        self._buy(10, 120.0, "2026-03-10 10:00:00")
        form = self.wizard(
            operation_type="sell",
            company_id=self.asset,
            date="2026-04-01 10:00:00",
            shares=15,
            price=130.0,
            fee=2.0,
        )
        # FIFO: 10 x (130 - 100) + 5 x (130 - 120) - 2 = 348
        self.assertAlmostEqual(form.estimated_profit, 348.0)
        self.assertAlmostEqual(form.proceeds, 15 * 130 - 2)
        self.assertAlmostEqual(form.fifo_cost, 10 * 100 + 5 * 120)
        form.save().action_confirm()
        sale = self.env["investing.buy.sell.history"].search(
            [("company_id", "=", self.asset.id), ("order_type", "=", "sell")]
        )
        self.assertAlmostEqual(sale.realized_profit, 348.0)
        self.assertAlmostEqual(sale.fee, 2.0)

    def test_sell_only_what_was_held_on_that_date(self):
        self._buy(10, 100.0, "2026-01-10 10:00:00")
        self._buy(10, 120.0, "2026-06-10 10:00:00")
        form = self.wizard(
            operation_type="sell",
            company_id=self.asset,
            date="2026-03-01 10:00:00",
            shares=15,
            price=130.0,
        )
        self.assertAlmostEqual(form.available_shares, 10.0)
        self.assertIn("only 10 were held", form.preview_error)  # no "10.0"
        with self.assertRaises(UserError):
            form.save().action_confirm()

    def test_sell_suggests_market_price_and_lists_held_assets(self):
        other = self.env["investing.company"].create(
            {"name": "Not held", "ticker": "NH"}
        )
        self.asset.current_price = 150.0
        self._buy(1, 100.0, "2026-01-10 10:00:00")
        form = self.wizard(operation_type="sell", company_id=self.asset)
        self.assertAlmostEqual(form.price, 150.0)
        self.assertIn(self.asset, form.allowed_company_ids)
        self.assertNotIn(other, form.allowed_company_ids)
        buy = self.wizard(operation_type="buy")
        self.assertIn(other, buy.allowed_company_ids)

    def test_history_sorted_by_date(self):
        self._buy(1, 100.0, "2026-12-05 10:00:00")  # created first, newest date
        self._buy(1, 100.0, "2026-02-05 10:00:00")
        dates = (
            self.env["investing.buy.sell.history"]
            .search([("company_id", "=", self.asset.id)])
            .mapped("date")
        )
        self.assertEqual(dates, sorted(dates, reverse=True))

    def test_position_value_follows_price_change(self):
        self._buy(2, 100.0, "2026-01-10 10:00:00")
        position = self._position()
        self.asset.current_price = 150.0
        self.assertAlmostEqual(position.current_value, 300.0)
        self.assertAlmostEqual(position.profit_loss, 100.0)
        self.asset.current_price = 120.0  # same transaction: must not keep 300
        self.assertAlmostEqual(position.current_value, 240.0)
        self.assertAlmostEqual(position.profit_loss, 40.0)

    def test_history_group_totals(self):
        History = self.env["investing.buy.sell.history"]
        fields = History.fields_get(["shares", "remaining_shares"], ["aggregator"])
        # Summing buys and sells together is meaningless.
        self.assertFalse(fields["shares"].get("aggregator"))
        self.assertEqual(fields["remaining_shares"].get("aggregator"), "sum")
        arch = etree.fromstring(
            self.env.ref("investing.investing_buy_sell_history_view_list").arch
        )
        # Group totals only read the digits attribute, not options.digits.
        node = arch.xpath("//field[@name='remaining_shares']")[0]
        self.assertEqual(node.get("digits"), "[16, 8]")
