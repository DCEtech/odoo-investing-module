# Copyright 2026 Daniel Cejudo Echeverry
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
"""Registry of broker parsers.

To add a broker: write a ``BaseParser`` subclass in its own module and add it
to ``PARSERS``. The wizard and the import batch pick it up automatically.
"""

from .base import BaseParser, ImportedOperation, ImportFormatError, ParseResult
from .trade_republic import TradeRepublicParser

PARSERS: dict[str, type[BaseParser]] = {
    parser.code: parser for parser in (TradeRepublicParser,)
}


def get_parser(code: str) -> BaseParser:
    try:
        return PARSERS[code]()
    except KeyError as exc:
        raise ImportFormatError(f"Unknown broker: {code}") from exc


def broker_selection() -> list[tuple[str, str]]:
    return [(code, parser.label) for code, parser in PARSERS.items()]


__all__ = [
    "PARSERS",
    "BaseParser",
    "ImportFormatError",
    "ImportedOperation",
    "ParseResult",
    "broker_selection",
    "get_parser",
]
