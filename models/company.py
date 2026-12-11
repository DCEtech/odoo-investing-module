from odoo import models, fields, api
import logging
from datetime import timedelta
from ..services.ticker_resolver import choose_ticker
from ..services.yfinance_service import YFinanceService

_logger = logging.getLogger(__name__)

class InvestingCompany(models.Model):
    _name = 'investing.company'
    _description = 'Investing Company'

    name = fields.Char(string="Company Name", required=True)
    ticker = fields.Char(string="Ticker", required=True)
    isin = fields.Char(
        string="ISIN", index=True, copy=False,
        help="International Securities Identification Number. Used to match broker imports.",
    )
    asset_type = fields.Selection(
        selection=[("security", "Security"), ("crypto", "Crypto")],
        default="security", required=True,
    )
    crypto_symbol = fields.Char(
        index=True, copy=False,
        help="Crypto assets have no ISIN: broker imports match them by symbol (BTC, ETH...).",
    )
    ticker_state = fields.Selection(
        selection=[
            ("pending", "To resolve"),
            ("review", "To review"),
            ("ok", "Confirmed"),
        ],
        default="ok",
        required=True,
        help="Assets created by an import get their Yahoo ticker resolved from the ISIN "
        "in the background. 'To review': found, but not in EUR.",
    )
    ticker_note = fields.Char(readonly=True)
    sector = fields.Char(string="Sector")
    currency = fields.Char(string="Currency")
    current_price = fields.Float(string="Current Price")
    last_update = fields.Datetime(string="Last Update")

    _isin_uniq = models.Constraint("UNIQUE (isin)", "Another asset already has this ISIN.")
    _crypto_symbol_uniq = models.Constraint(
        "UNIQUE (crypto_symbol)", "Another asset already has this crypto symbol."
    )

    def action_sync_data(self):
        service = YFinanceService()
        data = service.get_company_data(self.ticker)
        price = data.get('currentPrice') or data.get('regularMarketPrice') or 0.0
        self.write({
            'current_price': price,
            'sector': data.get('sector', ''),
            'currency': data.get('currency', ''),
            'last_update': fields.Datetime.now(),
        })
        # From the first operation, so the performance chart covers all of it.
        first = self.env["investing.buy.sell.history"].search(
            [("company_id", "=", self.id)], order="date asc", limit=1
        )
        start = first.date.date() if first else None
        if start and start > fields.Date.today() - timedelta(days=365):
            start = None  # the default "1y" period already covers it
        history = service.get_price_history(self.ticker, start=start)
        self.env['investing.price.history'].search([('company_id', '=', self.id)]).unlink()
        records = []
        for date, row in history.iterrows():
            records.append({
                'company_id': self.id,
                'date': date.date(),
                'close_price': row['Close'],
                'volume': row['Volume'],
            })
        self.env['investing.price.history'].create(records)


    def write(self, vals):
        # A ticker typed by the user is a confirmed ticker.
        if "ticker" in vals and "ticker_state" not in vals:
            vals = {**vals, "ticker_state": "ok", "ticker_note": False}
        return super().write(vals)

    def action_confirm_ticker(self) -> bool:
        self.write({"ticker_state": "ok", "ticker_note": False})
        return True

    def action_resolve_ticker(self) -> bool:
        """Button: resolve from the ISIN now and sync prices."""
        service = YFinanceService()
        for asset in self.filtered("isin"):
            if asset._resolve_ticker(service):
                asset.action_sync_data()
        return True

    def _resolve_ticker(self, service: YFinanceService) -> bool:
        """Find the Yahoo ticker for the ISIN. Returns True when a ticker was set."""
        self.ensure_one()
        choice = choose_ticker(service.search_isin(self.isin))
        if not choice:
            self.write({
                "ticker_state": "pending",
                "ticker_note": self.env._("No listing found on Yahoo Finance for this ISIN."),
            })
            return False
        self.write({
            "ticker": choice.symbol,
            "ticker_state": "ok" if choice.confident else "review",
            "ticker_note": choice.note,
        })
        return True

    @api.model
    def _cron_resolve_pending_tickers(self, limit: int = 20) -> None:
        """Background job after imports: resolve tickers from ISIN and sync prices.

        Covers both assets whose ticker is still the ISIN placeholder and
        assets that already have a valid ticker (crypto "BTC-EUR", resolved
        ones) but were never synced, so new positions get a price right away.
        Network calls never run inside an import request, and one failing
        asset does not stop the others.
        """
        service = YFinanceService()
        assets = self.search(
            [
                "|",
                "&", ("ticker_state", "=", "pending"), ("isin", "!=", False),
                "&", ("ticker_state", "!=", "pending"), ("last_update", "=", False),
            ],
            limit=limit,
        )
        for asset in assets:
            try:
                with self.env.cr.savepoint():
                    if asset.ticker_state != "pending" or asset._resolve_ticker(service):
                        asset.action_sync_data()
            except Exception as error:  # network/Yahoo errors: log, retry next run
                self.env.invalidate_all()
                _logger.warning("Ticker/price sync failed for %s: %s", asset.display_name, error)
                asset.ticker_note = self.env._("Lookup failed, will retry: %s", error)

    @api.model
    def action_sync_all_companies(self): 
        # Pending assets still carry the ISIN as placeholder ticker: Yahoo would fail.
        companies = self.search([("ticker_state", "!=", "pending")])
        for company in companies:
            try: 
                company.action_sync_data()
            except Exception as e:
                _logger.error("Failed to sync comapny %s: %s", company.ticker, str(e))
    
