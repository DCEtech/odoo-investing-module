from odoo import api, fields, models
from odoo.exceptions import ValidationError


class BuySellHistory(models.Model):
    _name = "investing.buy.sell.history"
    _description = "Historical buy/sell"
    _order = "date desc, id desc"

    company_id = fields.Many2one("investing.company", required=True)
    date = fields.Datetime(string="Date time", required=True)
    order_type = fields.Selection([("buy", "Buy"), ("sell", "Sell")], required=True)
    # Buys and sells added together mean nothing: the position is remaining_shares.
    shares = fields.Float(aggregator=None)
    price = fields.Float(string="Price per Share", aggregator=None)
    fee = fields.Float(
        help="Broker fee of the operation. It is part of the acquisition cost (buy) "
        "or reduces the transmission value (sell), art. 35 LIRPF.",
    )
    remaining_shares = fields.Float()
    realized_profit = fields.Float()
    savings_plan = fields.Boolean(help="Executed by a broker savings plan.")
    # Idempotency: the same broker booking can only be imported once.
    source = fields.Char(
        readonly=True, help="Origin of the record, e.g. 'trade_republic'."
    )
    external_id = fields.Char(readonly=True, index=True, help="Broker's booking id.")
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
        "This broker operation has already been imported.",
    )

    @api.constrains("order_type", "shares", "price", "fee")
    def _check_operation_values(self) -> None:
        """Reject operations that would silently distort FIFO and taxes.

        A buy at price 0 means cost 0: the whole sale would count as gain. A sale
        at price 0 is allowed (worthless shares), a negative fee never is.
        """
        for line in self:
            if line.shares <= 0:
                raise ValidationError(
                    self.env._("The number of shares must be positive.")
                )
            if line.order_type == "buy" and line.price <= 0:
                raise ValidationError(
                    self.env._("The purchase price must be positive.")
                )
            if line.price < 0:
                raise ValidationError(self.env._("The price cannot be negative."))
            if line.fee < 0:
                raise ValidationError(self.env._("The fee cannot be negative."))
