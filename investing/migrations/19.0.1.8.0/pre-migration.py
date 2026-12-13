# Copyright 2026 Daniel Cejudo Echeverry
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
"""Old asset type "security" is split into stock / ETF / fund.

Runs before the new selection is loaded, so no row keeps a value that no longer
exists. The name gives a first guess; the user can correct it in the asset.
"""

import re

_ETF_RE = re.compile(
    r"\b(ETF|ETC|ETN|UCITS|ISHARES|XTRACKERS|VANGUARD|AMUNDI|SPDR|LYXOR|INVESCO|WISDOMTREE)\b",
    re.IGNORECASE,
)
_FUND_RE = re.compile(r"\b(FONDO|FUND|FI|SICAV|INDEX FUND)\b", re.IGNORECASE)


def migrate(cr, version):
    cr.execute("SELECT id, name FROM investing_company WHERE asset_type = 'security'")
    for asset_id, name in cr.fetchall():
        name = name or ""
        kind = (
            "etf"
            if _ETF_RE.search(name)
            else "fund"
            if _FUND_RE.search(name)
            else "stock"
        )
        cr.execute(
            "UPDATE investing_company SET asset_type = %s WHERE id = %s",
            (kind, asset_id),
        )
