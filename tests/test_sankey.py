import itertools
import unittest

from sankeycharts.edgar import build
from sankeycharts.render import layout, money, render
from sankeycharts.sources import PRODUCT, SEGMENT, breakdown, read_facts, to_segments
from sankeycharts.statement import StatementError, stages

PROFIT = {
    "company": "Example Co", "period": "FY2024", "revenue": 1000,
    "segments": [{"name": "Devices", "value": 600}, {"name": "Services", "value": 300},
                 {"name": "Licensing", "value": 100}],
    "cost_of_revenue": 550, "gross_profit": 450,
    "operating_expenses": [{"name": "Research and development", "value": 90},
                           {"name": "Selling, general and administrative", "value": 70}],
    "operating_income": 290, "other_income": 20, "pretax_income": 310,
    "income_tax": 60, "net_income": 250, "scale": 1000000,
}


def make(cost, opex, other, tax, after):
    gross = 1000 - cost
    return {"revenue": 1000, "cost_of_revenue": cost, "gross_profit": gross,
            "operating_expenses": [{"name": "A", "value": opex * .6},
                                   {"name": "B", "value": opex * .4}],
            "operating_income": gross - opex, "other_income": other,
            "pretax_income": gross - opex + other, "income_tax": tax,
            "other_after_tax": after, "net_income": gross - opex + other - tax + after}


class Chart(unittest.TestCase):
    def test_every_sign_combination_balances_without_overlap(self):
        for case in itertools.product((400, 1200), (200, 900), (-150, 0, 80, 600),
                                      (-90, 0, 50), (-30, 0, 30)):
            with self.subTest(case):
                nodes, links = layout(make(*case))
                for n in nodes:
                    inflow = sum(l.value for l in n.links_in)
                    outflow = sum(l.value for l in n.links_out)
                    for flow in (inflow, outflow):
                        if flow:
                            self.assertAlmostEqual(flow, abs(n.value))
                    self.assertTrue(inflow or outflow or not n.value, n.name)
                for l in links:
                    self.assertLess(l.source.col, l.target.col)
                for a, b in itertools.combinations(nodes, 2):
                    if a.col == b.col:
                        self.assertTrue(a.y + a.h <= b.y + .01 or b.y + b.h <= a.y + .01,
                                        (a.name, b.name))

    def test_wrong_totals_are_refused(self):
        for key in ("gross_profit", "operating_income", "pretax_income", "net_income", "revenue"):
            with self.subTest(key), self.assertRaises(StatementError):
                stages(dict(PROFIT, **{key: PROFIT[key] + 40}))

    def test_names_are_escaped(self):
        self.assertNotIn("<script>x", render(dict(PROFIT, company="<script>x")))

    def test_money(self):
        self.assertEqual(money(391.035e9), "$391.0B")
        self.assertEqual(money(999.96e6), "$1.0B")
        self.assertEqual(money(-2.5e6), "−$2.5M")
        self.assertEqual(money(0), "$0")


def facts(rows):
    """rows: {tag: [(start, end, value, form, fy, fp, accession)]}"""
    keys = ("start", "end", "val", "form", "fy", "fp", "accn")
    return {"entityName": "Example Co", "facts": {"us-gaap": {
        tag: {"units": {"USD": [dict(zip(keys, r)) for r in rs]}} for tag, rs in rows.items()}}}


class Edgar(unittest.TestCase):
    def setUp(self):
        fy = ("2024-01-01", "2024-12-31")
        old = ("2023-01-01", "2023-12-31")
        nine = ("2024-01-01", "2024-09-30")

        def rows(full, prior, part):
            return [(*old, prior, "10-K", 2024, "FY", "K24"), (*fy, full, "10-K", 2024, "FY", "K24"),
                    (*nine, part, "10-Q", 2024, "Q3", "Q324")]
        self.data = facts({
            "Revenues": rows(1000, 900, 700), "CostOfRevenue": rows(400, 380, 290),
            "ResearchAndDevelopmentExpense": rows(200, 190, 140),
            "OperatingIncomeLoss": rows(300, 250, 210), "NetIncomeLoss": rows(240, 200, 170),
            "IncomeTaxExpenseBenefit": rows(60, 50, 40),
        })

    def test_uses_the_year_the_filing_reports_on(self):
        st = build(self.data, 1, "ex")
        self.assertEqual((st["period"], st["revenue"], st["net_income"]), ("FY2024", 1000, 240))
        self.assertEqual(st["operating_expenses"][-1],
                         {"name": "Other operating expenses", "value": 100})
        stages(st)

    def test_fourth_quarter_is_year_less_nine_months(self):
        st = build(self.data, 1, "ex", 2024, 4)
        self.assertEqual((st["revenue"], st["net_income"]), (300, 70))
        self.assertEqual(st["period_start"], "2024-10-01")
        stages(st)

    def test_pretax_is_never_just_the_domestic_part(self):
        tags = self.data["facts"]["us-gaap"]
        name = "IncomeLossFromContinuingOperationsBeforeIncomeTaxes"
        row = ("2024-01-01", "2024-12-31", 100, "10-K", 2024, "FY", "K24")
        tags.update(facts({name + "Domestic": [row]})["facts"]["us-gaap"])
        self.assertEqual(build(self.data, 1, "ex")["pretax_income"], 300)  # net plus tax
        other = row[:2] + (205,) + row[3:]
        tags.update(facts({name + "Foreign": [other]})["facts"]["us-gaap"])
        self.assertEqual(build(self.data, 1, "ex")["pretax_income"], 305)

    def test_insurers_have_no_gross_profit(self):
        tags = self.data["facts"]["us-gaap"]
        tags["PolicyholderBenefitsAndClaimsIncurredNet"] = tags.pop("ResearchAndDevelopmentExpense")
        st = build(self.data, 1, "ex")
        self.assertIsNone(st["cost_of_revenue"])
        self.assertIn({"name": "Cost of products and services", "value": 400},
                      st["operating_expenses"])
        stages(st)


