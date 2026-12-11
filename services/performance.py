# Copyright 2026 Daniel Cejudo Echeverry
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
"""Daily "contributed capital" vs "invested capital" series (pure logic, no Odoo).

Model of the investment pot (the money set aside for investing never leaves it):

* A sale or a dividend adds its net cash to the pot's cash.
* A buy is paid first with that cash; only the part not covered by it is new
  money put in -> it raises the *contributed capital*, which therefore only
  grows and is never negative.
* *Invested capital* = market value of the shares held + the pot's cash. A
  sale only changes the form of the money, so the line does not jump.
"""

from __future__ import annotations

from bisect import bisect_right
from collections import defaultdict
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import date, timedelta
from typing import Literal

# Same day: cash coming in is available for a buy executed that day.
KIND_ORDER = {"dividend": 0, "sell": 1, "buy": 2}
EPSILON = 1e-9


@dataclass(frozen=True)
class Movement:
    day: date
    kind: Literal["buy", "sell", "dividend"]
    asset_id: int
    shares: float = 0.0
    price: float = 0.0  # execution price per share (fallback valuation)
    cash: float = 0.0  # buy: total cost with fee; sell/dividend: net cash received


@dataclass
class PerformanceSeries:
    days: list[date] = field(default_factory=list)
    contributed: list[float] = field(default_factory=list)
    invested: list[float] = field(default_factory=list)
    # State on the last day: shares held and the price each one was valued at.
    # Lets a live price replace that valuation without recomputing the series.
    holdings: dict[int, float] = field(default_factory=dict)
    prices: dict[int, float] = field(default_factory=dict)


def build_series(
    movements: Iterable[Movement],
    prices: Mapping[int, Sequence[tuple[date, float]]],
    end: date,
) -> PerformanceSeries:
    """One point per calendar day, from the first movement until ``end``.

    :param prices: market closes per asset, any order. Missing days (weekends,
        holidays) take the last known close; before the first close, the last
        execution price of that asset is used.
    """
    ordered = sorted(movements, key=lambda m: (m.day, KIND_ORDER[m.kind]))
    series = PerformanceSeries()
    if not ordered:
        return series

    closes = {
        asset: (
            [day for day, _price in sorted(rows)],
            [price for _day, price in sorted(rows)],
        )
        for asset, rows in prices.items()
    }
    holdings: dict[int, float] = defaultdict(float)
    last_trade: dict[int, float] = {}
    cash = contributed = 0.0
    index = 0
    day = ordered[0].day
    while day <= end:
        while index < len(ordered) and ordered[index].day == day:
            move = ordered[index]
            index += 1
            if move.kind == "buy":
                from_cash = min(cash, move.cash)
                cash -= from_cash
                contributed += move.cash - from_cash
                holdings[move.asset_id] += move.shares
            elif move.kind == "sell":
                cash += move.cash
                holdings[move.asset_id] -= move.shares
                if abs(holdings[move.asset_id]) < EPSILON:
                    holdings[move.asset_id] = 0.0
            else:
                cash += move.cash
            if move.price:
                last_trade[move.asset_id] = move.price

        market_value = 0.0
        valued_at: dict[int, float] = {}
        for asset, shares in holdings.items():
            if not shares:
                continue
            days, values = closes.get(asset, ([], []))
            position = bisect_right(days, day)
            price = values[position - 1] if position else last_trade.get(asset, 0.0)
            valued_at[asset] = price
            market_value += shares * price

        series.days.append(day)
        series.contributed.append(round(contributed, 2))
        series.invested.append(round(market_value + cash, 2))
        day += timedelta(days=1)
    series.holdings = {asset: shares for asset, shares in holdings.items() if shares}
    series.prices = valued_at
    return series
