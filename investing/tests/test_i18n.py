from odoo.tests import TransactionCase, tagged


@tagged("post_install", "-at_install")
class TestSpanishTranslation(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        if not cls.env["res.lang"]._lang_get("es_ES"):
            cls.skipTest(cls, "Spanish is not installed in this database")
        cls.es = cls.env(context=dict(cls.env.context, lang="es_ES"))

    def test_menu_field_and_selection(self):
        menu = self.es.ref("investing.investing_performance_menu")
        self.assertEqual(menu.name, "Rendimiento")
        field = self.es["ir.model.fields"]._get("investing.buy.sell.history", "fee")
        self.assertEqual(field.field_description, "Comisión")
        states = dict(
            self.es["investing.company"]
            ._fields["ticker_state"]
            ._description_selection(self.es)
        )
        self.assertEqual(states["review"], "Por revisar")

    def test_parser_messages_are_translated(self):
        batch = self.es["investing.import.batch"]
        self.assertEqual(
            batch._localize_message("No ISIN found in the document."),
            "No se ha encontrado ningún ISIN en el documento.",
        )
        self.assertEqual(
            batch._localize_message("Converted from USD at 1.25 USD/EUR."),
            "Convertido desde USD a 1.25 USD/EUR.",
        )
        self.assertEqual(batch._localize_message("Something new"), "Something new")
