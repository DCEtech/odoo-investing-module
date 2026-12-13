Track an investment portfolio (stocks, ETFs, funds and crypto) in Odoo and
estimate the Spanish tax on its sales.

- **Assets and prices**: each asset has a Yahoo Finance ticker; current price,
  sector, currency and daily price history are synced automatically.
- **Buys and sales with FIFO**: a sale consumes the oldest lots held on the sale
  date (art. 37.2 LIRPF); selling more than you held on that date is rejected.
  Fees are part of the cost and reduce the proceeds (art. 35 LIRPF).
- **New operation wizard**: choose Buy or Sell, and see the FIFO result of a sale
  before confirming it.
- **Broker import**: Trade Republic CSV exports and PDF documents (buys, sales,
  savings plans, Saveback, dividends, crypto), with a preview and duplicate
  detection.
- **Dividends** with gross amount, withholding and net amount.
- **Performance chart**: contributed capital versus invested capital over time.
- **Fiscal year tax estimate**: nets gains and losses, applies the repurchase
  rules (art. 33.5 LIRPF), loss carryforward and the 25 % offset against other
  savings income, with tax scales per regime and year stored as data (Spanish
  IRPF common territory and non-resident IRNR).
- **Real-time crypto price** (EUR pairs) on screen, display only.

The tax figures are an **indicative estimate, not tax advice**.

**External services.** This module connects to services outside Odoo:

- *Yahoo Finance*, through the `yfinance` Python library, from the Odoo server:
  it sends the tickers and ISINs of your assets to get prices, sectors and price
  history. No personal data or amounts are sent.
- *Kraken public WebSocket* (`wss://ws.kraken.com/v2`), from the user's browser,
  only for crypto assets priced in EUR: it sends the trading pair (e.g.
  `BTC/EUR`). No account or key is needed. Prices received this way are never
  stored.
