import logging
import re
from datetime import timedelta

from dateutil.relativedelta import relativedelta

from odoo import api, fields, models

from ..services.tax_engine import RepurchaseWindow
from ..services.ticker_resolver import choose_ticker
from ..services.yfinance_service import YFinanceService

_logger = logging.getLogger(__name__)

TWO_MONTHS = relativedelta(months=2)
ONE_YEAR = relativedelta(years=1)
# Yahoo quoteType -> asset type, set when the ticker is resolved from the ISIN.
QUOTE_TYPE_ASSET = {"EQUITY": "stock", "ETF": "etf", "MUTUALFUND": "fund"}

# Live prices come from Kraken's public market data, quoted in EUR. Anything
# that is not a plain symbol is never sent to the browser as a subscription.
LIVE_QUOTE = "EUR"
LIVE_SYMBOL_RE = re.compile(r"^[A-Z0-9]{2,10}$")


class InvestingCompany(models.Model):
    _name = "investing.company"
    _description = "Investing Company"

    name = fields.Char(string="Company Name", required=True)
    ticker = fields.Char(required=True)
    isin = fields.Char(
        string="ISIN",
        index=True,
        copy=False,
        help="International Securities Identification Number. Used to match broker "
        "imports.",
    )
    asset_type = fields.Selection(
        selection=[
            ("stock", "Stock"),
            ("etf", "ETF"),
            ("fund", "Investment Fund"),
            ("crypto", "Crypto"),
        ],
        default="stock",
        required=True,
        help="Decides the tax rules of the asset, e.g. the repurchase window of "
        "losses.",
    )
    listing = fields.Selection(
        selection=[
            ("regulated", "Regulated or equivalent market"),
            ("other", "Other market or not listed"),
        ],
        string="Market",
        compute="_compute_listing",
        store=True,
        readonly=False,
        precompute=True,
        help="Regulated or equivalent: EU/EEA regulated markets and third-country "
        "markets "
        "the European Commission declared equivalent (e.g. NYSE, Nasdaq; DGT "
        "V0778-25). "
        "Losses are blocked by repurchases within 2 months before or after the sale. "
        "Other market or not listed (e.g. non-listed investment funds): 1 year before "
        "or "
        "after (art. 33.5.g LIRPF).",
    )
    crypto_symbol = fields.Char(
        index=True,
        copy=False,
        help="Crypto assets have no ISIN: broker imports match them by symbol (BTC, "
        "ETH...).",
    )
    ticker_state = fields.Selection(
        selection=[
            ("pending", "To resolve"),
            ("review", "To review"),
            ("ok", "Confirmed"),
        ],
        default="ok",
        required=True,
        help="Assets created by an import get their Yahoo ticker resolved from the "
        "ISIN "
        "in the background. 'To review': found, but not in EUR.",
    )
    ticker_note = fields.Char(readonly=True)
    sector = fields.Char()
    currency = fields.Char()
    current_price = fields.Float()
    last_update = fields.Datetime()
    live_symbol = fields.Char(
        compute="_compute_live_symbol",
        help="Market pair shown with a real-time price on screen (crypto only), "
        "e.g. BTC/EUR. Display only: taxes always use your execution prices.",
    )

    _isin_uniq = models.Constraint(
        "UNIQUE (isin)", "Another asset already has this ISIN."
    )
    _crypto_symbol_uniq = models.Constraint(
        "UNIQUE (crypto_symbol)", "Another asset already has this crypto symbol."
    )

    @api.depends("asset_type")
    def _compute_listing(self):
        for asset in self:
            if asset.asset_type == "crypto":
                asset.listing = False
            elif asset.asset_type == "fund":
                asset.listing = asset.listing or "other"
            else:
                asset.listing = asset.listing or "regulated"

    def _get_repurchase_window(
        self, crypto_rule: str = "prudent"
    ) -> RepurchaseWindow | None:
        """Repurchase window of the asset (art. 33.5.e/f/g LIRPF), None = no rule."""
        self.ensure_one()
        if self.asset_type == "crypto":
            # Not "valores": no 33.5.f/g. Prudent reading of 33.5.e: buying the same
            # crypto again within the following year blocks the loss (not settled).
            return (
                RepurchaseWindow(None, ONE_YEAR) if crypto_rule == "prudent" else None
            )
        if self.listing == "other":
            return RepurchaseWindow(ONE_YEAR, ONE_YEAR)
        return RepurchaseWindow(TWO_MONTHS, TWO_MONTHS)

    @api.depends("asset_type", "crypto_symbol", "currency")
    def _compute_live_symbol(self):
        for asset in self:
            symbol = (asset.crypto_symbol or "").strip().upper()
            eligible = (
                asset.asset_type == "crypto"
                and LIVE_SYMBOL_RE.match(symbol)
                and asset.currency in (False, "", LIVE_QUOTE)
            )
            asset.live_symbol = f"{symbol}/{LIVE_QUOTE}" if eligible else False

    def action_sync_data(self):
        service = YFinanceService()
        data = service.get_company_data(self.ticker)
        price = data.get("currentPrice") or data.get("regularMarketPrice") or 0.0
        self.write(
            {
                "current_price": price,
                "sector": data.get("sector", ""),
                "currency": data.get("currency", ""),
                "last_update": fields.Datetime.now(),
            }
        )
        # From the first operation, so the performance chart covers all of it.
        first = self.env["investing.buy.sell.history"].search(
            [("company_id", "=", self.id)], order="date asc", limit=1
        )
        start = first.date.date() if first else None
        if start and start > fields.Date.today() - timedelta(days=365):
            start = None  # the default "1y" period already covers it
        history = service.get_price_history(self.ticker, start=start)
        self.env["investing.price.history"].search(
            [("company_id", "=", self.id)]
        ).unlink()
        records = []
        for date, row in history.iterrows():
            records.append(
                {
                    "company_id": self.id,
                    "date": date.date(),
                    "close_price": row["Close"],
                    "volume": row["Volume"],
                }
            )
        self.env["investing.price.history"].create(records)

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
            self.write(
                {
                    "ticker_state": "pending",
                    "ticker_note": self.env._(
                        "No listing found on Yahoo Finance for this ISIN."
                    ),
                }
            )
            return False
        vals = {
            "ticker": choice.symbol,
            "ticker_state": "ok" if choice.confident else "review",
            "ticker_note": choice.note,
        }
        if self.asset_type != "crypto" and choice.quote_type in QUOTE_TYPE_ASSET:
            vals["asset_type"] = QUOTE_TYPE_ASSET[choice.quote_type]
        self.write(vals)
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
                "&",
                ("ticker_state", "=", "pending"),
                ("isin", "!=", False),
                "&",
                ("ticker_state", "!=", "pending"),
                ("last_update", "=", False),
            ],
            limit=limit,
        )
        for asset in assets:
            try:
                with self.env.cr.savepoint():
                    if asset.ticker_state != "pending" or asset._resolve_ticker(
                        service
                    ):
                        asset.action_sync_data()
            except Exception as error:  # network/Yahoo errors: log, retry next run
                self.env.invalidate_all()
                _logger.warning(
                    "Ticker/price sync failed for %s: %s", asset.display_name, error
                )
                asset.ticker_note = self.env._("Lookup failed, will retry: %s", error)

    @api.model
    def _cron_refresh_prices(self) -> None:
        """Frequent, light refresh: last price + today's point of the history.

        Only assets already synced once (valid ticker, history in place); the
        full history is still rebuilt by the daily sync. One failing asset
        does not stop the others.
        """
        service = YFinanceService()
        History = self.env["investing.price.history"]
        today = fields.Date.context_today(self)
        for asset in self.search(
            [("ticker_state", "!=", "pending"), ("last_update", "!=", False)]
        ):
            try:
                with self.env.cr.savepoint():
                    price = service.get_last_price(asset.ticker)
                    asset.write(
                        {"current_price": price, "last_update": fields.Datetime.now()}
                    )
                    point = History.search(
                        [("company_id", "=", asset.id), ("date", "=", today)], limit=1
                    )
                    if point:
                        point.close_price = price
                    else:
                        History.create(
                            {
                                "company_id": asset.id,
                                "date": today,
                                "close_price": price,
                            }
                        )
            except (
                Exception
            ) as error:  # network/Yahoo errors: keep last price, retry next run
                self.env.invalidate_all()
                _logger.warning(
                    "Price refresh failed for %s: %s", asset.display_name, error
                )

    @api.model
    def action_sync_all_companies(self):
        # Pending assets still carry the ISIN as placeholder ticker: Yahoo would fail.
        companies = self.search([("ticker_state", "!=", "pending")])
        for company in companies:
            try:
                company.action_sync_data()
            except Exception as e:
                _logger.error("Failed to sync comapny %s: %s", company.ticker, str(e))
