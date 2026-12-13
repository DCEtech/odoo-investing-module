# Copyright 2026 Daniel Cejudo Echeverry
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
"""Load the hand-checked reference scenario into a LOCAL test database.

Usage (never on a real database):
    odoo-bin shell -c <conf> -d inv_escenario < scripts/load_reference_scenario.py

Then open Investing in that database and compare each figure with the
comments of ``tests/reference_scenario.py``.
"""

# ``env`` is provided by ``odoo-bin shell``.
from odoo.addons.investing.tests import reference_scenario as ref

if env["investing.buy.sell.history"].search_count([]):  # noqa: F821
    raise SystemExit(
        "This database already has operations: use an empty test database."
    )

env.user.tz = "Europe/Madrid"  # noqa: F821
# Test database only: let the admin user see and edit the Investing app.
env.ref("base.user_admin").group_ids += env.ref("investing.group_investing_manager")  # noqa: F821
# Fictitious tickers: keep the price jobs from calling Yahoo with them.
for xmlid in (
    "ir_cron_sync_investing_companies",
    "ir_cron_resolve_tickers",
    "ir_cron_refresh_prices",
):
    env.ref(f"investing.{xmlid}").active = False  # noqa: F821
ref.load(env)  # noqa: F821
for year in ref.EXPECTED:
    vals = {"fiscal_year": year}
    if year == 2025:
        vals["other_savings_income"] = ref.OTHER_SAVINGS_INCOME_2025
    env["investing.tax.year"].create(vals).action_compute()  # noqa: F821
env.cr.commit()  # noqa: F821
print(  # pylint: disable=print-used
    "Reference scenario loaded: 9 assets, 27 operations, fiscal years 2024 and 2025."
)
