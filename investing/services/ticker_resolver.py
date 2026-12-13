# Copyright 2026 Daniel Cejudo Echeverry
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
"""Choose the Yahoo Finance ticker for an ISIN (pure logic, no network, no Odoo).

A search by ISIN usually returns several listings of the same security
(IWDA.AS, EUNL.DE, SWDA.L...). Trade Republic executes in EUR on German
venues, so EUR listings are preferred, Xetra first: positions are then
valued in the same currency in which they were bought.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass

# Order = preference. Yahoo suffixes of EUR-quoted exchanges.
EUR_SUFFIXES = (
    ".DE",
    ".F",
    ".AS",
    ".PA",
    ".MC",
    ".MI",
    ".BR",
    ".VI",
    ".LS",
    ".HE",
    ".IR",
)
TRADABLE_TYPES = {"EQUITY", "ETF", "MUTUALFUND"}


@dataclass(frozen=True)
class TickerChoice:
    symbol: str
    confident: bool  # False -> the user should review it
    note: str
    quote_type: str = "EQUITY"  # Yahoo quoteType: EQUITY, ETF or MUTUALFUND


def choose_ticker(quotes: Iterable[dict]) -> TickerChoice | None:
    """Pick the best listing among Yahoo search results.

    :param quotes: Yahoo search "quotes" (dicts with ``symbol`` and ``quoteType``).
    :return: None when nothing tradable was found.
    """
    types = {
        quote["symbol"]: quote.get("quoteType", "EQUITY")
        for quote in quotes
        if quote.get("symbol") and quote.get("quoteType", "EQUITY") in TRADABLE_TYPES
    }
    symbols = list(types)
    if not symbols:
        return None
    for suffix in EUR_SUFFIXES:
        for symbol in symbols:
            if symbol.upper().endswith(suffix):
                return TickerChoice(
                    symbol, True, f"EUR listing ({suffix}).", types[symbol]
                )
    return TickerChoice(
        symbols[0],
        False,
        "No EUR listing found: prices will be in another currency. Review the ticker.",
        types[symbols[0]],
    )
