# SankeyCharts

Turns company income statements into Sankey charts. It needs Python 3.10 or later and nothing else.

```sh
python3 -m sankeycharts fetch AAPL                       # latest full year
python3 -m sankeycharts fetch AAPL MSFT --year 2024      # a given fiscal year
python3 -m sankeycharts fetch AAPL --year 2024 --quarter 4
python3 -m sankeycharts draw data/AAPL-FY2024.json       # redraw after editing the figures
```

`fetch` takes the figures from the SEC's free structured data, saves them in `data/`, and writes
the chart to `charts/` as a web page. None of this uses Claude.

### Tell the SEC who is asking

The SEC only opens filings to scripts that give a contact address. Set this once per terminal:

```sh
export SEC_USER_AGENT="SankeyCharts you@example.com"
```

Without it you still get the chart for common tickers, but not where the revenue comes from. For
other tickers, use the SEC's company number (CIK) instead, as in `fetch 1640147`.

## Where the revenue comes from

`fetch` reads this from the tables tagged in the filing and uses a breakdown only if it adds up to
reported revenue. It prefers products, then business segments, then regions. Long lists are cut to
the nine largest lines and one for the rest.

Some breakdowns add up to more than revenue, because segments sell to each other or the company
takes off customer incentives. The gray flow shows what comes off.

To use your own breakdown, edit the file in `data/` and run `draw`. Change `segments_source` too,
and `fetch` will keep your version when it runs again. It replaces any other edits.

```json
"segments": [{"name": "Products", "value": 355533000000}, {"name": "Services", "value": 123301000000}],
"segments_source": "Apple 10-K, page 40"
```

For a company that does not file with the SEC, write the file by hand:

```json
{
  "company": "Example Co", "period": "FY2024", "currency": "EUR", "scale": 1000000,
  "revenue": 1000, "cost_of_revenue": 550, "gross_profit": 450,
  "operating_expenses": [{"name": "Research", "value": 90}, {"name": "Selling", "value": 70}],
  "operating_income": 290, "other_income": 20, "pretax_income": 310,
  "income_tax": 60, "other_after_tax": 0, "net_income": 250
}
```

Costs are positive. `other_income` is negative for a net expense, and `income_tax` is negative for
a tax benefit. `scale` is what the figures are in, here millions. Leave out lines that don't apply.

## Checks

`draw` refuses a statement whose lines don't add up to its subtotals. Figures from `fetch` always
add up, because anything the SEC data doesn't name goes into an "Other" line. A note under the
chart says when that remainder is large, so compare those with the filing.

Tests: `python3 -m unittest discover tests`

## Disclaimer

The charts are generated automatically from public filings and may contain errors or leave things
out. Check the original filing before relying on a figure. Nothing here is investment advice. This
project is not affiliated with or endorsed by the SEC or any company shown.

## License

[MIT](LICENSE)
