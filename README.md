# Odoo Investing Module

Custom Odoo 19 module for investment portfolio tracking with Yahoo Finance integration.

## Features

- **Company tracking** — track stocks and crypto by ticker symbol with automatic sector and currency detection
- **Portfolio management** — track shares and purchase price per asset with weighted average cost calculation on additional purchases
- **Computed metrics** — current value, profit/loss and ROI (%) updated automatically when prices sync
- **Price history** — full year of daily close price and volume fetched from Yahoo Finance on each sync
- **Automated sync** — daily cron job keeps all company prices up to date
- **Manual sync** — per-company Sync button and global Sync All action from the list view
- **FIFO sales** — sales consume the oldest lots held at the sale date (art. 37.2 LIRPF); overselling is rejected
- **Fiscal year tax estimate** — nets the year's gains and losses, applies the two-month rule, loss carryforward, the 25 % offset against other savings income and the configured tax scale (IRPF common territory or IRNR)
- **Configurable tax scales** — rates per regime and fiscal year as data records (Investing > Configuration > Tax Scales)

## Models

| Model | Description |
|---|---|
| `investing.company` | Tracked asset with ticker, sector, currency and current price |
| `investing.portfolio` | Position per asset with shares, purchase price and computed P&L |
| `investing.price.history` | Daily OHLCV history populated automatically on sync |
| `investing.buy.sell.history` | Buy lots (with remaining shares) and sales with realized profit |
| `investing.tax.scale` | Tax brackets per regime and fiscal year |
| `investing.tax.year` | Tax estimate of a fiscal year, with one line per sale |

## Requirements

- Odoo 19.0
- Python 3.12+
- `yfinance` library

```bash
pip install yfinance
```

## Installation

1. Copy the `investing` folder to your Odoo `custom_addons` directory
2. Add the path to `addons_path` in your `odoo.conf`
3. Install the module from Apps or via CLI:

```bash
python odoo-bin -c odoo.conf --stop-after-init -d <your_db> --init investing
```

## Importing broker statements

Investing > Import > Import Statement. Upload one or more files at once:

- **Trade Republic CSV** (Profile → Statements → Transaction export, any period).
  Preferred source: structured and reliable.
- **Crypto** (Trade Republic crypto wallet): assets are matched by symbol (BTC, ETH...)
  instead of ISIN, from the CSV (`BTC` or pseudo-ISIN `XF000BTC0017`) and from the PDF
  ("Bitcoin (BTC)"). New crypto assets get the Yahoo ticker `<SYMBOL>-EUR`.
- **Trade Republic PDF** per operation (buy, sale, savings plan, Saveback, dividend),
  in Spanish, German, English or Italian. Foreign-currency dividends are converted
  to EUR with the exchange rate printed on the document.

Nothing is written until you confirm the preview. Re-importing is safe:

- the same broker booking (`transaction_id` / execution id) is never imported twice;
- the same operation coming from a CSV **and** a PDF is detected by its fingerprint
  (ISIN, type, quantity or amount, date ±3 days) and imported once (CSV wins);
- each operation imported from a PDF keeps that PDF as its supporting document.

Import statements in chronological order: past FIFO sales are not recomputed yet,
and the preview warns about operations older than registered sales.

Validated with synthetic files and public reference documents. **Pending: validate
with anonymized real exports of this account** (CSV `type` values for savings plans,
current PDF layout).

## Performance chart

Investing > Performance: two lines over time, as in the classic "money left in the
bank vs money invested" chart.

- **Contributed capital** (green): money you have put into the investment pot. A buy
  is paid first with the cash left by sales and dividends; only the rest is new
  money. It never goes down nor below zero: the money set aside for investing stays
  there.
- **Invested capital** (orange): market value of what you hold plus that cash, so a
  sale does not make the line drop.

The difference is what investing has given you. Prices come from Price History
(synced from the first operation of each asset); days without a quote use the last
known close, or the execution price before the first quote.

## Tickers and market prices

Broker documents identify securities by ISIN, Yahoo Finance by ticker. Assets created
by an import are marked **To resolve**; a background job (*Investing: Resolve Tickers
of Imported Assets*, started right after each import and hourly as a safety net)
searches the ISIN on Yahoo, prefers the EUR listing (Xetra first, as Trade Republic
executes in EUR) and syncs current price, sector and price history.

- **Confirmed**: EUR listing found.
- **To review**: only a non-EUR listing found (e.g. AAPL in USD); edit the ticker
  (e.g. `APC.DE`) or press *Confirm Ticker*.
- **To resolve**: nothing found yet or Yahoo failed; retried every hour.

*Price History* holds market quotes (daily close). Your own execution prices, exactly
as in the broker documents, are in *Purchase Prices* (list, chart and pivot).

## Tax estimate limitations

The estimate is indicative and is **not tax advice**:

- Fees are included (art. 35 LIRPF); the conversion to EUR at each operation's exchange
  rate is not included yet.
- Repurchase rules (art. 33.5 LIRPF) per DGT V0913-08, replayed with FIFO for each asset
  (every security and every crypto apart).
- Repurchase window by asset: stocks and ETFs on a regulated or equivalent market (EU/EEA,
  NYSE, Nasdaq: DGT V0778-25) 2 months before/after; other markets and non-listed funds
  1 year before/after (33.5.g). Set it in the asset's *Market* field.
- Buys before the sale count only up to the units still held after it; buys after always
  count; a buy is never used for two losses.
- The deferred loss is the one of the units sold last; it is released (column *Released
  loss*) when the repurchased units are sold in a definitive sale.
- Crypto are not listed securities: no two-month rule. The *Crypto criterion* of the fiscal
  year chooses between the prudent reading of art. 33.5.e (loss deferred if the same crypto
  is bought again within the following year; the DGT applies it to currencies in
  V1613-25) and no repurchase rule. No DGT ruling settles it.
- Dividends are not added to the savings base: type them in *Other savings income*.
- Supported regimes: resident in the common territory (IRPF) and non resident without
  permanent establishment (IRNR). Foral territories and companies are not supported.

## Security

Two groups are available:

- **Investing Manager** — full CRUD access
- **Investing User** — read-only access

## Author

Daniel Cejudo Echeverry
