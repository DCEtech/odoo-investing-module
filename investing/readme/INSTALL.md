Install the Python library `yfinance` on the Odoo server (`pip install yfinance`),
then install the module. The Odoo server needs outbound HTTPS access to Yahoo
Finance; the users' browsers need access to `ws.kraken.com` for real-time crypto
prices.

Importing PDF documents uses the PDF library shipped with Odoo (PyPDF2 2.x or
pypdf). On Python 3.10, where Odoo ships the old PyPDF2 1.26, also install pypdf
(`pip install pypdf`); CSV import works without it.
