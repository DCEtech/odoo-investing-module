# Copyright 2026 Daniel Cejudo Echeverry
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
"""Trade Republic per-operation PDF documents ("Liquidación de valores", "Dividendo").

PDF parsing is inherently fragile: it depends on the layout of a document
that Trade Republic can change at any time (it already did: 2022 documents
show "0,781379 tít." and "05.12.2022"; 2026 ones from the Spanish branch drop
"tít." and use "2026-02-04"). Hence:

* the parser works on the document STRUCTURE (position row before "ISIN:",
  signed lines with a currency, "EUR/XXX" exchange rate), not on fixed
  positions, and accepts Spanish, German, English and Italian wording;
* anything it cannot read with certainty becomes an error for that file,
  never a guessed number.

The CSV export remains the preferred source; PDFs complete it.
"""

from __future__ import annotations

import hashlib
import io
import re
from datetime import datetime, timezone
from zoneinfo import ZoneInfo

from .base import (
    BaseParser,
    ImportedOperation,
    ImportFormatError,
    ParseResult,
    parse_number,
)

BROKER_TZ = ZoneInfo("Europe/Berlin")  # documents state "(Europe/Berlin)"

NUM = r"-?\d[\d.,]*"
DATE = r"(\d{2}\.\d{2}\.\d{4}|\d{4}-\d{2}-\d{2})"
ISIN_RE = re.compile(r"ISIN:?\s*([A-Z]{2}[A-Z0-9]{9}\d)")
# "<name> <qty> [tít.] <price> <CUR> <amount> <CUR>" (name may contain digits)
POSITION_RE = re.compile(
    rf"^(?P<name>.*?)\s*(?P<qty>{NUM})\s*(?:tít\.|Stk\.|Pz\.|pcs\.|titres|Stück)?\s+"
    rf"(?P<price>{NUM})\s+(?P<pcur>[A-Z]{{3}})\s+(?P<amount>{NUM})\s+(?P<cur>[A-Z]{{3}})$"
)
# A label with at least one letter followed by a negative amount: fees and taxes.
SIGNED_LINE_RE = re.compile(
    r"^(?P<label>.*?[^\d\s].*?)\s+(?P<amount>-\d[\d.,]*)\s+(?P<cur>[A-Z]{3})$"
)
FX_RE = re.compile(rf"(?P<rate>{NUM})\s+EUR/(?P<cur>[A-Z]{{3}})")
EXECUTION_ID_RE = re.compile(
    r"(?:EJECUCI[ÓO]N|AUSF[ÜU]HRUNG|EXECUTION|ESECUZIONE)\s+([0-9a-f]{4}-[0-9a-f]{4})",
    re.I,
)
FOOTER_ID_RE = re.compile(r"/\s*(\d{6,})\s*/\s*([0-9a-f]{4}-[0-9a-f]{4})\s*$")
BOOKING_DATE_RE = re.compile(rf"{DATE}\s+{NUM}\s+[A-Z]{{3}}$")
HEADER_DATE_RE = re.compile(rf"(?:FECHA|DATUM|DATA|DATE)\s+{DATE}")
TIME_RE = re.compile(r"(\d{1,2}:\d{2})")
CRYPTO_MARKERS = ("CRIPTO", "KRYPTO", "CRYPTO")
NAME_SYMBOL_RE = re.compile(r"^(?P<name>.*?)\s*\((?P<symbol>[A-Z0-9]{2,10})\)$")

