# Copyright 2026 Daniel Cejudo Echeverry
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
from datetime import datetime

from dateutil.relativedelta import relativedelta
from odoo.tests import BaseCase, tagged

from ..services.tax_engine import Operation, loss_deferrals
from . import reference_scenario as ref
from .common import InvestingCase

TWO_MONTHS = relativedelta(months=2)


def op(key, day, kind, shares, gain=0.0):
    return Operation(key, datetime.fromisoformat(day), kind, shares, gain)


class TestLossDeferralDgt(BaseCase):
    """DGT criterion for the two-month rule (V0913-08, V0183-23), case by case."""

    def defer(self, ops, before=TWO_MONTHS, after=TWO_MONTHS):
        return loss_deferrals(ops, before, after)

    def test_sold_out_loss_is_computable_despite_buys_before(self):
        ops = [op(1, "2025-04-01", "buy", 50), op(2, "2025-05-02", "buy", 50),
               op(3, "2025-05-20", "sell", 100, -400)]
        self.assertEqual(self.defer(ops), {})

    def test_buys_before_count_up_to_remaining_shares(self):
        ops = [op(1, "2024-01-10", "buy", 100), op(2, "2025-09-01", "buy", 30),
               op(3, "2025-10-01", "sell", 50, -200)]
        # 80 remain >= 30 bought -> 30 of 50 repurchased -> 3/5 of the loss.
        self.assertAlmostEqual(self.defer(ops)[3], 120.0)

    def test_buys_before_limited_by_remaining(self):
        ops = [op(1, "2024-01-10", "buy", 100), op(2, "2025-09-01", "buy", 40),
               op(3, "2025-09-15", "buy", 40), op(4, "2025-10-01", "sell", 140, -280)]
        # 180 held, 140 sold: 40 remain < 80 bought -> only 40 count -> 40/140 of the loss.
        self.assertAlmostEqual(self.defer(ops)[4], 80.0)

    def test_single_buy_from_zero_is_not_a_repurchase(self):
        ops = [op(1, "2025-09-01", "buy", 100), op(2, "2025-10-01", "sell", 50, -100)]
        self.assertEqual(self.defer(ops), {})

    def test_buys_after_always_count(self):
        ops = [op(1, "2025-01-15", "buy", 20), op(2, "2025-12-15", "sell", 20, -200),
               op(3, "2026-01-20", "buy", 10)]
        self.assertAlmostEqual(self.defer(ops)[2], 100.0)

    def test_buy_outside_window_does_not_count(self):
        ops = [op(1, "2025-01-15", "buy", 20), op(2, "2025-12-15", "sell", 20, -200),
               op(3, "2026-02-16", "buy", 10)]
        self.assertEqual(self.defer(ops), {})

    def test_repurchase_not_reused_for_two_losses(self):
        ops = [op(1, "2025-01-10", "buy", 20), op(2, "2025-05-01", "sell", 10, -100),
               op(3, "2025-05-10", "sell", 10, -100), op(4, "2025-06-01", "buy", 10)]
        result = self.defer(ops)
        self.assertAlmostEqual(result[2], 100.0)  # uses the 10 bought on 1 June
        self.assertNotIn(3, result)  # nothing left for the second loss

    def test_gains_are_never_deferred(self):
        ops = [op(1, "2025-01-10", "buy", 10), op(2, "2025-02-01", "sell", 10, 50),
               op(3, "2025-02-10", "buy", 10)]
        self.assertEqual(self.defer(ops), {})

    def test_crypto_rule_only_looks_after_one_year(self):
        year = relativedelta(years=1)
        ops = [op(1, "2025-02-01", "buy", 0.01), op(2, "2025-08-01", "sell", 0.01, -102),
               op(3, "2025-09-01", "buy", 0.005)]
        self.assertAlmostEqual(self.defer(ops, None, year)[2], 51.0)
        late = ops[:2] + [op(3, "2026-08-02", "buy", 0.005)]
        self.assertEqual(self.defer(late, None, year), {})


@tagged("post_install", "-at_install")
class TestReferenceScenario(InvestingCase):
    """End to end: stored operations -> FIFO -> fiscal year, vs hand-made figures."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.assets = ref.load(cls.env)

    def test_fifo_result_and_deferral_of_each_sale(self):
        TaxYear = self.env["investing.tax.year"]
        lines = self.env["investing.tax.year.line"]
        for year in (2024, 2025):
            tax_year = TaxYear.create({"fiscal_year": year})
            tax_year.action_compute()
            lines |= tax_year.line_ids
        found = {
            (line.company_id.name, str(line.date.date())): (line.gain, line.deferred_loss)
            for line in lines
        }
        self.assertEqual(set(found), set(ref.EXPECTED_SALES))
        for key, (gain, deferred) in ref.EXPECTED_SALES.items():
            with self.subTest(sale=key):
                self.assertAlmostEqual(found[key][0], gain, places=2)
                self.assertAlmostEqual(found[key][1], deferred, places=2)

    def test_fiscal_year_totals(self):
        for year, expected in ref.EXPECTED.items():
            vals = {"fiscal_year": year}
            if year == 2025:
                vals["other_savings_income"] = ref.OTHER_SAVINGS_INCOME_2025
            tax_year = self.env["investing.tax.year"].create(vals)
            tax_year.action_compute()
            for field, value in expected.items():
                with self.subTest(year=year, field=field):
                    self.assertAlmostEqual(tax_year[field], value, places=2)

    def test_remaining_lots_after_fifo(self):
        History = self.env["investing.buy.sell.history"]

        def remaining(name):
            lots = History.search([
                ("company_id", "=", self.assets[name].id), ("order_type", "=", "buy"),
            ], order="date asc, id asc")
            return lots.mapped("remaining_shares")

        self.assertEqual(remaining("ETF A"), [0.0, 5.0])  # 15 sold: lot 1 then 5 of lot 2
        self.assertEqual(remaining("Share D"), [0.0, 30.0])
        self.assertEqual(remaining("Share E"), [0.0, 10.0])
