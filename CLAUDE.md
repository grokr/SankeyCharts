# Making a chart

Keep token use low: the script does the work.

1. Run `python3 -m sankeycharts fetch TICKER [--year Y] [--quarter Q]`. Don't read the filing or
   the files in `.cache/`, which are several megabytes each.
2. Pass on any `Note:` lines, and send the user the HTML file from `charts/`.
3. The user likes to see where revenue comes from, on the left of the chart. Find that one table
   with a web search (sec.gov refuses anonymous requests for filings), add `segments` and
   `segments_source` to the file in `data/`, then run `draw`. Don't write chart code.
   Use exact figures. Put what can't be split out in one line that says so in its name.

For a ticker that isn't built in, pass the company's CIK number instead. Don't put the user's email
in `SEC_USER_AGENT` unless they ask for it.

If `fetch` can't handle a company, write its file in `data/` by hand (format in README.md).
Never change a figure to make the totals pass; find the line that is missing.

Tests: `python3 -m unittest discover tests`
