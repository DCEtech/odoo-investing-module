# Copyright 2026 Daniel Cejudo Echeverry
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
"""Trade Republic "Transaction export" CSV (app >= 4.2616, April 2026).

Format facts used here, checked against the anonymised real exports in the
test suite of Portfolio Performance (TransactionExport01-06.csv):

* Header: datetime;date;account_type;category;type;asset_class;name;symbol;
  shares;price;amount;fee;tax;currency;original_amount;original_currency;
  fx_rate;description;transaction_id;... (',' or ';', quoted or not).
* One row per booking, securities and cash account together. ``account_type``
  is DEFAULT for the main account; other accounts (JUNIOR) are not imported.
* Columns are read by NAME, never by position; extra columns are ignored.
* ``category``: TRADING (buys/sells), CASH (dividends, interest, transfers,
  card payments...), CORPORATE_ACTION (splits, mergers...).
* ``symbol`` holds the ISIN (crypto: the plain symbol, e.g. BTC); ``shares``
  is negative when shares leave the account (a sale); ``amount`` is gross in
  EUR; ``fee`` and ``tax`` have their own signed columns; ``transaction_id``
  is unique per booking.
* Savings plans are ``TRADING/BUY`` rows: only ``description`` tells them
  ("Savings plan execution ...").
* A corrected dividend is booked three times: the original, its reversal
  (negative amount, opposite tax) and the corrected dividend. An original and
  its reversal found in the same file cancel each other out.

Anything not understood with certainty is returned as ``unsupported`` with a
reason, so the preview shows it instead of importing a wrong number.
"""

from __future__ import annotations

from dataclasses import replace
from datetime import datetime, timezone
from zoneinfo import ZoneInfo

from .base import (
    CRYPTO_SYMBOL_RE,
    ISIN_RE,
    TR_CRYPTO_PSEUDO_ISIN_RE,
    BaseParser,
    ImportedOperation,
    ImportFormatError,
    ParseResult,
    decode,
    parse_number,
    read_csv,
)

BROKER_TZ = ZoneInfo("Europe/Berlin")  # naive timestamps are German local time

REQUIRED_COLUMNS = {"category", "type", "symbol", "shares", "amount", "transaction_id"}

# Raw `type` values that mean "executed by a savings plan". Kept as data so a
# real export can extend it without touching the logic.
SAVINGS_PLAN_MARKERS = (
    "SAVINGS_PLAN",
    "SAVINGSPLAN",
    "SAVINGS PLAN",
    "SPARPLAN",
    "PLAN DE INVERSIÓN",
)
DIVIDEND_MARKERS = ("DIVIDEND", "DISTRIBUTION", "AUSSCHUETTUNG")
MAIN_ACCOUNTS = ("", "DEFAULT")
REVERSAL_MESSAGE = "Negative dividend (reversal): review manually."
CANCELLED_MESSAGE = (
    "Dividend cancelled by a later correction in the same file: not imported. "
    "If it was imported before, delete it."
)
CANCELLED_REVERSAL_MESSAGE = "Reversal of a dividend in the same file: not imported."


def _parse_datetime(row: dict[str, str]) -> datetime:
    raw = row.get("datetime") or row.get("date") or ""
    if not raw:
        raise ImportFormatError("Row without datetime/date.")
    try:
        value = datetime.fromisoformat(raw.replace("Z", "+00:00"))
    except ValueError:
        try:
            value = datetime.strptime(raw, "%d.%m.%Y")
        except ValueError as exc:
            raise ImportFormatError(f"Unrecognized date: {raw!r}") from exc
    if value.tzinfo is None:
        value = value.replace(tzinfo=BROKER_TZ)
    return value.astimezone(timezone.utc).replace(tzinfo=None)


