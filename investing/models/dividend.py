# Copyright 2026 Daniel Cejudo Echeverry
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
from odoo import api, fields, models

AMOUNT_DIGITS = (16, 2)


class InvestingDividend(models.Model):
    """Dividend or distribution received (capital income, art. 25.1 LIRPF)."""

    _name = "investing.dividend"
    _description = "Investing Dividend"
    _order = "date desc, id desc"

    company_id = fields.Many2one(
        "investing.company", string="Asset", required=True, index=True
    )
    date = fields.Datetime(required=True)
    gross_amount = fields.Float(digits=AMOUNT_DIGITS, required=True)
    withholding_tax = fields.Float(
        digits=AMOUNT_DIGITS,
        help="Tax withheld at source. Foreign withholding may be deductible "
        "for international double taxation (art. 80 LIRPF).",
    )
    net_amount = fields.Float(
        compute="_compute_net_amount", store=True, digits=AMOUNT_DIGITS
    )
    currency = fields.Char(default="EUR")
    source = fields.Char(readonly=True)
    external_id = fields.Char(readonly=True, index=True)
    import_batch_id = fields.Many2one(
        "investing.import.batch", readonly=True, ondelete="set null"
    )
    match_key = fields.Char(
        readonly=True,
        index=True,
        help="ISIN|type: finds the same operation coming from another source (CSV vs "
        "PDF).",
    )
    document_id = fields.Many2one(
        "ir.attachment",
        string="Supporting Document",
        readonly=True,
        ondelete="set null",
        help="Broker document (PDF) that proves this operation.",
    )

    _source_external_uniq = models.Constraint(
        "UNIQUE (source, external_id)",
        "This broker dividend has already been imported.",
    )

    @api.depends("gross_amount", "withholding_tax")
    def _compute_net_amount(self) -> None:
        for dividend in self:
            dividend.net_amount = dividend.gross_amount - dividend.withholding_tax
