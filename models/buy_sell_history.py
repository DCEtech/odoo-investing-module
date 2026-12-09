from odoo import fields, models


class BuySellHistory(models.Model):
    _name = "investing.buy.sell.history"
    _description = "Historical buy/sell"

    company_id = fields.Many2one('investing.company', required=True)
    date = fields.Datetime(string='Date time', required=True)
    order_type = fields.Selection([('buy', 'Buy'), ('sell', 'Sell')], required=True)
    shares = fields.Float()
    price = fields.Float(string='Price per Share', aggregator=None)
    fee = fields.Float(
        help="Broker fee of the operation. It is part of the acquisition cost (buy) "
        "or reduces the transmission value (sell), art. 35 LIRPF.",
    )
    remaining_shares = fields.Float()
    realized_profit = fields.Float()
    savings_plan = fields.Boolean(help="Executed by a broker savings plan.")
    # Idempotency: the same broker booking can only be imported once.
    source = fields.Char(readonly=True, help="Origin of the record, e.g. 'trade_republic'.")
    external_id = fields.Char(readonly=True, index=True, help="Broker's booking id.")
    import_batch_id = fields.Many2one("investing.import.batch", readonly=True, ondelete="set null")
    match_key = fields.Char(
        readonly=True, index=True,
        help="ISIN|type: finds the same operation coming from another source (CSV vs PDF).",
    )
    document_id = fields.Many2one(
        "ir.attachment", string="Supporting Document", readonly=True, ondelete="set null",
        help="Broker document (PDF) that proves this operation.",
    )

    _source_external_uniq = models.Constraint(
        "UNIQUE (source, external_id)",
        "This broker operation has already been imported.",
    )
