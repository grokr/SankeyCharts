"""Build an income statement from the SEC's free structured data (XBRL company facts)."""

import json
import os
import time
import urllib.error
import urllib.request
from datetime import date
from pathlib import Path

CACHE = Path(__file__).resolve().parent.parent / ".cache"
CIKS = Path(__file__).with_name("ciks.json")
CACHE_SECONDS = 24 * 3600
TICKERS_URL = "https://www.sec.gov/files/company_tickers.json"
FACTS_URL = "https://data.sec.gov/api/xbrl/companyfacts/CIK{cik:010d}.json"

ANNUAL_FORMS = {"10-K", "10-K405", "20-F", "40-F"}
# Lines tagged by each company differently: the first tag found wins.
REVENUE = ["Revenues", "RevenueFromContractWithCustomerExcludingAssessedTax",
           "RevenueFromContractWithCustomerIncludingAssessedTax", "SalesRevenueNet",
           "SalesRevenueGoodsNet"]
COST = ["CostOfRevenue", "CostOfGoodsAndServicesSold", "CostOfGoodsSold",
        "CostOfGoodsAndServiceExcludingDepreciationDepletionAndAmortization"]
PRETAX = [
    "IncomeLossFromContinuingOperationsBeforeIncomeTaxesExtraordinaryItemsNoncontrollingInterest",
    "IncomeLossFromContinuingOperationsBeforeIncomeTaxesMinorityInterestAndIncomeLossFromEquityMethodInvestments",
    "IncomeLossFromContinuingOperationsBeforeIncomeTaxesDomestic"]
NET = ["NetIncomeLoss", "ProfitLoss"]
TAX = ["IncomeTaxExpenseBenefit"]
SGA = ["SellingGeneralAndAdministrativeExpense"]
OPEX = [
    ("Research and development", ["ResearchAndDevelopmentExpense",
     "ResearchAndDevelopmentExpenseExcludingAcquiredInProcessCost"]),
    ("Selling, general and administrative", SGA),
]
SPLIT_SGA = [
    ("Sales and marketing", ["SellingAndMarketingExpense", "MarketingExpense"]),
    ("General and administrative", ["GeneralAndAdministrativeExpense"]),
]
FINANCIAL_COSTS = [
    ("Credit losses", ["ProvisionForLoanLeaseAndOtherLosses",
                       "ProvisionForCreditLossExpenseReversal",
                       "ProvisionForLoanAndLeaseLosses"]),
    ("Noninterest expense", ["NoninterestExpense"]),
    ("Claims and benefits", ["PolicyholderBenefitsAndClaimsIncurredNet"]),
]


class EdgarError(RuntimeError):
    pass


def _get(url, name):
    path = CACHE / name
    if path.exists() and time.time() - path.stat().st_mtime < CACHE_SECONDS:
        return json.loads(path.read_text())
    # The SEC asks automated clients to identify themselves. Set SEC_USER_AGENT to
    # "Your Name you@example.com" if it refuses the generic name.
    agent = os.environ.get("SEC_USER_AGENT", "SankeyCharts/1.0")
    request = urllib.request.Request(url, headers={"User-Agent": agent})
    try:
        for wait in (2, 5, None):
            try:
                with urllib.request.urlopen(request, timeout=60) as r:
                    body = r.read()
                break
            except urllib.error.HTTPError as e:
                if e.code != 429 or wait is None:
                    raise
                time.sleep(wait)  # the SEC limits how fast anyone may ask
    except urllib.error.HTTPError as e:
        hint = {403: " The SEC may want contact details: set SEC_USER_AGENT.",
                404: " It may have no structured data for this company."}.get(e.code, "")
        raise EdgarError(f"The SEC answered {e.code} for {url}.{hint}") from e
    except OSError as e:
        raise EdgarError(f"Could not reach {url}: {e}") from e
    data = json.loads(body)
    CACHE.mkdir(exist_ok=True)
    path.write_bytes(body)
    return data


