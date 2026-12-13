# Copyright 2026 Daniel Cejudo Echeverry
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
import logging
import re
from datetime import timedelta
from pathlib import PurePath

import psycopg2

from odoo import api, fields, models
from odoo.exceptions import UserError, ValidationError

from ..services.asset_type import guess_asset_type
from ..services.importers import ImportFormatError, broker_selection, get_parser

_logger = logging.getLogger(__name__)

LINE_STATUS = [
    ("new", "To import"),
    ("duplicate", "Already imported"),
    ("unknown_asset", "Unknown asset"),
    ("unsupported", "Not supported"),
    ("imported", "Imported"),
    ("error", "Error"),
]
# Same operation seen in a CSV and in a PDF: settlement and weekends can move
# the booking date a few days away from the execution date.
MATCH_WINDOW = timedelta(days=3)
QTY_TOLERANCE = 1e-6
AMOUNT_TOLERANCE = 0.05


def match_key(asset_key: str, op_type: str) -> str:
    """asset_key: ISIN, or CRYPTO:<symbol> for crypto assets."""
    return f"{asset_key}|{op_type}"


def asset_key_of(asset) -> str:
    return asset.isin or f"CRYPTO:{asset.crypto_symbol}"


# Same timestamp: buys before dividends before sells, so a sale can consume
# a lot bought in the same second.
OP_ORDER = {"buy": 0, "dividend": 1, "sell": 2}


