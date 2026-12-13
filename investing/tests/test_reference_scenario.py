# Copyright 2026 Daniel Cejudo Echeverry
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
from datetime import datetime

from dateutil.relativedelta import relativedelta

from odoo.tests import BaseCase, tagged

from ..services.tax_engine import Operation, RepurchaseWindow, repurchase_adjustments
from . import reference_scenario as ref
from .common import InvestingCase

TWO_MONTHS = RepurchaseWindow(relativedelta(months=2), relativedelta(months=2))
ONE_YEAR = RepurchaseWindow(relativedelta(years=1), relativedelta(years=1))
CRYPTO = RepurchaseWindow(None, relativedelta(years=1))


def buy(key, day, shares, price, fee=0.0):
    return Operation(key, datetime.fromisoformat(day), "buy", shares, price, fee)


def sell(key, day, shares, price, fee=0.0):
    return Operation(key, datetime.fromisoformat(day), "sell", shares, price, fee)


class TestRepurchaseDgtV091308(BaseCase):
    """Every example of DGT V0913-08 (07/05/2008), with the DGT's own figures."""

    def adjust(self, ops, window=TWO_MONTHS):
        return repurchase_adjustments(ops, window)

    def assertSale(self, result, key, gain, deferred=0.0, released=0.0):
        self.assertAlmostEqual(result[key].gain, gain, places=2)
        self.assertAlmostEqual(result[key].deferred, deferred, places=2)
        self.assertAlmostEqual(result[key].released, released, places=2)

    # A) Buys in the two months before: 1 Feb 10 @ 100, 1 Apr 10 @ 90, sale on 15 May @ 80.
    def base(self, sold):
        return [
            buy(1, "2007-02-01", 10, 100),
            buy(2, "2007-04-01", 10, 90),
            sell(3, "2007-05-15", sold, 80),
        ]

    def test_case_1_nothing_left_whole_loss_computable(self):
        self.assertSale(self.adjust(self.base(20)), 3, -300)

    def test_case_2_remaining_equal_to_bought_all_repurchased(self):
        self.assertSale(self.adjust(self.base(10)), 3, -200, deferred=200)

    def test_case_3_remaining_lower_deferred_loss_of_last_units(self):
        # -250 = 10 x (80 - 100) + 5 x (80 - 90); 5 repurchased: the deferred loss is the
        # one of the last 5 units sold (bought at 90), not a proportional share.
        self.assertSale(self.adjust(self.base(15)), 3, -250, deferred=50)

    def test_exception_single_buy_from_zero(self):
        ops = [buy(1, "2007-03-01", 10, 100), sell(2, "2007-04-01", 10, 90)]
        self.assertSale(self.adjust(ops), 2, -100)
        ops = [buy(1, "2007-03-01", 10, 100), sell(2, "2007-04-01", 5, 90)]
        self.assertSale(self.adjust(ops), 2, -50)

    def test_b_buys_after_add_to_buys_before(self):
        ops = [
            buy(1, "2006-12-01", 100, 100),
            buy(2, "2007-03-01", 10, 100),
            buy(3, "2007-04-01", 15, 85),
            sell(4, "2007-04-15", 120, 80),
            buy(5, "2007-04-16", 5, 81),
        ]
        # -2250; 5 repurchased before (what remains) + 5 after = 10, the last 10 sold (@ 85).
        self.assertSale(self.adjust(ops), 4, -2250, deferred=50)

    def test_several_sales_buy_used_once_and_release(self):
        ops = [
            buy(1, "2007-01-01", 105, 950),
            buy(2, "2007-02-10", 900, 1000),
            sell(3, "2007-02-15", 1005, 850),
            buy(4, "2007-03-01", 950, 990),
            buy(5, "2007-03-10", 15, 980),
            sell(6, "2007-04-01", 965, 950),
            buy(7, "2007-04-05", 30, 1000),  # price not given by the DGT: irrelevant
            buy(8, "2007-04-16", 10, 820),
        ]
        result = self.adjust(ops)
        # First sale: 995 repurchased after -> 95 x (850 - 950) + 900 x (850 - 1000).
        self.assertSale(result, 3, -145500, deferred=144500)
        # Second sale: only the 10 of 16 April are new repurchases -> 300 deferred;
        # 955 units sold for good release 95 x 100 + 860 x 150 = 138 500.
        self.assertSale(result, 6, -38450, deferred=300, released=138500)
        self.assertAlmostEqual(result[6].computable, -38150 - 138500, places=2)


