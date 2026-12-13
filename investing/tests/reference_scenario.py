# Copyright 2026 Daniel Cejudo Echeverry
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
"""Reference scenario for FIFO and tax: operations with results worked out BY HAND.

Single source used by the automated test (``test_reference_scenario``) and by
the local acceptance database (``scripts/load_reference_scenario.py``), so what
you check on screen is exactly what the test checks.

Every expected figure below is computed manually in the comments, independently
of the module code. Fiscal-year cut uses Europe/Madrid; all times are 10:00 UTC.

2024
  ETF B (security): buy 1000 @ 10 (2023-01-10), sell 1000 @ 18 (2024-11-04)
      gain = (18 - 10) x 1000 = 8 000
      tax 2024 = 6 000 x 19 % + 2 000 x 21 % = 1 140 + 420 = 1 560

2025
  ETF A (security), fees count (art. 35 LIRPF):
      buy 10 @ 100 fee 1 (2024-02-01) -> cost 1 001
      buy 10 @ 120 fee 1 (2024-06-01) -> cost 1 201
      sell 15 @ 130 fee 2 (2025-03-03), FIFO: 10 of lot 1 + 5 of lot 2
        lot 1: (130 - 100) x 10 - 1           = 299.00
        lot 2: (130 - 120) x 5  - 1 x 5/10    =  49.50
        sale fee                              =  -2.00
        gain                                  = 346.50
  Share C, sold out -> loss computable even with buys in the 2 months before
  (DGT: no homogeneous shares remain):
      buy 50 @ 20 (2025-04-01), buy 50 @ 18 (2025-05-02), sell 100 @ 15 (2025-05-20)
      loss = (15 - 20) x 50 + (15 - 18) x 50 = -400, deferred 0
  Share D, shares remain -> buys of the 2 months before count, up to what remains:
      buy 100 @ 10 (2024-01-10), buy 30 @ 7 (2025-09-01), sell 100 @ 6 (2025-10-01)
      loss = (6 - 10) x 100 = -400; remaining 30 >= 30 bought -> 30 repurchased
      deferred = 400 x 30/100 = 120 -> computable -280
  Share E, repurchase in the 2 months AFTER, in the next year:
      buy 20 @ 50 (2025-01-15), sell 20 @ 40 (2025-12-15), buy 10 @ 41 (2026-01-20)
      loss = -200; 10 of 20 repurchased -> deferred 100 -> computable -100
  Bitcoin (crypto, prudent 33.5.e: repurchase within the following year):
      buy 0.01 @ 90 000 fee 1 (2025-02-01), sell 0.01 @ 80 000 fee 1 (2025-08-01),
      buy 0.005 @ 85 000 (2025-09-01)
      loss = (80 000 - 90 000) x 0.01 - 1 - 1 = -102; half repurchased
      deferred = 51 -> computable -51
  Ethereum (crypto, its own FIFO, never mixed with Bitcoin):
      buy 1 @ 3 000 (2025-03-01), buy 1 @ 2 000 (2025-06-01), sell 1 @ 2 500 (2025-07-01)
      FIFO -> the unit bought at 3 000: loss -500. Crypto has no "before" window, so the
      June buy does not block it (with the 2-month rule it would): computable -500
  Index Fund F (investment fund, not listed -> 1 year before/after, art. 33.5.g):
      buy 10 @ 100 (2024-12-01), sell 10 @ 90 (2025-04-01), buy 5 @ 95 (2025-11-01)
      loss -100; the November buy is 7 months later, inside 1 year -> 5 repurchased
      deferred = 5 x 10 = 50 -> computable -50
  Share G, deferred in 2024 and released in 2025 (DGT V0913-08):
      buy 10 @ 50 (2024-03-01), sell 10 @ 40 (2024-10-01) -> -100,
      buy 10 @ 42 (2024-11-15) inside 2 months -> 100 deferred in 2024 (computable 0)
      sell 10 @ 45 (2025-06-02), no repurchase around it -> definitive sale:
      own gain (45 - 42) x 10 = +30, releases the 100 -> computable 30 - 100 = -70

  2024 totals are unchanged by Share G (its loss is fully deferred):
      gains 8 000, losses 0, deferred 100, tax 1 560

  Totals 2025 (other savings income typed by the user: 1 000):
      computable per sale: +346.50, -400, -280, -100, -51, -500, -50, -70
      gains 346.50; losses 400 + 280 + 100 + 51 + 500 + 50 + 70 = 1 451
      deferred 120 + 100 + 51 + 50 = 321; released 100
      net = 346.50 - 1 451 = -1 104.50 (net loss)
      offset vs 25 % of other income: min(1 104.50, 250) = 250
      loss carried forward = 1 104.50 - 250 = 854.50
      taxable base = 1 000 - 250 = 750 -> tax 750 x 19 % = 142.50
      tax of other income alone = 1 000 x 19 % = 190
      tax due for investments = 142.50 - 190 = -47.50

  2025 with the crypto criterion "no repurchase rule": Bitcoin computable -102
      losses 1 451 + 51 = 1 502; deferred 321 - 51 = 270
      net = 346.50 - 1 502 = -1 155.50; carried forward 1 155.50 - 250 = 905.50
"""

from datetime import datetime

OTHER_SAVINGS_INCOME_2025 = 1000.0

