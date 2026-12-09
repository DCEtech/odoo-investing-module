# Copyright 2026 Daniel Cejudo Echeverry
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
"""Registry of broker parsers: broker -> file format -> parser.

To add a broker or a format: write a ``BaseParser`` subclass in its own module
and register it in ``PARSERS``. The wizard and the import batch pick it up.
"""

from pathlib import PurePath

from .base import BaseParser, ImportedOperation, ImportFormatError, ParseResult
from .trade_republic import TradeRepublicParser
from .trade_republic_pdf import TradeRepublicPdfParser

BROKERS: dict[str, str] = {"trade_republic": "Trade Republic"}

PARSERS: dict[str, dict[str, type[BaseParser]]] = {
    "trade_republic": {".csv": TradeRepublicParser, ".pdf": TradeRepublicPdfParser},
}


def supported_extensions(broker: str) -> tuple[str, ...]:
    return tuple(PARSERS.get(broker, {}))


def get_parser(broker: str, filename: str = "export.csv") -> BaseParser:
    """Pick the parser from the file extension ("x.pdf", "export.csv" or ".csv")."""
    name = (filename or "").lower()
    extension = name if name.startswith(".") else PurePath(name).suffix
    try:
        return PARSERS[broker][extension]()
    except KeyError as exc:
        raise ImportFormatError(
            f"{filename}: format not supported for {BROKERS.get(broker, broker)}."
        ) from exc


def broker_selection() -> list[tuple[str, str]]:
    return list(BROKERS.items())


__all__ = [
    "BROKERS",
    "PARSERS",
    "BaseParser",
    "ImportFormatError",
    "ImportedOperation",
    "ParseResult",
    "broker_selection",
    "get_parser",
    "supported_extensions",
]
