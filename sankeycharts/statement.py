"""Check an income statement and turn it into a chain of balanced stages."""

from dataclasses import dataclass

# Filings round to thousands or millions, so subtotals can be off by a hair.
TOLERANCE = 0.001  # share of revenue


class StatementError(ValueError):
    pass


@dataclass
class Stage:
    """previous carry + amount = next carry. Costs are negative amounts."""

    name: str
    amount: float
    carry: float
    carry_name: str
    items: list  # [(name, value)] breakdown of a cost
    kind: str


def _number(st, key, required=False):
    value = st.get(key)
    if value is None:
        if required:
            raise StatementError(f"'{key}' is missing")
        return None
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise StatementError(f"'{key}' must be a number, got {value!r}")
    return value


def _items(st, key):
    items = []
    for item in st.get(key) or []:
        if not isinstance(item, dict) or not item.get("name"):
            raise StatementError(f"every entry in '{key}' needs a 'name' and a 'value'")
        value = _number(item, "value", required=True)
        if value:
            items.append((str(item["name"]), value))
    return items


def stages(st):
    """Return (revenue, segments, [Stage]); raise StatementError if it does not add up.

    Negative segments become a first stage that is taken off to reach revenue.
    """
    revenue = _number(st, "revenue", required=True)
    if revenue <= 0:
        raise StatementError("'revenue' must be above zero to draw a chart")
    net = _number(st, "net_income", required=True)
    slack = revenue * TOLERANCE

    def check(label, computed, key):
        reported = _number(st, key)
        if reported is not None and abs(reported - computed) > slack:
            raise StatementError(
                f"{label} does not add up: the lines give {computed:,.10g} "
                f"but '{key}' is {reported:,.10g} (difference {computed - reported:,.10g})"
            )
        return computed if reported is None else reported

    segments = _items(st, "segments")
    if segments:
        check("Revenue by segment", sum(v for _, v in segments), "revenue")

    chain = []
    carry = revenue
    # Sources can add up to more than revenue, when segments sell to each other or a
    # company takes off customer incentives. Show what comes off.
    internal = [(n, v) for n, v in segments if v < 0]
    if internal:
        segments = [(n, v) for n, v in segments if v > 0]
        taken = sum(v for _, v in internal)
        name = internal[0][0] if len(internal) == 1 else "Deductions"
        chain.append(Stage(name, taken, revenue, "Revenue", [], "internal"))

    def add(name, amount, carry_name, kind, key=None, items=()):
        nonlocal carry
        carry = check(carry_name, carry + amount, key) if key else carry + amount
        word = "loss" if carry < 0 else "profit" if carry_name == "Gross profit" else "income"
        shown = carry_name.rsplit(" ", 1)[0] + " " + word if key else carry_name
        chain.append(Stage(name, amount, carry, shown, list(items), kind))

    cost = _number(st, "cost_of_revenue")
    if cost:
        add("Cost of revenue", -cost, "Gross profit", "cost", "gross_profit")
    elif st.get("gross_profit") is not None:
        raise StatementError("'gross_profit' is given without 'cost_of_revenue'")

    opex = _items(st, "operating_expenses")
    gains = -sum(v for _, v in opex if v < 0)
    costs = [(n, v) for n, v in opex if v > 0]
    if gains:
        names = [n for n, v in opex if v < 0]
        add(names[0] if len(names) == 1 else "Other operating gains", gains,
            "Profit plus gains", "gain")
    # Banks and insurers report no operating income: their costs lead straight to pretax.
    has_operating = st.get("operating_income") is not None or _number(st, "other_income")
    if costs:
        name = "Operating expenses" if cost else "Costs and expenses"
        add(name, -sum(v for _, v in costs),
            "Operating income" if has_operating else "Pretax income", "cost",
            "operating_income" if has_operating else "pretax_income", costs)
    elif has_operating:
        check("Operating income", carry, "operating_income")

    other = _number(st, "other_income")
    if other:
        add("Other income, net" if other > 0 else "Other expense, net", other,
            "Pretax income", "gain" if other > 0 else "cost", "pretax_income")
    else:
        check("Pretax income", carry, "pretax_income")

    tax = _number(st, "income_tax") or 0
    after = _number(st, "other_after_tax") or 0
    if tax:
        add("Income tax" if tax > 0 else "Tax benefit", -tax,
            "Income after tax" if after else "Net income", "cost" if tax > 0 else "gain",
            None if after else "net_income")
    if after:
        add("Other after-tax items", after, "Net income", "gain" if after > 0 else "cost",
            "net_income")
    check("Net income", carry, "net_income")
    if not any(s.kind != "internal" for s in chain):
        raise StatementError("nothing to draw: there are no costs between revenue and net income")
    for s in chain:
        if s.carry_name == "Income after tax" and s.carry < 0:
            s.carry_name = "Loss after tax"
    chain[-1].carry_name = "Net loss" if net < 0 else "Net income"
    return revenue, segments, chain
