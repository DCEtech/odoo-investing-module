{
    'name': 'Investing',
    'summary': 'Portfolio and investment tracking for companies',
    'author': 'Daniel Cejudo Echeverry',
    'category': 'Finance',
    'license': 'LGPL-3',
    'version': '19.0.1.9.0',
    'website': 'https://github.com/DCEtech/odoo-investing-module',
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
