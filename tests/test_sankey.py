import itertools
import unittest

from sankeycharts.edgar import build
from sankeycharts.render import layout, money, render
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

    def test_insurers_have_no_gross_profit(self):
        tags = self.data["facts"]["us-gaap"]
        tags["PolicyholderBenefitsAndClaimsIncurredNet"] = tags.pop("ResearchAndDevelopmentExpense")
        st = build(self.data, 1, "ex")
        self.assertIsNone(st["cost_of_revenue"])
        self.assertIn({"name": "Cost of products and services", "value": 400},
                      st["operating_expenses"])
        stages(st)


if __name__ == "__main__":
    unittest.main()
