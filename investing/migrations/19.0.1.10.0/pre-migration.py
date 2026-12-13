# Copyright 2026 Daniel Cejudo Echeverry (RemontiaLabs)
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
"""XML IDs of views, actions and menus renamed to the OCA convention.

Runs before the data files are loaded: each record keeps its database id under
the new name, so nothing is deleted and created again (menus, actions and the
user's favorites that point to them keep working).
"""

RENAMES = [
    ("buy_sell_history_tree", "investing_buy_sell_history_view_list"),
    ("buy_sell_history_form", "investing_buy_sell_history_view_form"),
    ("buy_sell_history_search", "investing_buy_sell_history_view_search"),
    ("price_history_tree", "investing_price_history_view_list"),
    ("price_history_form", "investing_price_history_view_form"),
    ("view_investing_company_tree", "investing_company_view_list"),
    ("view_investing_company_form", "investing_company_view_form"),
    ("view_operation_wizard_form", "investing_operation_wizard_view_form"),
    ("view_portfolio_tree", "investing_portfolio_view_list"),
    ("view_portfolio_form", "investing_portfolio_view_form"),
    ("action_investing_buy_sell_history", "investing_buy_sell_history_action"),
    ("action_investing_company", "investing_company_action"),
    ("action_investing_portfolio", "investing_portfolio_action"),
    ("action_investing_price_history", "investing_price_history_action"),
    ("action_operation_wizard", "investing_operation_wizard_action"),
    ("action_server_sync_all", "investing_company_action_sync_all"),
    ("menu_investing_root", "investing_menu_root"),
    ("menu_investing_companies", "investing_company_menu"),
    ("menu_investing_portfolio", "investing_portfolio_menu"),
    ("menu_investing_buy_sell_history", "investing_buy_sell_history_menu"),
]


def migrate(cr, version):
    for old, new in RENAMES:
        cr.execute(
            """
            UPDATE ir_model_data
               SET name = %s
             WHERE module = 'investing'
               AND name = %s
               AND NOT EXISTS (
                   SELECT 1 FROM ir_model_data
                    WHERE module = 'investing' AND name = %s
               )
            """,
            (new, old, new),
        )
