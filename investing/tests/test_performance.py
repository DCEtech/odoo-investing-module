from datetime import date, datetime

from odoo.tests import BaseCase, TransactionCase, tagged

from ..services.performance import Movement, build_series
from .common import InvestingUiCase


@tagged("post_install", "-at_install")
class TestPerformanceSeries(BaseCase):
    def test_sale_and_rebuy_do_not_move_contributed_capital(self):
        moves = [
            Movement(date(2026, 1, 1), "buy", 1, shares=10, price=100, cash=1000),
            Movement(date(2026, 1, 3), "sell", 1, shares=5, price=120, cash=600),
            Movement(
                date(2026, 1, 5), "buy", 2, shares=6, price=100, cash=600
            ),  # paid with sale cash
            Movement(
                date(2026, 1, 6), "buy", 2, shares=1, price=100, cash=100
            ),  # new money
        ]
        prices = {
            1: [(date(2026, 1, 2), 110), (date(2026, 1, 4), 130)],
            2: [(date(2026, 1, 6), 105)],
        }
        series = build_series(moves, prices, date(2026, 1, 7))
        self.assertEqual(series.contributed, [1000, 1000, 1000, 1000, 1000, 1100, 1100])
        # Day 3: 5 shares x last close 110 + 600 cash -> the sale does not drop the line.
        self.assertEqual(series.invested[2], 1150)
        # Day 5: asset 2 has no close yet -> valued at its execution price.
        self.assertEqual(series.invested[4], 5 * 130 + 6 * 100)
        self.assertEqual(series.invested[6], 5 * 130 + 7 * 105)

    def test_contributed_never_decreases_nor_goes_negative(self):
        moves = [
            Movement(date(2026, 1, 1), "buy", 1, shares=1, price=100, cash=100),
            Movement(date(2026, 1, 2), "sell", 1, shares=1, price=300, cash=300),
            Movement(date(2026, 1, 2), "dividend", 1, cash=5),
        ]
        series = build_series(moves, {}, date(2026, 1, 3))
        self.assertEqual(series.contributed, [100, 100, 100])
        self.assertEqual(series.invested, [100, 305, 305])  # all cash, nothing lost

    def test_same_day_sale_funds_same_day_buy(self):
        moves = [
            Movement(date(2026, 1, 1), "buy", 1, shares=1, price=100, cash=100),
            Movement(date(2026, 1, 2), "buy", 2, shares=1, price=100, cash=100),
            Movement(date(2026, 1, 2), "sell", 1, shares=1, price=100, cash=100),
        ]
        self.assertEqual(
            build_series(moves, {}, date(2026, 1, 2)).contributed, [100, 100]
        )

    def test_no_movements(self):
        self.assertEqual(build_series([], {}, date(2026, 1, 1)).days, [])


@tagged("post_install", "-at_install")
class TestPerformanceModel(TransactionCase):
    def test_series_from_stored_operations(self):
        self.env.user.tz = "Europe/Madrid"
        asset = self.env["investing.company"].create(
            {"name": "ETF", "ticker": "EUNL.DE"}
        )
        self.env["investing.portfolio"]._register_buy(
            asset, datetime(2025, 1, 10, 10), 10, 100.0, fee=1.0
        )
        self.env["investing.price.history"].create(
            {"company_id": asset.id, "date": date(2025, 1, 11), "close_price": 110.0}
        )
        self.env["investing.dividend"].create(
            {
                "company_id": asset.id,
                "date": datetime(2025, 1, 12, 10),
                "gross_amount": 10.0,
                "withholding_tax": 1.5,
            }
        )
        series = self.env["investing.performance"].get_series()
        self.assertEqual(series["days"][0], "2025-01-10")
        self.assertEqual(series["contributed"][0], 1001.0)  # price x shares + fee
        self.assertEqual(series["invested"][1], 1100.0)  # 10 x close 110
        self.assertEqual(series["invested"][2], 1108.5)  # + net dividend in cash


@tagged("post_install", "-at_install")
class TestPerformanceChartUi(InvestingUiCase):
    def test_chart_renders(self):
        asset = self.env["investing.company"].create(
            {"name": "ETF", "ticker": "EUNL.DE"}
        )
        self.env["investing.portfolio"]._register_buy(
            asset, datetime(2025, 1, 10, 10), 10, 100.0
        )
        self.env.ref("base.user_admin").group_ids += self.env.ref(
            "investing.group_investing_manager"
        )
        self.browser_js(
            "/odoo/action-investing.investing_performance_action",
            """
            (async () => {
                const wait = async (sel) => {
                    for (let i = 0; i < 100; i++) {
                        const el = document.querySelector(sel);
                        if (el) { return el; }
                        await new Promise((r) => setTimeout(r, 100));
                    }
                    throw new Error("Not found: " + sel);
                };
                await wait(".o_investing_performance canvas");
                if (!document.querySelector(".o_investing_performance .fs-3")) {
                    throw new Error("Headline figures missing");
                }
                console.log("test successful");
            })();
            """,
            login="admin",
        )