DIVIDEND_TITLES = {
    "DIVIDENDO",
    "DIVIDENDE",
    "DIVIDEND",
    "DISTRIBUCIÓN",
    "AUSSCHÜTTUNG",
    "DISTRIBUTION",
}
SAVINGS_MARKERS = (
    "PLAN DE INVERSIÓN",
    "SPARPLAN",
    "SAVINGS PLAN",
    "PIANO DI ACCUMULO",
    "SAVEBACK",
)
SELL_RE = re.compile(r"(venta|verkauf|sell|vendita|vente)", re.I)
BUY_RE = re.compile(r"(compra|kauf|buy|acquisto|achat)", re.I)
SUMMARY_RE = re.compile(
    r"(order|orden|ejecuci[óo]n|ausf[üu]hrung|execution|esecuzione)", re.I
)
FEE_RE = re.compile(
    r"(tarifa|comisi|coste|fremdkosten|geb[üu]hr|fee|commission|costi)", re.I
)
TAX_RE = re.compile(
    r"(retenci|impuesto|steuer|ritenuta|withholding|tax|imposta|solidarit)", re.I
)


def pdf_reader_class():
    """``PdfReader`` with the modern API (pypdf, or PyPDF2 >= 2), or None.

    Odoo 19.0 ships pypdf on Python 3.13+, PyPDF2 2.x on 3.11 and 3.12, and
    PyPDF2 1.26 on 3.10, whose API is too old: there PDF import needs pypdf.
    """
    try:
        from pypdf import PdfReader
    except ImportError:
        try:
            from PyPDF2 import PdfReader
        except ImportError:
            return None
    return PdfReader


def pdf_to_text(content: bytes) -> str:
    """Extract the text layer of a PDF document."""
    reader_class = pdf_reader_class()
    if reader_class is None:
        raise ImportFormatError(
            "PDF import needs the Python library pypdf (pip install pypdf)."
        )
    try:
        reader = reader_class(io.BytesIO(content))
        if reader.is_encrypted:
            raise ImportFormatError("The PDF is password protected.")
        return "\n".join(page.extract_text() or "" for page in reader.pages)
    except ImportFormatError:
        raise
    except Exception as exc:  # library-specific errors: corrupt or not a PDF
        raise ImportFormatError(f"The PDF could not be read: {exc}") from exc


def _to_utc(day: str, time: str | None) -> datetime:
    fmt = "%Y-%m-%d" if "-" in day else "%d.%m.%Y"
    value = datetime.strptime(day, fmt)
    if time:
        hours, minutes = (int(part) for part in time.split(":"))
        value = value.replace(hour=hours, minute=minutes)
    else:
        value = value.replace(hour=12)  # no time: midday avoids crossing the UTC date
    return value.replace(tzinfo=BROKER_TZ).astimezone(timezone.utc).replace(tzinfo=None)


