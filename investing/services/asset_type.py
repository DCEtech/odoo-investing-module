# Copyright 2026 Daniel Cejudo Echeverry
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
"""First guess of the asset type from its name, before Yahoo confirms it."""

import re

# Words that only appear in exchange traded products' names.
_ETF_RE = re.compile(
    r"\b(ETF|ETC|ETN|UCITS|ISHARES|XTRACKERS|VANGUARD|AMUNDI|SPDR|LYXOR|INVESCO|WISDOMTREE)\b",
    re.IGNORECASE,
)
_FUND_RE = re.compile(r"\b(FONDO|FUND|FI|SICAV|INDEX FUND)\b", re.IGNORECASE)


def guess_asset_type(name: str | None) -> str:
    """``etf``, ``fund`` or ``stock``. Crypto is detected by the importer itself."""
    if not name:
        return "stock"
    if _ETF_RE.search(name):
        return "etf"
    if _FUND_RE.search(name):
        return "fund"
    return "stock"
