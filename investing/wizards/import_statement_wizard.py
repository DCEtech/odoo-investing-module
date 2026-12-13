# Copyright 2026 Daniel Cejudo Echeverry
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
from pathlib import PurePath

from odoo import api, fields, models
from odoo.exceptions import UserError

from ..services.importers import BROKERS, broker_selection, supported_extensions

MAX_FILE_SIZE = 5 * 1024 * 1024  # 5 MB per file
MAGIC = {".pdf": b"%PDF"}  # first bytes a real file of that type must start with


class ImportStatementWizard(models.TransientModel):
    _name = "investing.import.statement.wizard"
    _description = "Import Broker Statement"

    broker = fields.Selection(
        selection="_selection_broker", required=True, default="trade_republic"
    )
    attachment_ids = fields.Many2many(
        "ir.attachment",
        string="Files",
        required=True,
        help="One CSV transaction export and/or one PDF per operation. "
        "Several files can be uploaded at once.",
    )
    create_missing_assets = fields.Boolean(
        default=True,
        help="Create an asset for every ISIN that does not exist yet.",
    )

    @api.model
    def _selection_broker(self) -> list[tuple[str, str]]:
        return broker_selection()

    def _check_files(self) -> None:
        """Validate type and size before any parser touches the content."""
        self.ensure_one()
        allowed = supported_extensions(self.broker)
        for attachment in self.attachment_ids:
            extension = PurePath(attachment.name or "").suffix.lower()
            if extension not in allowed:
                raise UserError(
                    self.env._(
                        "%(file)s: only %(types)s files are accepted.",
                        file=attachment.name,
                        types=", ".join(allowed),
                    )
                )
            content = attachment.raw or b""
            if len(content) > MAX_FILE_SIZE:
                raise UserError(
                    self.env._("%(file)s is larger than 5 MB.", file=attachment.name)
                )
            magic = MAGIC.get(extension)
            if magic and not content.startswith(magic):
                raise UserError(
                    self.env._("%(file)s is not a valid PDF.", file=attachment.name)
                )
            if extension == ".csv" and b"\x00" in content[:4096]:
                raise UserError(
                    self.env._("%(file)s is not a text CSV.", file=attachment.name)
                )

    def action_preview(self) -> dict:
        self.ensure_one()
        self._check_files()
        names = self.attachment_ids.mapped("name")
        batch = self.env["investing.import.batch"].create(
            {
                "name": f"{BROKERS[self.broker]} - "
                + (names[0] if len(names) == 1 else self.env._("%s files", len(names))),
                "broker": self.broker,
                "create_missing_assets": self.create_missing_assets,
                "attachment_ids": [fields.Command.set(self.attachment_ids.ids)],
            }
        )
        # Keep the originals attached to the batch: traceability of every figure.
        self.attachment_ids.write({"res_model": batch._name, "res_id": batch.id})
        batch._parse()
        return {
            "type": "ir.actions.act_window",
            "res_model": batch._name,
            "res_id": batch.id,
            "view_mode": "form",
            "target": "current",
        }
