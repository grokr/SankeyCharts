# Making a chart

Keep token use low: the script does the work.

1. Run `python3 -m sankeycharts fetch TICKER [--year Y] [--quarter Q]`. Don't read the filing or
   the files in `.cache/`, which are several megabytes each.
2. Pass on any `Note:` lines, and send the user the HTML file from `charts/`.
3. Only if the user wants revenue by segment: find that one table, add `segments` to the file in
   `data/`, then run `draw`. Don't write chart code.

For a ticker that isn't built in, pass the company's CIK number instead. Don't put the user's email
in `SEC_USER_AGENT` unless they ask for it.

If `fetch` can't handle a company, write its file in `data/` by hand (format in README.md).
Never change a figure to make the totals pass; find the line that is missing.

Tests: `python3 -m unittest discover tests`