class TradeRepublicParser(BaseParser):
    code = "trade_republic"
    label = "Trade Republic (CSV transaction export)"

    def parse(self, content: bytes) -> ParseResult:
        rows = read_csv(decode(content))
        if not rows:
            raise ImportFormatError("The file has no rows.")
        missing = REQUIRED_COLUMNS - rows[0].keys()
        if missing or not ({"datetime", "date"} & rows[0].keys()):
            raise ImportFormatError(
                "This is not a Trade Republic transaction export. Missing columns: "
                + ", ".join(sorted(missing or {"datetime"}))
            )

        result = ParseResult()
        seen: set[str] = set()
        for row in rows:
            external_id = row["transaction_id"]
            if external_id in seen:
                result.duplicated_in_file += 1
                continue
            seen.add(external_id)
            operation = self._parse_row(row)
            if operation is None:
                key = f"{row['category']}/{row['type']}" or "?"
                result.ignored[key] = result.ignored.get(key, 0) + 1
            else:
                result.operations.append(operation)
        result.operations.sort(key=lambda op: (op.date, op.external_id))
        self._cancel_reversed_dividends(result.operations)
        return result

    @staticmethod
    def _cancel_reversed_dividends(operations: list[ImportedOperation]) -> None:
        """Pair each dividend reversal with the earlier dividend it cancels.

        Both rows stay in the preview, marked as not imported, so the
        corrected dividend booked afterwards is the only one counted. A
        reversal whose original is not in the file is left for manual review.
        """
        open_dividends: list[int] = []
        for index, op in enumerate(operations):
            if op.op_type == "dividend":
                open_dividends.append(index)
                continue
            if op.message != REVERSAL_MESSAGE:
                continue
            for original_index in open_dividends:
                original = operations[original_index]
                if (
                    original.asset_key == op.asset_key
                    and round(original.amount - op.amount, 2) == 0
                    and round(original.tax - op.tax, 2) == 0
                ):
                    open_dividends.remove(original_index)
                    operations[original_index] = replace(
                        original,
                        op_type="unsupported",
                        message=CANCELLED_MESSAGE,
                    )
                    operations[index] = replace(op, message=CANCELLED_REVERSAL_MESSAGE)
                    break

    def _parse_row(self, row: dict[str, str]) -> ImportedOperation | None:
        category = row["category"].upper()
        raw_type = row["type"].upper()
        symbol = row["symbol"].upper()
        if not symbol:
            return None  # pure cash movement (transfer, card, interest...)
        # Crypto: plain symbol ("BTC") or TR pseudo-ISIN ("XF000BTC0017").
        crypto = ""
        if pseudo := TR_CRYPTO_PSEUDO_ISIN_RE.match(symbol):
            crypto = pseudo.group(1)
        elif not ISIN_RE.match(symbol) and CRYPTO_SYMBOL_RE.match(symbol):
            crypto = symbol
        isin = "" if crypto else symbol

        shares = parse_number(row["shares"])
        amount = parse_number(row["amount"])
        common = {
            "external_id": row["transaction_id"],
            "date": _parse_datetime(row),
            "isin": isin,
            "crypto_symbol": crypto,
            "name": row.get("name", ""),
            "currency": (row.get("currency") or "EUR").upper(),
            "fee": abs(parse_number(row.get("fee", ""))),
            "tax": abs(parse_number(row.get("tax", ""))),
            "raw_type": f"{category}/{raw_type}",
        }

        if row.get("account_type", "").upper() not in MAIN_ACCOUNTS:
            return ImportedOperation(
                op_type="unsupported",
                message="Booking of another Trade Republic account (e.g. Junior): "
                "not imported.",
                **common,
            )
        if not crypto and not ISIN_RE.match(isin):
            return ImportedOperation(
                op_type="unsupported", message="Unknown asset identifier.", **common
            )

        if category == "TRADING":
            if not shares:
                return ImportedOperation(
                    op_type="unsupported", message="Trade without shares.", **common
                )
            price = abs(parse_number(row.get("price", ""))) or abs(amount) / abs(shares)
            marker_text = f"{raw_type} {row.get('description', '').upper()}"
            return ImportedOperation(
                op_type="buy" if shares > 0 else "sell",
                shares=abs(shares),
                price=price,
                amount=abs(amount),
                savings_plan=any(
                    marker in marker_text for marker in SAVINGS_PLAN_MARKERS
                ),
                **common,
            )

        if any(marker in raw_type for marker in DIVIDEND_MARKERS):
            if amount < 0:
                return ImportedOperation(
                    op_type="unsupported",
                    message=REVERSAL_MESSAGE,
                    amount=abs(amount),
                    **common,
                )
            return ImportedOperation(op_type="dividend", amount=amount, **common)

        return ImportedOperation(
            op_type="unsupported",
            message="Booking type not supported yet (corporate action, interest...).",
            shares=abs(shares),
            amount=abs(amount),
            **common,
        )
