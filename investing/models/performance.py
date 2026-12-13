# Copyright 2026 Daniel Cejudo Echeverry
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
from odoo import api, fields, models

from ..services.performance import Movement, build_series


class InvestingPerformance(models.AbstractModel):
    """Read-only bridge between the stored operations and the performance chart.

    Computed on the fly: a personal portfolio has few operations, and this way
    the chart is always consistent with the history (no snapshot to refresh).
    """

    _name = "investing.performance"
    _description = "Investing Performance Series"

    @api.model
    def get_series(self) -> dict:
        History = self.env["investing.buy.sell.history"]

        def to_day(value):
            # Stored in UTC; the day that counts is the user's local day.
            return fields.Datetime.context_timestamp(self, value).date()

        movements = []
        # All operations are needed to build the series.
        for line in History.search([]):  # pylint: disable=no-search-all
            gross = line.price * line.shares
            movements.append(
                Movement(
                    day=to_day(line.date),
                    kind=line.order_type,
                    asset_id=line.company_id.id,
                    shares=line.shares,
                    price=line.price,
                    # Buy: what left your pocket. Sell: what came back, net of fees.
                    cash=gross + line.fee
                    if line.order_type == "buy"
                    else gross - line.fee,
                )
            )
        dividends = self.env["investing.dividend"].search([])  # pylint: disable=no-search-all
        for dividend in dividends:
            movements.append(
                Movement(
                    day=to_day(dividend.date),
                    kind="dividend",
                    asset_id=dividend.company_id.id,
                    cash=dividend.net_amount,
                )
            )

        prices: dict[int, list] = {}
        for row in self.env["investing.price.history"].search_read(
            [("company_id", "in", list({m.asset_id for m in movements}))],
            ["company_id", "date", "close_price"],
        ):
            prices.setdefault(row["company_id"][0], []).append(
                (row["date"], row["close_price"])
            )

        series = build_series(movements, prices, fields.Date.context_today(self))
        # Positions the browser may revalue with a live price (crypto only).
        live = []
        assets = self.env["investing.company"].browse(list(series.holdings))
        for asset in assets.filtered("live_symbol"):
            live.append(
                {
                    "symbol": asset.live_symbol,
                    "shares": series.holdings[asset.id],
                    "price": series.prices.get(asset.id, 0.0),
                }
            )
        return {
            "days": [fields.Date.to_string(day) for day in series.days],
            "contributed": series.contributed,
            "invested": series.invested,
            "live": live,
        }