class TradeRepublicPdfParser(BaseParser):
    code = "trade_republic"
    label = "Trade Republic (PDF document)"

    def parse(self, content: bytes) -> ParseResult:
        return self.parse_text(pdf_to_text(content))

    def parse_text(self, text: str) -> ParseResult:
        lines = [re.sub(r"\s+", " ", line).strip() for line in text.splitlines()]
        lines = [line for line in lines if line]
        if not any("TRADE REPUBLIC" in line.upper() for line in lines):
            raise ImportFormatError("This is not a Trade Republic document.")
        return ParseResult(operations=[self._parse_document(lines, text)])

    # ------------------------------------------------------------------
    def _parse_document(self, lines: list[str], text: str) -> ImportedOperation:
        upper = text.upper()
        isin_index, isin = next(
            (
                (i, m.group(1))
                for i, line in enumerate(lines)
                if (m := ISIN_RE.search(line))
            ),
            (None, ""),
        )
        crypto_symbol = ""
        if isin_index is not None:
            position = self._find_position(lines, isin_index)
            name = position["name"].strip()
        elif any(marker in upper for marker in CRYPTO_MARKERS):
            # Crypto has no ISIN: the asset is identified by "Bitcoin (BTC)".
            position = self._find_position(lines, len(lines), window=len(lines))
            named = NAME_SYMBOL_RE.match(position["name"].strip())
            if not named:
                raise ImportFormatError(
                    "Crypto document without a symbol such as (BTC)."
                )
            name, crypto_symbol = named["name"], named["symbol"]
        else:
            raise ImportFormatError("No ISIN found in the document.")

        is_dividend = any(line.upper() in DIVIDEND_TITLES for line in lines)
        savings_plan = any(marker in upper for marker in SAVINGS_MARKERS)
        summary = next(
            (
                line
                for line in lines
                if SUMMARY_RE.search(line) and re.search(DATE, line)
            ),
            "",
        )
        if is_dividend:
            op_type = "dividend"
        elif savings_plan:
            op_type = "buy"
        elif SELL_RE.search(summary):
            op_type = "sell"
        elif BUY_RE.search(summary):
            op_type = "buy"
        else:
            raise ImportFormatError(
                "Unknown document type (not a buy, sale or dividend)."
            )

        fee = tax = 0.0
        for line in lines:
            if line.upper().startswith(("TOTAL", "SUBTOTAL", "TOTALE")):
                continue
            match = SIGNED_LINE_RE.match(line)
            if not match:
                continue
            label, amount = match["label"], abs(parse_number(match["amount"]))
            if TAX_RE.search(label):
                tax += amount
            elif FEE_RE.search(label):
                fee += amount

        shares = abs(parse_number(position["qty"]))
        price = abs(parse_number(position["price"]))
        gross = abs(parse_number(position["amount"]))
        currency = position["cur"]
        message = (
            "Saveback: bonus from the broker invested for you."
            if "SAVEBACK" in upper
            else ""
        )
        fx = FX_RE.search(text)
        if currency != "EUR" and fx and fx["cur"] == currency:
            # Spanish tax law: convert at the exchange rate of the operation date.
            rate = parse_number(fx["rate"])
            gross, tax, fee, price = (v / rate for v in (gross, tax, fee, price))
            message = f"Converted from {currency} at {rate} {currency}/EUR."
            currency = "EUR"

        return ImportedOperation(
            external_id=self._external_id(text),
            date=self._operation_date(lines, summary, is_dividend),
            op_type=op_type,
            isin=isin,
            crypto_symbol=crypto_symbol,
            name=name,
            shares=0.0 if is_dividend else shares,
            price=0.0 if is_dividend else price,
            amount=gross,
            fee=fee,
            tax=tax,
            currency=currency,
            savings_plan=savings_plan,
            raw_type=f"PDF/{op_type.upper()}{'/SAVINGS_PLAN' if savings_plan else ''}",
            message=message,
        )

    @staticmethod
    def _find_position(lines: list[str], isin_index: int, window: int = 4):
        # The position row sits just above the ISIN, sometimes with a second
        # line of the security name in between. Crypto: search the whole document.
        for line in reversed(lines[max(0, isin_index - window) : isin_index]):
            if match := POSITION_RE.match(line):
                return match
        raise ImportFormatError(
            "The position row (quantity, price, amount) was not found."
        )

    @staticmethod
    def _operation_date(lines: list[str], summary: str, is_dividend: bool) -> datetime:
        if is_dividend:
            # Payment (value) date of the cash booking; header date as fallback.
            for line in lines:
                if match := BOOKING_DATE_RE.search(line):
                    return _to_utc(match.group(1), None)
        elif summary and (day := re.search(DATE, summary)):
            time = TIME_RE.search(summary[day.end() :])
            return _to_utc(day.group(1), time.group(1) if time else None)
        for line in lines:
            if match := HEADER_DATE_RE.search(line):
                return _to_utc(match.group(1), None)
        raise ImportFormatError("The operation date was not found.")

    @staticmethod
    def _external_id(text: str) -> str:
        if match := EXECUTION_ID_RE.search(text):
            return f"pdf:{match.group(1)}"
        for line in reversed(text.splitlines()):
            if match := FOOTER_ID_RE.search(line.strip()):
                return f"pdf:{match.group(1)}-{match.group(2)}"
        return "pdf:" + hashlib.sha256(text.encode()).hexdigest()[:16]
