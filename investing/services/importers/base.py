# Copyright 2026 Daniel Cejudo Echeverry
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
"""Broker-agnostic import primitives (no Odoo dependency).

Every broker parser turns a raw statement into a list of
:class:`ImportedOperation`. The Odoo side only knows this normalized shape,
so adding a broker means adding a parser, never touching the wizard.
"""

from __future__ import annotations

import csv
import io
import re
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from datetime import datetime
from typing import Literal

OperationType = Literal["buy", "sell", "dividend", "unsupported"]

ISIN_RE = re.compile(r"^[A-Z]{2}[A-Z0-9]{9}[0-9]$")
# Trade Republic identifies crypto with pseudo-ISINs such as XF000BTC0017.
TR_CRYPTO_PSEUDO_ISIN_RE = re.compile(r"^XF000([A-Z0-9]{2,6}?)\d{4}$")
CRYPTO_SYMBOL_RE = re.compile(r"^[A-Z0-9]{2,10}$")


class ImportFormatError(ValueError):
    """The file is not in the format the parser expects (wrong broker/revision)."""


@dataclass(frozen=True)
class ImportedOperation:
    """One normalized booking. Quantities and money are always positive."""

    external_id: str  # broker's unique id -> idempotency key
    date: datetime  # naive UTC, as Odoo stores Datetime
    op_type: OperationType
    isin: str = ""
    crypto_symbol: str = ""  # set instead of isin for crypto assets (e.g. "BTC")
    name: str = ""
    shares: float = 0.0
    price: float = 0.0
    amount: float = 0.0  # gross amount, without fee and tax
    fee: float = 0.0
    tax: float = 0.0
    currency: str = "EUR"
    savings_plan: bool = False
    raw_type: str = ""  # broker's own category/type, for the preview
    message: str = ""  # why it is unsupported, or a warning

    @property
    def asset_key(self) -> str:
        """Identifier of the asset: its ISIN, or CRYPTO:<symbol>."""
        return self.isin or f"CRYPTO:{self.crypto_symbol}"


@dataclass
class ParseResult:
    operations: list[ImportedOperation] = field(default_factory=list)
    # Rows deliberately left out (cash movements without a security), by raw type.
    ignored: dict[str, int] = field(default_factory=dict)
    duplicated_in_file: int = 0


class BaseParser(ABC):
    """Contract every broker parser fulfils."""

    code: str = ""  # selection key, e.g. "trade_republic"
    label: str = ""

    @abstractmethod
    def parse(self, content: bytes) -> ParseResult:
        """Parse the raw file. Must raise ImportFormatError on a foreign format."""


# ---------------------------------------------------------------------------
# Helpers shared by CSV-based parsers
# ---------------------------------------------------------------------------
def decode(content: bytes) -> str:
    """UTF-8 (with or without BOM) first, Latin-1 as a last resort."""
    try:
        return content.decode("utf-8-sig")
    except UnicodeDecodeError:
        return content.decode("latin-1")


def read_csv(text: str) -> list[dict[str, str]]:
    """Read a CSV whose delimiter is ',' or ';', keyed by lower-case header."""
    first_line = text.splitlines()[0] if text else ""
    delimiter = ";" if first_line.count(";") > first_line.count(",") else ","
    reader = csv.DictReader(io.StringIO(text), delimiter=delimiter)
    if not reader.fieldnames:
        raise ImportFormatError("The file is empty or has no header.")
    reader.fieldnames = [(name or "").strip().lower() for name in reader.fieldnames]
    return [{k: (v or "").strip() for k, v in row.items() if k} for row in reader]


def parse_number(value: str) -> float:
    """Parse '1234.5', '1.234,5', '1,234.5', '-0,25' or '' (-> 0.0)."""
    value = (value or "").strip().replace(" ", "").replace(" ", "")
    if not value:
        return 0.0
    if "," in value and "." in value:
        # The right-most separator is the decimal one.
        if value.rfind(",") > value.rfind("."):
            value = value.replace(".", "").replace(",", ".")
        else:
            value = value.replace(",", "")
    elif "," in value:
        value = value.replace(",", ".")
    try:
        return float(value)
    except ValueError as exc:
        raise ImportFormatError(f"Invalid number: {value!r}") from exc
