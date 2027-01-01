# Making a chart

Keep token use low: the script does the work.

1. Run `python3 -m sankeycharts fetch TICKER [--year Y] [--quarter Q]`. Don't read the filing or
   the files in `.cache/`, which are several megabytes each.
2. Pass on any `Note:` lines, and send the user the HTML file from `charts/`.
3. Revenue sources are added automatically. Only if a note says they are not shown, find that one
   table with a web search, set `segments` and `segments_source` in the file in `data/`, then run
   `draw`. Use exact figures, and put what can't be split out in one line that says so.
   Don't write chart code.

`SEC_USER_AGENT` must hold a contact address, or the SEC refuses filings. If it is not set, ask the
user which address to use. Don't commit the address.

If `fetch` can't handle a company, write its file in `data/` by hand (format in README.md).
Never change a figure to make the totals pass; find the line that is missing.

Tests: `python3 -m unittest discover tests`
