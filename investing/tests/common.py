from unittest import skipIf

from odoo.tests import HttpCase, TransactionCase

from ..services.importers.trade_republic_pdf import pdf_reader_class

# Odoo 19.0 on Python 3.10 ships PyPDF2 1.26: reading PDFs then needs pypdf.
requires_pdf_reader = skipIf(
    pdf_reader_class() is None, "PDF reading needs pypdf (or PyPDF2 >= 2)"
)


class InvestingUiCase(HttpCase):
    """Browser tests: they need web_tour, auto-installed in any real database.

    The OCA CI installs addons with --skip-auto-install: without web_tour the
    test assets of the base modules cannot load in the browser.
    """

    def setUp(self):
        super().setUp()
        if not self.env["ir.module.module"].search_count(
            [("name", "=", "web_tour"), ("state", "=", "installed")]
        ):
            self.skipTest("web_tour is not installed")


class InvestingCase(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.env = cls.env(
            context=dict(cls.env.context, tracking_disable=True, tz="Europe/Madrid")
        )
        cls.env.user.tz = "Europe/Madrid"
        cls.asset = cls.env["investing.company"].create(
            {"name": "Apple", "ticker": "AAPL", "currency": "EUR"}
        )
        cls.Portfolio = cls.env["investing.portfolio"]

    @classmethod
    def _buy(cls, shares: float, price: float, date: str, asset=None):
        return cls.Portfolio.create(
            {
                "company_id": (asset or cls.asset).id,
                "date": date,
                "shares": shares,
                "purchase_price": price,
            }
        )

    @classmethod
    def _position(cls, asset=None):
        return cls.Portfolio.search(
            [("company_id", "=", (asset or cls.asset).id)], limit=1
        )
