**Operations**

*Investing > Portfolio > New Operation*: choose *Buy* or *Sell*, then the asset,
date, number of shares, price and fee. For a sale, the wizard shows the shares
held on that date and the proceeds, FIFO cost and estimated result before you
confirm. Positions are read only: they are derived from the history of
operations.

**Importing broker statements**

*Investing > Import > Import Statement*: upload one or more files at once.

- Trade Republic CSV (*Profile > Statements > Transaction export*), the
  preferred source.
  Only the main account is imported (Junior accounts are listed, not
  imported). When a dividend was corrected and the file has the original, its
  reversal and the new booking, only the corrected dividend is imported.
- Trade Republic PDF documents per operation, in Spanish, German, English or
  Italian. Foreign-currency dividends are converted to EUR with the exchange rate
  printed on the document.
- Crypto assets are matched by symbol (BTC, ETH...) and get the Yahoo ticker
  `<SYMBOL>-EUR`.

Nothing is written until you confirm the preview. Re-importing is safe: the same
broker booking is never imported twice, and the same operation coming from a CSV
and a PDF is imported once. Import statements in chronological order.

**Tickers**

Assets created by an import are identified by ISIN. A scheduled action looks up
the EUR listing on Yahoo Finance (Xetra first). Assets found only in another
currency are marked *To review*: edit the ticker or press *Confirm Ticker*.

**Performance**

*Investing > Performance* shows two lines: *contributed capital* (money put into
the investment pot) and *invested capital* (market value of what you hold plus
the cash left by sales and dividends).

**Fiscal year**

*Investing > Taxes*: create a fiscal year, choose the regime and the crypto
criterion, add other savings income and previous losses if any, and press
*Compute*. Each sale gets a line with its gain, deferred loss and released loss.