def company_facts(ticker):
    """Look up a ticker, or a CIK (the SEC's own company number)."""
    wanted = ticker.upper().replace(".", "-")
    # The SEC's ticker list refuses some anonymous clients, so common ones are bundled.
    cik = int(wanted) if wanted.isdigit() else json.loads(CIKS.read_text()).get(wanted)
    if cik is None:
        try:
            rows = _get(TICKERS_URL, "tickers.json").values()
        except EdgarError as e:
            raise EdgarError(f"{ticker} is not in the bundled ticker list, and the SEC's full list "
                             "is unavailable. Use the company's CIK number instead (search "
                             f"'{ticker} CIK'), or set SEC_USER_AGENT. {e}") from e
        cik = next((int(r["cik_str"]) for r in rows if r["ticker"].upper() == wanted), None)
    if cik is None:
        raise EdgarError(f"No SEC filer has the ticker {ticker!r}")
    return _get(FACTS_URL.format(cik=cik), f"{cik}.json"), cik


def _days(fact):
    return (date.fromisoformat(fact["end"]) - date.fromisoformat(fact["start"])).days


class Facts:
    def __init__(self, data):
        self.tags = data.get("facts", {}).get("us-gaap", {})
        if not self.tags:
            raise EdgarError("This company files no US-GAAP data. Enter its figures by hand.")
        self.currency = "USD"
        for tag in NET:
            units = [u for u in self.tags.get(tag, {}).get("units", {}) if len(u) == 3]
            if units:
                self.currency = "USD" if "USD" in units else units[0]
                break

    def rows(self, tag):
        return [f for f in self.tags.get(tag, {}).get("units", {}).get(self.currency, [])
                if "start" in f]

    def periods(self, forms, low, high):
        """{(fiscal year, fiscal period): newest matching fact} for one length of period.

        A filing repeats earlier years for comparison, all labelled with the filing's own
        fiscal year, so only the latest period in each filing is the one it reports on.
        """
        newest = {}
        for tag in NET:
            for f in self.rows(tag):
                if f["form"] in forms and low <= _days(f) <= high:
                    if f["accn"] not in newest or f["end"] > newest[f["accn"]]["end"]:
                        newest[f["accn"]] = f
        found = {}
        for f in sorted(newest.values(), key=lambda f: f["end"]):
            found[(f["fy"], f["fp"])] = f
        return found

    def value(self, tags, period):
        """First tag reported for exactly this period in this filing."""
        for tag in tags:
            for f in self.rows(tag):
                if all(f[k] == period[k] for k in ("accn", "start", "end")):
                    return f["val"]
        return None


def _lines(facts, period):
    """The statement's raw lines for one period of one filing."""
    def get(tags):
        return facts.value(tags, period)

    revenue = get(["RevenuesNetOfInterestExpense"])
    if revenue is None:
        # 'Revenues' is the total where both exist; a contract-only figure can be a part of it.
        revenue = max((v for v in (get([t]) for t in REVENUE) if v is not None), default=None)
    lines = {"revenue": revenue, "cost": get(COST), "gross": get(["GrossProfit"]),
             "operating": get(["OperatingIncomeLoss"]), "pretax": get(PRETAX),
             "tax": get(TAX), "net": get(NET)}
    groups = OPEX + ([] if get(SGA) is not None else SPLIT_SGA) + FINANCIAL_COSTS
    for name, tags in groups:
        lines["item:" + name] = get(tags)
    return lines