class InvestingImportBatch(models.Model):
    """One uploaded broker statement: original file, preview lines and result.

    draft -> preview (parsed, nothing written) -> done (operations created).
    """

    _name = "investing.import.batch"
    _description = "Investing Import Batch"
    _order = "id desc"

    name = fields.Char(required=True, readonly=True)
    broker = fields.Selection(
        selection="_selection_broker", required=True, readonly=True
    )
    state = fields.Selection(
        selection=[("draft", "Draft"), ("preview", "Preview"), ("done", "Imported")],
        default="draft",
        readonly=True,
        copy=False,
    )
    attachment_ids = fields.Many2many(
        "ir.attachment",
        string="Original Files",
        readonly=True,
    )
    create_missing_assets = fields.Boolean(
        default=True,
        help="Create an asset for every ISIN that does not exist yet. Its ticker is "
        "set to the ISIN: edit it before syncing prices with Yahoo Finance.",
    )
    line_ids = fields.One2many("investing.import.batch.line", "batch_id", readonly=True)
    summary = fields.Text(readonly=True)
    count_new = fields.Integer(compute="_compute_counts")
    count_duplicate = fields.Integer(compute="_compute_counts")
    count_unknown_asset = fields.Integer(compute="_compute_counts")
    count_unsupported = fields.Integer(compute="_compute_counts")
    count_imported = fields.Integer(compute="_compute_counts")
    count_error = fields.Integer(compute="_compute_counts")
    has_fifo_warning = fields.Boolean(compute="_compute_counts")

    @api.model
    def _selection_broker(self) -> list[tuple[str, str]]:
        return broker_selection()

    @api.depends("line_ids.status", "line_ids.fifo_warning")
    def _compute_counts(self) -> None:
        for batch in self:
            statuses = batch.line_ids.mapped("status")
            for status, _label in LINE_STATUS:
                batch[f"count_{status}"] = statuses.count(status)
            batch.has_fifo_warning = any(batch.line_ids.mapped("fifo_warning"))

    # ------------------------------------------------------------------
    # Actions
    # ------------------------------------------------------------------
    def action_preview(self) -> bool:
        for batch in self:
            if batch.state == "done":
                raise UserError(self.env._("An imported batch cannot be parsed again."))
            batch._parse()
        return True

    def action_import(self) -> bool:
        self.ensure_one()
        if self.state != "preview":
            raise UserError(self.env._("Preview the file before importing it."))
        # The preview may be outdated: the same file may have been imported from
        # another batch since. Check again against the database right now.
        self._parse()
        to_import = self.line_ids.filtered(lambda line: line.status == "new").sorted(
            key=lambda line: (line.date, OP_ORDER.get(line.op_type, 9), line.id)
        )
        if not to_import:
            # Not an error: the refreshed preview shows every line as already imported.
            self.summary = "\n".join(
                [
                    self.summary or "",
                    self.env._(
                        "Nothing new to import: every operation is already registered."
                    ),
                ]
            )
            return True
        for line in to_import:
            try:
                # One savepoint per line: a failing sale does not undo the rest.
                with self.env.cr.savepoint():
                    line._import_line()
            except (UserError, ValidationError) as error:
                self.env.invalidate_all()  # drop cache values of the rolled-back line
                line.write({"status": "error", "message": str(error)})
            except psycopg2.IntegrityError:
                # Safety net: imported at the same moment by another batch or user.
                # The unique (source, external_id) constraint protects the data.
                self.env.invalidate_all()
                line.write(
                    {
                        "status": "duplicate",
                        "message": self.env._(
                            "Already imported (detected while importing)."
                        ),
                    }
                )
        self.state = "done"
        if self.line_ids.company_id.filtered(
            lambda asset: asset.ticker_state == "pending" or not asset.last_update
        ):
            # Resolve tickers and sync prices in the background, as soon as possible.
            cron = self.env.ref(
                "investing.ir_cron_resolve_tickers", raise_if_not_found=False
            )
            if cron:
                cron._trigger()
        _logger.info(
            "Import batch %s: %s lines imported, %s errors",
            self.id,
            self.count_imported,
            self.count_error,
        )
        return True

    # ------------------------------------------------------------------
    # Business logic
    # ------------------------------------------------------------------
    def _localize_message(self, message: str) -> str:
        """Translate a parser message into the user's language.

        Parsers are pure Python (no Odoo, no translations) and always speak
        English; their messages are translated here, where the language is known.
        Unknown messages are returned unchanged.
        """
        if not message:
            return message
        exact = {
            "Unknown asset identifier.": self.env._("Unknown asset identifier."),
            "Trade without shares.": self.env._("Trade without shares."),
            "Negative dividend (reversal): review manually.": self.env._(
                "Negative dividend (reversal): review manually."
            ),
            "Dividend cancelled by a later correction in the same file: not "
            "imported. If it was imported before, delete it.": self.env._(
                "Dividend cancelled by a later correction in the same file: not "
                "imported. If it was imported before, delete it."
            ),
            "Reversal of a dividend in the same file: not imported.": self.env._(
                "Reversal of a dividend in the same file: not imported."
            ),
            "Booking of another Trade Republic account (e.g. Junior): "
            "not imported.": self.env._(
                "Booking of another Trade Republic account (e.g. Junior): not imported."
            ),
            "Booking type not supported yet (corporate action, "
            "interest...).": self.env._(
                "Booking type not supported yet (corporate action, interest...)."
            ),
            "Saveback: bonus from the broker invested for you.": self.env._(
                "Saveback: bonus from the broker invested for you."
            ),
            "The file is empty or has no header.": self.env._(
                "The file is empty or has no header."
            ),
            "The file has no rows.": self.env._("The file has no rows."),
            "Row without datetime/date.": self.env._("Row without date."),
            "PDF import needs the Python library pypdf (pip install pypdf).": (
                self.env._(
                    "PDF import needs the Python library pypdf (pip install pypdf)."
                )
            ),
            "The PDF is password protected.": self.env._(
                "The PDF is password protected."
            ),
            "This is not a Trade Republic document.": self.env._(
                "This is not a Trade Republic document."
            ),
            "Crypto document without a symbol such as (BTC).": self.env._(
                "Crypto document without a symbol such as (BTC)."
            ),
            "No ISIN found in the document.": self.env._(
                "No ISIN found in the document."
            ),
            "Unknown document type (not a buy, sale or dividend).": self.env._(
                "Unknown document type (not a buy, sale or dividend)."
            ),
            "The position row (quantity, price, amount) was not found.": self.env._(
                "The position row (quantity, price, amount) was not found."
            ),
            "The operation date was not found.": self.env._(
                "The operation date was not found."
            ),
        }
        if message in exact:
            return exact[message]
        patterns = [
            (
                r"^Converted from (?P<cur>[A-Z]{3}) at (?P<rate>\S+) [A-Z]{3}/EUR\.$",
                lambda m: self.env._(
                    "Converted from %(cur)s at %(rate)s %(cur)s/EUR.",
                    cur=m["cur"],
                    rate=m["rate"],
                ),
            ),
            (
                r"^Invalid number: (?P<v>.*)$",
                lambda m: self.env._("Invalid number: %s", m["v"]),
            ),
            (
                r"^Unrecognized date: (?P<v>.*)$",
                lambda m: self.env._("Unrecognized date: %s", m["v"]),
            ),
            (
                r"^The PDF could not be read: (?P<v>.*)$",
                lambda m: self.env._("The PDF could not be read: %s", m["v"]),
            ),
            (
                r"^This is not a Trade Republic transaction export\. Missing columns: "
                r"(?P<v>.*)$",
                lambda m: self.env._(
                    "This is not a Trade Republic transaction export. "
                    "Missing columns: %s",
                    m["v"],
                ),
            ),
            (
                r"^(?P<file>.+): format not supported for (?P<broker>.+)\.$",
                lambda m: self.env._(
                    "%(file)s: format not supported for %(broker)s.",
                    file=m["file"],
                    broker=m["broker"],
                ),
            ),
        ]
        for pattern, translate in patterns:
            if match := re.match(pattern, message):
                return translate(match)
        return message

    def _read_files(self) -> tuple[list, list[str], list[str]]:
        """Parse every file. CSV first: it is the most reliable source, so when
        a PDF repeats an operation the CSV version is the one kept."""
        operations, errors, notes = [], [], []
        files = self.attachment_ids.sorted(
            key=lambda a: (
                PurePath(a.name or "").suffix.lower() != ".csv",
                a.name or "",
            )
        )
        for attachment in files:
            try:
                result = get_parser(self.broker, attachment.name).parse(attachment.raw)
            except ImportFormatError as error:
                errors.append(
                    f"{attachment.name}: {self._localize_message(str(error))}"
                )
                continue
            operations += [(op, attachment) for op in result.operations]
            if result.duplicated_in_file:
                notes.append(
                    self.env._(
                        "%(file)s: %(count)s repeated rows skipped.",
                        file=attachment.name,
                        count=result.duplicated_in_file,
                    )
                )
            for kind, count in sorted(result.ignored.items()):
                notes.append(
                    f"{attachment.name}: {kind} ×{count} "
                    + self.env._("(cash, ignored)")
                )
        return operations, errors, notes

    @staticmethod
    def _same_operation(op, date, quantity: float) -> bool:
        if abs(op.date - date) > MATCH_WINDOW:
            return False
        if op.op_type == "dividend":
            return abs(op.amount - quantity) <= AMOUNT_TOLERANCE
        return abs(op.shares - quantity) <= QTY_TOLERANCE

    def _parse(self) -> None:
        self.ensure_one()
        if not self.attachment_ids:
            raise UserError(self.env._("The batch has no file."))
        operations, errors, notes = self._read_files()
        if not operations and errors:
            raise UserError("\n".join(errors))

        ops = [op for op, _att in operations]
        ids = [op.external_id for op in ops]
        keys = list({match_key(op.asset_key, op.op_type) for op in ops})
        History = self.env["investing.buy.sell.history"]
        Dividend = self.env["investing.dividend"]
        already = set(
            History.search(
                [("source", "=", self.broker), ("external_id", "in", ids)]
            ).mapped("external_id")
        ) | set(
            Dividend.search(
                [("source", "=", self.broker), ("external_id", "in", ids)]
            ).mapped("external_id")
        )
        # Fingerprints of operations already in the database (any source).
        known: dict[str, list] = {}
        for record in History.search([("match_key", "in", keys)]):
            known.setdefault(record.match_key, []).append((record.date, record.shares))
        for record in Dividend.search([("match_key", "in", keys)]):
            known.setdefault(record.match_key, []).append(
                (record.date, record.gross_amount)
            )

        isins = list({op.isin for op in ops if op.isin})
        symbols = list({op.crypto_symbol for op in ops if op.crypto_symbol})
        assets = {
            asset_key_of(asset): asset
            for asset in self.env["investing.company"].search(
                ["|", ("isin", "in", isins), ("crypto_symbol", "in", symbols)]
            )
        }
        # Latest registered sale per asset: importing anything older breaks FIFO,
        # because the module does not recompute past sales yet.
        last_sale = dict(
            History._read_group(
                [
                    ("order_type", "=", "sell"),
                    ("company_id", "in", [a.id for a in assets.values()]),
                ],
                ["company_id"],
                ["date:max"],
            )
        )

        accepted: dict[str, list] = {}  # fingerprints accepted earlier in this batch
        vals_list = []
        for op, attachment in operations:
            asset = assets.get(op.asset_key)
            key = match_key(op.asset_key, op.op_type)
            status, message = "new", self._localize_message(op.message)
            if op.op_type == "unsupported":
                status = "unsupported"
            elif op.external_id in already:
                status = "duplicate"
            elif any(self._same_operation(op, d, q) for d, q in known.get(key, [])):
                status = "duplicate"
                message = self.env._(
                    "Same operation already registered from another source."
                )
            elif any(
                self._same_operation(op, d, q)
                for d, q, att in accepted.get(key, [])
                if att != attachment
            ):
                status = "duplicate"
                message = self.env._("Same operation in another file of this upload.")
            elif not asset and not self.create_missing_assets:
                status, message = (
                    "unknown_asset",
                    self.env._("No asset with this ISIN/symbol."),
                )
            elif not asset:
                message = message or self.env._("A new asset will be created.")
            if status == "new":
                quantity = op.amount if op.op_type == "dividend" else op.shares
                accepted.setdefault(key, []).append((op.date, quantity, attachment))
            fifo_warning = bool(
                status == "new"
                and op.op_type in ("buy", "sell")
                and asset
                and last_sale.get(asset)
                and op.date < last_sale[asset]
            )
            if fifo_warning:
                message = self.env._(
                    "Older than sales already registered: FIFO results of those "
                    "sales will not be recomputed."
                )
            vals_list.append(
                {
                    "batch_id": self.id,
                    "attachment_id": attachment.id,
                    "external_id": op.external_id,
                    "date": op.date,
                    "op_type": op.op_type,
                    "raw_type": op.raw_type,
                    "isin": op.isin,
                    "crypto_symbol": op.crypto_symbol,
                    "name": op.name,
                    "company_id": asset.id if asset else False,
                    "shares": op.shares,
                    "price": op.price,
                    "amount": op.amount,
                    "fee": op.fee,
                    "tax": op.tax,
                    "currency": op.currency,
                    "savings_plan": op.savings_plan,
                    "status": status,
                    "message": message,
                    "fifo_warning": fifo_warning,
                }
            )
        self.line_ids.unlink()
        self.env["investing.import.batch.line"].create(vals_list)

        summary = [
            self.env._(
                "%(count)s operations read from %(files)s files.",
                count=len(ops),
                files=len(self.attachment_ids),
            )
        ]
        if errors:
            summary.append(self.env._("Files that could not be read:"))
            summary += [f"  ✗ {error}" for error in errors]
        summary += notes
        self.write({"state": "preview", "summary": "\n".join(summary)})


