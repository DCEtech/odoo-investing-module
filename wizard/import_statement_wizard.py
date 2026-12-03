# Copyright 2026 Daniel Cejudo Echeverry
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
import base64
import binascii

from odoo import api, fields, models
from odoo.exceptions import UserError

from ..services.importers import broker_selection

MAX_FILE_SIZE = 5 * 1024 * 1024  # 5 MB: years of history fit in well under 1 MB
ALLOWED_EXTENSIONS = (".csv",)


class ImportStatementWizard(models.TransientModel):
    _name = "investing.import.statement.wizard"
    _description = "Import Broker Statement"

    broker = fields.Selection(
        selection="_selection_broker", required=True, default="trade_republic"
    )
    file = fields.Binary(required=True, attachment=False)
    filename = fields.Char()
    create_missing_assets = fields.Boolean(
        default=True,
        help="Create an asset for every ISIN that does not exist yet.",
    )

    @api.model
    def _selection_broker(self) -> list[tuple[str, str]]:
        return broker_selection()

    def _read_file(self) -> bytes:
        """Validate name and size before anything touches the content."""
        self.ensure_one()
        if not (self.filename or "").lower().endswith(ALLOWED_EXTENSIONS):
            raise UserError(self.env._("Only CSV files are accepted."))
        try:
            content = base64.b64decode(self.file, validate=True)
        except (binascii.Error, ValueError) as error:
            raise UserError(self.env._("The file is corrupted.")) from error
        if len(content) > MAX_FILE_SIZE:
            raise UserError(self.env._("The file is larger than 5 MB."))
        if b"\x00" in content[:4096]:
            raise UserError(self.env._("This is not a text CSV file."))
        return content

    def action_preview(self) -> dict:
        self.ensure_one()
        content = self._read_file()
        label = dict(broker_selection())[self.broker]
        batch = self.env["investing.import.batch"].create({
            "name": f"{label.split(' (')[0]} - {self.filename}",
            "broker": self.broker,
            "create_missing_assets": self.create_missing_assets,
        })
        # Keep the original file: traceability of every imported figure.
        batch.attachment_id = self.env["ir.attachment"].create({
            "name": self.filename,
            "raw": content,
            "mimetype": "text/csv",
            "res_model": batch._name,
            "res_id": batch.id,
        })
        batch._parse()
        return {
            "type": "ir.actions.act_window",
            "res_model": batch._name,
            "res_id": batch.id,
            "view_mode": "form",
            "target": "current",
        }
