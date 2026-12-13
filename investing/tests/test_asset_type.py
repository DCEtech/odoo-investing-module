# Copyright 2026 Daniel Cejudo Echeverry
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
from odoo.tests import BaseCase

from ..services.asset_type import guess_asset_type


class TestGuessAssetType(BaseCase):
    def test_guesses(self):
        self.assertEqual(guess_asset_type("iShares Core MSCI World UCITS ETF"), "etf")
        self.assertEqual(guess_asset_type("Vanguard FTSE All-World"), "etf")
        self.assertEqual(guess_asset_type("Fondo Indexado Global FI"), "fund")
        self.assertEqual(guess_asset_type("Apple Inc."), "stock")
        self.assertEqual(guess_asset_type(None), "stock")
