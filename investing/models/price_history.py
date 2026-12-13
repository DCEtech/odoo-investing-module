from odoo import fields, models


class PriceHistory(models.Model):
    _name = "investing.price.history"
    _description = "Investing Price History"
    _order = "date desc"

    company_id = fields.Many2one("investing.company", required=True)
    date = fields.Date(required=True)
    close_price = fields.Float(aggregator="avg")
    volume = fields.Float()