class TestRepurchaseWindows(BaseCase):
    def test_one_year_window_for_other_markets_and_funds(self):
        ops = [
            buy(1, "2024-12-01", 10, 100),
            sell(2, "2025-04-01", 10, 90),
            buy(3, "2025-11-01", 5, 95),
        ]
        self.assertAlmostEqual(repurchase_adjustments(ops, TWO_MONTHS)[2].deferred, 0.0)
        self.assertAlmostEqual(repurchase_adjustments(ops, ONE_YEAR)[2].deferred, 50.0)

    def test_crypto_prudent_only_looks_after_the_sale(self):
        ops = [
            buy(1, "2025-03-01", 1, 3000),
            buy(2, "2025-06-01", 1, 2000),
            sell(3, "2025-07-01", 1, 2500),
        ]
        self.assertAlmostEqual(repurchase_adjustments(ops, CRYPTO)[3].deferred, 0.0)
        self.assertAlmostEqual(
            repurchase_adjustments(ops, TWO_MONTHS)[3].deferred, 500.0
        )
        later = ops + [buy(4, "2026-06-30", 1, 2600)]
        self.assertAlmostEqual(repurchase_adjustments(later, CRYPTO)[3].deferred, 500.0)

    def test_no_rule(self):
        ops = [
            buy(1, "2025-01-01", 1, 100),
            sell(2, "2025-02-01", 1, 50),
            buy(3, "2025-02-02", 1, 50),
        ]
        result = repurchase_adjustments(ops, None)
        self.assertAlmostEqual(result[2].gain, -50.0)
        self.assertAlmostEqual(result[2].deferred, 0.0)

    def test_fees_follow_fifo(self):
        ops = [
            buy(1, "2025-02-01", 0.01, 90000, 1),
            sell(2, "2025-08-01", 0.01, 80000, 1),
            buy(3, "2025-09-01", 0.005, 85000),
        ]
        result = repurchase_adjustments(ops, CRYPTO)[2]
        self.assertAlmostEqual(result.gain, -102.0)
        self.assertAlmostEqual(result.deferred, 51.0)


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
            (line.company_id.name, str(line.date.date())): (
                line.gain,
                line.deferred_loss,
                line.released_loss,
            )
            for line in lines
        }
        self.assertEqual(set(found), set(ref.EXPECTED_SALES))
        for key, expected in ref.EXPECTED_SALES.items():
            with self.subTest(sale=key):
                for value, wanted in zip(found[key], expected, strict=False):
                    self.assertAlmostEqual(value, wanted, places=2)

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

    def test_crypto_without_repurchase_rule(self):
        tax_year = self.env["investing.tax.year"].create(
            {
                "fiscal_year": 2025,
                "crypto_rule": "none",
                "other_savings_income": ref.OTHER_SAVINGS_INCOME_2025,
            }
        )
        tax_year.action_compute()
        for field, value in ref.EXPECTED_2025_CRYPTO_NO_RULE.items():
            with self.subTest(field=field):
                self.assertAlmostEqual(tax_year[field], value, places=2)

    def test_asset_types_and_windows(self):
        self.assertEqual(self.assets["Index Fund F"].listing, "other")
        self.assertEqual(self.assets["Share C"].listing, "regulated")
        self.assertFalse(self.assets["Ethereum"].listing)

    def test_remaining_lots_after_fifo(self):
        History = self.env["investing.buy.sell.history"]

        def remaining(name):
            lots = History.search(
                [
                    ("company_id", "=", self.assets[name].id),
                    ("order_type", "=", "buy"),
                ],
                order="date asc, id asc",
            )
            return lots.mapped("remaining_shares")

        self.assertEqual(
            remaining("ETF A"), [0.0, 5.0]
        )  # 15 sold: lot 1 then 5 of lot 2
        self.assertEqual(remaining("Share D"), [0.0, 30.0])
        self.assertEqual(remaining("Share E"), [0.0, 10.0])
        self.assertEqual(
            remaining("Ethereum"), [0.0, 1.0]
        )  # its own FIFO, apart from BTC
        self.assertEqual(remaining("Bitcoin"), [0.0, 0.005])