def _pick(facts, year, quarter):
    """Return (period, lines, year, notes)."""
    annual = facts.periods(ANNUAL_FORMS, 350, 380)
    if quarter in (1, 2, 3):
        found = facts.periods({"10-Q"}, 75, 105)
        label = f"Q{quarter}"
    else:
        found, label = annual, "FY"
    years = {fy: f for (fy, fp), f in found.items() if fp == label}
    if not years:
        raise EdgarError(f"No {label} income statement found")
    if year is None:
        year = max(years, key=lambda y: years[y]["end"])
    if year not in years:
        raise EdgarError(f"No {label} {year}. Available: {', '.join(map(str, sorted(years)))}")
    period = years[year]
    lines = _lines(facts, period)
    if quarter != 4:
        return period, lines, year, []

    # Nobody files a fourth quarter: it is the full year less the first nine months.
    nine = [f for (_, fp), f in facts.periods({"10-Q"}, 255, 290).items()
            if fp == "Q3" and f["start"] == period["start"]]
    if not nine:
        raise EdgarError(f"Cannot work out Q4 {year}: no nine-month figures to subtract")
    first = _lines(facts, nine[0])
    q4, dropped = {}, []
    for key, full in lines.items():
        part = first[key]
        if full is not None and part is not None:
            q4[key] = full - part
        else:
            q4[key] = None
            if full is not None or part is not None:
                dropped.append(key.removeprefix("item:"))
    notes = ["Q4 is not filed separately. It is the full year less the first nine months."]
    if dropped:
        notes.append("Not reported in both filings, so not shown separately: "
                     + ", ".join(dropped) + ".")
    start = date.fromordinal(date.fromisoformat(nine[0]["end"]).toordinal() + 1).isoformat()
    return dict(period, start=start), q4, year, notes


def build(data, cik, ticker, year=None, quarter=None):
    """Turn company facts into the statement format that statement.py checks."""
    facts = Facts(data)
    period, x, year, notes = _pick(facts, year, quarter)
    missing = [k for k in ("revenue", "net") if x[k] is None]
    if missing:
        raise EdgarError(f"The SEC data has no {' or '.join(missing)} figure for this period. "
                         "Enter the figures by hand from the filing.")
    revenue, net = x["revenue"], x["net"]

    gross, cost = x["gross"], x["cost"]
    claims = x["item:Claims and benefits"]
    if claims and gross is None and cost:
        # An insurer's main cost is claims, so "gross profit" before claims means nothing.
        x["item:Cost of products and services"], cost = cost, None
    if gross is not None:
        if cost is not None and abs(revenue - cost - gross) > revenue * 0.001:
            notes.append("Cost of revenue is revenue less reported gross profit; the company "
                         "also reports a different cost figure.")
        cost = revenue - gross
    elif cost is not None:
        gross = revenue - cost

    tax = x["tax"] or 0
    pretax = x["pretax"]
    if pretax is None:
        pretax = net + tax
        notes.append("Pretax income is worked out as net income plus income tax.")
    operating = x["operating"]
    target = operating if operating is not None else pretax

    total = (revenue if gross is None else gross) - target
    items = [{"name": k[5:], "value": v} for k, v in x.items()
             if k.startswith("item:") and v]
    rest = total - sum(i["value"] for i in items)
    if abs(rest) > revenue * 0.0005:
        if items:
            name = "Other operating expenses" if rest > 0 else "Other operating items, net"
        else:
            name = "Operating expenses" if gross is not None else "Costs and expenses"
        items.append({"name": name, "value": rest})
        if not items[:-1] or abs(rest) > 0.25 * abs(total):
            notes.append(f"{name} ({abs(rest) / revenue:.0%} of revenue) is a remainder that the SEC "
                         "data does not break down. See the filing for detail.")
        elif rest < 0:
            notes.append("The expense lines add up to more than the total, so an offsetting gain "
                         "is shown. One line may already be counted in another.")

    after = net - (pretax - tax)
    st = {
        "company": data.get("entityName", ticker), "ticker": ticker.upper(),
        "period": f"Q{quarter} {year}" if quarter else f"FY{year}",
        "period_start": period["start"], "period_end": period["end"],
        "currency": facts.currency,
        "source": f"https://www.sec.gov/Archives/edgar/data/{cik}/"
                  f"{period['accn'].replace('-', '')}/",
        "revenue": revenue, "segments": [],
        "cost_of_revenue": cost, "gross_profit": gross, "operating_expenses": items,
        "operating_income": operating,
        "other_income": pretax - operating if operating is not None else 0,
        "pretax_income": pretax, "income_tax": tax, "other_after_tax": after,
        "net_income": net, "notes": notes,
    }
    return st


def fetch(ticker, year=None, quarter=None):
    data, cik = company_facts(ticker)
    return build(data, cik, ticker, year, quarter)