EXPECTED = {
    2024: {
        "total_gains": 8000.0,
        "total_losses": 0.0,
        "deferred_losses": 100.0,
        "net_gain": 8000.0,
        "taxable_base": 8000.0,
        "tax_attributable": 1560.0,
    },
    2025: {
        "total_gains": 346.50,
        "total_losses": 1451.0,
        "deferred_losses": 321.0,
        "released_losses": 100.0,
        "net_gain": -1104.50,
        "rcm_offset_used": 250.0,
        "loss_to_carryforward": 854.50,
        "taxable_base": 750.0,
        "tax_total": 142.50,
        "tax_attributable": -47.50,
    },
}

EXPECTED_2025_CRYPTO_NO_RULE = {
    "total_losses": 1502.0,
    "deferred_losses": 270.0,
    "net_gain": -1155.50,
    "loss_to_carryforward": 905.50,
}

# Each sale: (asset, sale date) -> (gain, deferred loss, released loss)
EXPECTED_SALES = {
    ("ETF B", "2024-11-04"): (8000.0, 0.0, 0.0),
    ("Share G", "2024-10-01"): (-100.0, 100.0, 0.0),
    ("ETF A", "2025-03-03"): (346.50, 0.0, 0.0),
    ("Index Fund F", "2025-04-01"): (-100.0, 50.0, 0.0),
    ("Share C", "2025-05-20"): (-400.0, 0.0, 0.0),
    ("Share G", "2025-06-02"): (30.0, 0.0, 100.0),
    ("Ethereum", "2025-07-01"): (-500.0, 0.0, 0.0),
    ("Bitcoin", "2025-08-01"): (-102.0, 51.0, 0.0),
    ("Share D", "2025-10-01"): (-400.0, 120.0, 0.0),
    ("Share E", "2025-12-15"): (-200.0, 100.0, 0.0),
}

ASSETS = {
    "ETF A": {"ticker": "REF-A", "asset_type": "etf"},
    "ETF B": {"ticker": "REF-B", "asset_type": "etf"},
    "Share C": {"ticker": "REF-C", "asset_type": "stock"},
    "Share D": {"ticker": "REF-D", "asset_type": "stock"},
    "Share E": {"ticker": "REF-E", "asset_type": "stock"},
    "Share G": {"ticker": "REF-G", "asset_type": "stock"},
    "Index Fund F": {"ticker": "REF-F", "asset_type": "fund"},
    "Bitcoin": {"ticker": "REF-BTC", "asset_type": "crypto", "crypto_symbol": "REFBTC"},
    "Ethereum": {
        "ticker": "REF-ETH",
        "asset_type": "crypto",
        "crypto_symbol": "REFETH",
    },
}

# (date, asset, kind, shares, price, fee) in chronological order.
OPERATIONS = [
    ("2023-01-10", "ETF B", "buy", 1000, 10, 0),
    ("2024-01-10", "Share D", "buy", 100, 10, 0),
    ("2024-02-01", "ETF A", "buy", 10, 100, 1),
    ("2024-06-01", "ETF A", "buy", 10, 120, 1),
    ("2024-03-01", "Share G", "buy", 10, 50, 0),
    ("2024-10-01", "Share G", "sell", 10, 40, 0),
    ("2024-11-04", "ETF B", "sell", 1000, 18, 0),
    ("2024-11-15", "Share G", "buy", 10, 42, 0),
    ("2024-12-01", "Index Fund F", "buy", 10, 100, 0),
    ("2025-01-15", "Share E", "buy", 20, 50, 0),
    ("2025-02-01", "Bitcoin", "buy", 0.01, 90000, 1),
    ("2025-03-01", "Ethereum", "buy", 1, 3000, 0),
    ("2025-03-03", "ETF A", "sell", 15, 130, 2),
    ("2025-04-01", "Index Fund F", "sell", 10, 90, 0),
    ("2025-04-01", "Share C", "buy", 50, 20, 0),
    ("2025-05-02", "Share C", "buy", 50, 18, 0),
    ("2025-05-20", "Share C", "sell", 100, 15, 0),
    ("2025-06-01", "Ethereum", "buy", 1, 2000, 0),
    ("2025-06-02", "Share G", "sell", 10, 45, 0),
    ("2025-07-01", "Ethereum", "sell", 1, 2500, 0),
    ("2025-08-01", "Bitcoin", "sell", 0.01, 80000, 1),
    ("2025-09-01", "Share D", "buy", 30, 7, 0),
    ("2025-09-01", "Bitcoin", "buy", 0.005, 85000, 0),
    ("2025-10-01", "Share D", "sell", 100, 6, 0),
    ("2025-11-01", "Index Fund F", "buy", 5, 95, 0),
    ("2025-12-15", "Share E", "sell", 20, 40, 0),
    ("2026-01-20", "Share E", "buy", 10, 41, 0),
]


def load(env) -> dict:
    """Create the assets and operations. Returns ``{asset name: record}``."""
    Asset = env["investing.company"]
    Portfolio = env["investing.portfolio"]
    assets = {
        name: Asset.create(
            {"name": name, "currency": "EUR", "ticker_state": "ok", **vals}
        )
        for name, vals in ASSETS.items()
    }
    for day, name, kind, shares, price, fee in OPERATIONS:
        when = datetime.fromisoformat(day).replace(hour=10)
        asset = assets[name]
        if kind == "buy":
            Portfolio._register_buy(asset, when, shares, price, fee=fee)
        else:
            position = Portfolio.search([("company_id", "=", asset.id)], limit=1)
            position.sell(shares, price, when, fee=fee)
    return assets
