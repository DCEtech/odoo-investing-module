# Copyright 2026 Daniel Cejudo Echeverry (RemontiaLabs)
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
{
    "name": "Investing",
    "summary": "Investment portfolio with FIFO and Spanish tax estimate",
    "version": "19.0.1.9.1",
    "category": "Finance",
    "website": "https://github.com/remontialabs/odoo-investing",
    "author": "RemontiaLabs",
    "maintainers": ["DCEtech"],
    "license": "LGPL-3",
    "images": ["static/description/main_screenshot.png"],
    "development_status": "Beta",
    'depends': ['base', 'web'],
    # PDF import uses pypdf/PyPDF2, already a dependency of Odoo itself.
    'external_dependencies': {'python': ['yfinance']},
    'data': [
        "security/groups.xml", 
        "security/ir.model.access.csv", 
        "data/cron.xml",
        "data/investing_tax_scale_data.xml",
        "views/company_views.xml", 
        "views/operation_wizard_views.xml",
        "views/portfolio_views.xml", 
        "views/price_history_views.xml",
        "views/buy_sell_history_views.xml",
        "views/investing_tax_year_views.xml",
        "views/investing_import_views.xml",
        "views/investing_performance_views.xml",
        "views/menus.xml",
        ],
    'application': True,
    'assets': {
        'web.assets_backend': [
            'investing/static/src/live_price/*',
            'investing/static/src/performance_chart/*',
        ],
    },
}