def tagged(rows):
    """rows: [({axis: member}, millions)]"""
    return {("Revenues", frozenset(d.items())): v * 1e6 for d, v in rows}


def products(*rows):
    return [({PRODUCT: m}, v) for m, v in rows]


class Sources(unittest.TestCase):
    def names(self, rows, revenue):
        found = breakdown(tagged(rows), revenue * 1e6)
        return found and {n["name"]: n["value"] / 1e6 for n in to_segments(found, {})}

    def test_subtotals_are_dropped(self):
        rows = products(("Sales", 658), ("Credits", 20), ("Leasing", 17), ("Automotive", 695),
                        ("Energy", 127), ("Services", 125))
        self.assertEqual(self.names(rows, 947), {"Sales": 658, "Credits": 20, "Leasing": 17,
                                                 "Energy": 127, "Services": 125})

    def test_nothing_is_shown_unless_it_adds_up(self):
        self.assertIsNone(self.names(products(("A", 500), ("B", 300), ("C", 100)), 1000))

    def test_services_can_be_a_line_of_its_own(self):
        rows = products(("Phone", 500), ("Tablet", 200), ("ProductMember", 700),
                        ("ServiceMember", 300))
        self.assertEqual(self.names(rows, 1000), {"Phone": 500, "Tablet": 200, "Service": 300})

    def test_segment_is_split_into_its_products(self):
        rows = [({SEGMENT: "Ads"}, 800), ({SEGMENT: "Cloud"}, 200),
                ({SEGMENT: "Ads", PRODUCT: "Search"}, 600), ({SEGMENT: "Ads", PRODUCT: "Video"}, 200)]
        self.assertEqual(self.names(rows, 1000), {"Search": 600, "Video": 200, "Cloud": 200})

    def test_internal_sales_come_off_before_revenue(self):
        rows = [({SEGMENT: "Chips"}, 900), ({SEGMENT: "Foundry"}, 300),
                ({"ConsolidationItemsAxis": "IntersegmentEliminationMember"}, -200)]
        names = self.names(rows, 1000)
        self.assertEqual(names["Sales between segments and other adjustments"], -200)
        st = dict(PROFIT, segments=[{"name": n, "value": v} for n, v in names.items()])
        nodes, _ = layout(st)
        shown = {n.name: n.value / 1e6 for n in nodes}
        self.assertEqual((shown["Before deductions"], shown["Revenue"]), (1200, 1000))
        self.assertIn("Taken off to reach revenue", render(st))

    def test_reads_only_the_period_asked_for(self):
        def context(id, year):
            return (f'<context id="{id}"><entity><segment><m dimension="x:{PRODUCT}">x:Phone</m>'
                    f'</segment></entity><period><startDate>{year}-01-01</startDate><endDate>'
                    f'{year}-12-31</endDate></period></context>')
        xml = ('<xbrl xmlns="http://www.xbrl.org/2003/instance" xmlns:g="g">' + context("a", 2024)
               + context("b", 2023) + '<g:Revenues contextRef="a">5</g:Revenues>'
               '<g:Revenues contextRef="b">4</g:Revenues></xbrl>')
        self.assertEqual(read_facts(xml, "2024-01-01", "2024-12-31"),
                         {("Revenues", frozenset([(PRODUCT, "Phone")])): 5})


if __name__ == "__main__":
    unittest.main()
