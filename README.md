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

Common tickers are built in. For any other, use the SEC's company number (CIK) in place of the
ticker, as in `fetch 1640147`, or set `SEC_USER_AGENT="Your Name you@example.com"` so the script can use the SEC's
full ticker list, which refuses anonymous clients.

## Adding what the SEC data leaves out

Revenue by segment is not in this SEC data. Add it to the file in `data/`, then run `draw`:

```json
"segments": [{"name": "Products", "value": 294866000000}, {"name": "Services", "value": 96169000000}]
```

Add `"segments_source": "..."` to say under the chart where they came from.

Running `fetch` again keeps your segments and their source. Other edits to the file are replaced.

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