class InvestingImportBatchLine(models.Model):
    _name = "investing.import.batch.line"
    _description = "Investing Import Batch Line"
    _order = "date, id"

    batch_id = fields.Many2one(
        "investing.import.batch", required=True, ondelete="cascade", index=True
    )
    attachment_id = fields.Many2one("ir.attachment", string="File", readonly=True)
    external_id = fields.Char(required=True)
    date = fields.Datetime(required=True)
    op_type = fields.Selection(
        selection=[
            ("buy", "Buy"),
            ("sell", "Sell"),
            ("dividend", "Dividend"),
            ("unsupported", "Not supported"),
        ],
        required=True,
    )
    raw_type = fields.Char(string="Broker Type")
    isin = fields.Char(string="ISIN")
    crypto_symbol = fields.Char()
    name = fields.Char(string="Security")
    company_id = fields.Many2one("investing.company", string="Asset")
    shares = fields.Float()
    price = fields.Float()
    amount = fields.Float(digits=(16, 2))
    fee = fields.Float(digits=(16, 2))
    tax = fields.Float(digits=(16, 2))
    currency = fields.Char()
    savings_plan = fields.Boolean()
    status = fields.Selection(selection=LINE_STATUS, required=True, default="new")
    message = fields.Char()
    fifo_warning = fields.Boolean()
    history_id = fields.Many2one(
        "investing.buy.sell.history", readonly=True, ondelete="set null"
    )
    dividend_id = fields.Many2one(
        "investing.dividend", readonly=True, ondelete="set null"
    )

    def _get_or_create_asset(self):
        self.ensure_one()
        if self.company_id:
            return self.company_id
        Asset = self.env["investing.company"]
        if self.crypto_symbol:
            asset = Asset.search([("crypto_symbol", "=", self.crypto_symbol)], limit=1)
            vals = {
                "asset_type": "crypto",
                "crypto_symbol": self.crypto_symbol,
                "ticker": f"{self.crypto_symbol}-EUR",  # Yahoo Finance crypto pair
            }
        else:
            asset = Asset.search([("isin", "=", self.isin)], limit=1)
            # Placeholder ticker until the background job resolves it from the ISIN.
            vals = {
                "isin": self.isin,
                "ticker": self.isin,
                "ticker_state": "pending",
                "asset_type": guess_asset_type(self.name),
            }
        if not asset:
            asset = Asset.create(
                {
                    "name": self.name or self.isin or self.crypto_symbol,
                    "currency": self.currency,
                    **vals,
                }
            )
        self.company_id = asset
        return asset

    def _import_line(self) -> None:
        self.ensure_one()
        asset = self._get_or_create_asset()
        is_pdf = (self.attachment_id.name or "").lower().endswith(".pdf")
        keys = {
            "source": self.batch_id.broker,
            "external_id": self.external_id,
            "import_batch_id": self.batch_id.id,
            "match_key": match_key(
                self.isin or f"CRYPTO:{self.crypto_symbol}", self.op_type
            ),
            # A per-operation PDF is the supporting document of that operation.
            "document_id": self.attachment_id.id if is_pdf else False,
        }
        if self.op_type == "dividend":
            self.dividend_id = self.env["investing.dividend"].create(
                {
                    "company_id": asset.id,
                    "date": self.date,
                    "gross_amount": self.amount,
                    "withholding_tax": self.tax,
                    "currency": self.currency,
                    **keys,
                }
            )
        else:
            Portfolio = self.env["investing.portfolio"]
            if self.op_type == "buy":
                Portfolio._register_buy(
                    asset,
                    self.date,
                    self.shares,
                    self.price,
                    self.fee,
                    extra_vals={**keys, "savings_plan": self.savings_plan},
                )
            else:
                position = Portfolio.search([("company_id", "=", asset.id)], limit=1)
                if not position:
                    raise UserError(
                        self.env._(
                            "There is no position of %(asset)s to sell.",
                            asset=asset.display_name,
                        )
                    )
                position.sell(
                    self.shares, self.price, self.date, fee=self.fee, extra_vals=keys
                )
            self.history_id = self.env["investing.buy.sell.history"].search(
                [
                    ("source", "=", keys["source"]),
                    ("external_id", "=", self.external_id),
                ],
                limit=1,
            )
        self.write({"status": "imported", "message": False})
