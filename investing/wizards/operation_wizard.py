# Copyright 2026 Daniel Cejudo Echeverry
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
from odoo import api, fields, models
from odoo.exceptions import UserError
from odoo.tools import float_compare, float_is_zero

QTY_DIGITS = 8


class OperationWizard(models.TransientModel):
    """Manual buy or sell: the user chooses the operation first, then the data.

    Replaces the old "New" button of the portfolio (which always meant "buy")
    and the separate sell wizard. A sale shows its FIFO result before it is
    confirmed, computed by the very same code that records it.
    """

    _name = "investing.operation.wizard"
    _description = "New buy or sell operation"

    operation_type = fields.Selection(
        selection=[("buy", "Buy"), ("sell", "Sell")],
        string="Operation",
    )
    company_id = fields.Many2one("investing.company", string="Asset")
    allowed_company_ids = fields.Many2many(
        "investing.company", compute="_compute_allowed_company_ids"
    )
    date = fields.Datetime(default=fields.Datetime.now)
    shares = fields.Float(string="Number of Shares")
    price = fields.Float(string="Price per Share")
    fee = fields.Float(
        help="Broker fee. Buy: added to the cost. Sell: subtracted from "
        "the proceeds (art. 35 LIRPF)."
    )
    available_shares = fields.Float(
        compute="_compute_available_shares",
        help="Shares held on the chosen date (only lots bought until then can be "
        "sold).",
    )
    total_cost = fields.Float(compute="_compute_preview")
    proceeds = fields.Float(compute="_compute_preview")
    fifo_cost = fields.Float(compute="_compute_preview", string="FIFO Cost")
    estimated_profit = fields.Float(
        compute="_compute_preview", string="Estimated Result"
    )
    preview_error = fields.Char(compute="_compute_preview")

    def _position(self):
        self.ensure_one()
        return self.env["investing.portfolio"].search(
            [("company_id", "=", self.company_id.id)], limit=1
        )

    @api.depends("operation_type")
    def _compute_allowed_company_ids(self) -> None:
        held = self.env["investing.portfolio"].search([("shares", ">", 0)]).company_id
        # Any asset can be bought. Searched once, not inside the loop.
        every = self.env["investing.company"].search([])  # pylint: disable=no-search-all
        for wizard in self:
            wizard.allowed_company_ids = (
                held if wizard.operation_type == "sell" else every
            )

    @api.depends("operation_type", "company_id", "date")
    def _compute_available_shares(self) -> None:
        for wizard in self:
            position = wizard._position() if wizard.company_id and wizard.date else None
            wizard.available_shares = (
                position._held_on(wizard.date) if position else 0.0
            )

    @api.depends("operation_type", "company_id", "date", "shares", "price", "fee")
    def _compute_preview(self) -> None:
        for wizard in self:
            wizard.total_cost = wizard.shares * wizard.price + wizard.fee
            wizard.proceeds = wizard.shares * wizard.price - wizard.fee
            wizard.fifo_cost = wizard.estimated_profit = 0.0
            wizard.preview_error = False
            if (
                wizard.operation_type != "sell"
                or not wizard.company_id
                or not wizard.shares
            ):
                continue
            position = wizard._position()
            if not position:
                wizard.preview_error = self.env._("You do not hold this asset.")
                continue
            try:
                profit, _plan = position._fifo_plan(
                    wizard.shares, wizard.price, wizard.date, wizard.fee
                )
            except UserError as error:
                wizard.preview_error = error.args[0]
                continue
            wizard.estimated_profit = profit
            wizard.fifo_cost = wizard.proceeds - profit

    @api.onchange("operation_type", "company_id")
    def _onchange_suggest_price(self) -> None:
        # Selling: start from the last market price; the user can override it.
        if self.operation_type == "sell" and self.company_id and not self.price:
            self.price = self.company_id.current_price

    def _check_values(self) -> None:
        if not self.operation_type:
            raise UserError(self.env._("Choose whether it is a buy or a sell."))
        if not self.company_id or not self.date:
            raise UserError(self.env._("Fill in the asset and the date."))
        if float_compare(self.shares, 0.0, precision_digits=QTY_DIGITS) <= 0:
            raise UserError(self.env._("The number of shares must be positive."))
        if self.fee < 0:
            raise UserError(self.env._("The fee cannot be negative."))
        if self.operation_type == "buy" and float_is_zero(
            self.price, precision_digits=8
        ):
            raise UserError(self.env._("The purchase price must be positive."))
        if self.price < 0:
            raise UserError(self.env._("The price cannot be negative."))

    def action_confirm(self):
        self.ensure_one()
        self._check_values()
        Portfolio = self.env["investing.portfolio"]
        if self.operation_type == "buy":
            Portfolio._register_buy(
                self.company_id, self.date, self.shares, self.price, fee=self.fee
            )
        else:
            position = self._position()
            if not position:
                raise UserError(self.env._("You do not hold this asset."))
            position.sell(self.shares, self.price, self.date, fee=self.fee)
        return {"type": "ir.actions.client", "tag": "soft_reload"}
