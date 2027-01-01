"""Find where revenue comes from, using the tagged tables inside a filing.

A filing tags many overlapping breakdowns: products, segments, subtotals of both. A
breakdown is used only if its lines add up to the revenue the company reports.
"""

import json
import re
import xml.etree.ElementTree as ET

XBRLI = "{http://www.xbrl.org/2003/instance}"
LINK = "{http://www.xbrl.org/2003/linkbase}"
XLINK = "{http://www.w3.org/1999/xlink}"

CONCEPTS = ["Revenues", "RevenuesNetOfInterestExpense",
            "RevenueFromContractWithCustomerExcludingAssessedTax",
            "RevenueFromContractWithCustomerIncludingAssessedTax",
            "SalesRevenueNet", "SalesRevenueGoodsNet"]
PRODUCT, SEGMENT = "ProductOrServiceAxis", "StatementBusinessSegmentsAxis"
REGION = "StatementGeographicalAxis"  # used only when nothing better adds up
CONSOLIDATION = "ConsolidationItemsAxis"  # corporate items and sales between segments
# Often a subtotal of other lines, sometimes a line of its own (Apple's services).
GENERIC = {"ProductMember", "ServiceMember", "ServiceOtherMember"}
# Extra tags that only say which family a product is in.
FAMILY = {"KeyProductPortfolioAxis", "ReportingUnitAxis"}
# Standard tags whose label does not say what the revenue is.
NAMES = {"OtherCapitalizedPropertyPlantAndEquipmentMember": "Equipment"}
MOST = 10       # lines to draw before the smallest are grouped
MAX_LINES = 60  # a longer list is not a revenue table


def find_file(names, suffix):
    """The filing's data file: 'x_htm.xml' now, 'x-20180929.xml' in older filings."""
    for name in names:
        if name.endswith("_htm.xml") if suffix == "instance" else name.endswith(suffix):
            return name
    if suffix == "instance":
        return next((n for n in names if re.search(r"-\d{8}\.xml$", n)), None)
    return None


def read_facts(xml, start, end):
    """{(concept, {axis: member}): value} for one period, in the order of the filing."""
    root = ET.fromstring(xml)
    contexts = {}
    for c in root.iter(XBRLI + "context"):
        dates = [(c.findtext(f".//{XBRLI}{k}") or "").strip() for k in ("startDate", "endDate")]
        if dates == [start, end]:
            dims = {m.get("dimension").split(":")[-1]: (m.text or "").strip().split(":")[-1]
                    for m in c.iter() if m.get("dimension")}
            contexts[c.get("id")] = frozenset(
                (a, m) for a, m in dims.items() if m != "OperatingSegmentsMember"
                and not (PRODUCT in dims and a in FAMILY))
    facts = {}
    for f in root:
        concept = f.tag.split("}")[-1]
        if concept in CONCEPTS and f.get("contextRef") in contexts and (f.text or "").strip():
            facts.setdefault((concept, contexts[f.get("contextRef")]), float(f.text))
    # Drug makers give each product only by region, oil companies each segment, and Netflix each region only by product.
    sums = {}
    for (concept, dims), value in facts.items():
        axes = {a for a, _ in dims}
        if len(dims) == 2 and REGION in axes and axes & {PRODUCT, SEGMENT}:
            for dim in dims:
                if dim[0] == REGION and SEGMENT in axes:
                    continue
                key = (concept, frozenset([dim]))
                sums[key] = sums.get(key, 0) + value
    return {**facts, **{k: v for k, v in sums.items() if k not in facts}}


def _drop_subtotals(lines, close):
    """Remove any line equal to the run of two or more lines just before or after it."""
    lines = list(lines)
    found = True
    while found:
        found = False
        for i, (_, value) in enumerate(lines):
            before, after = lines[:i][::-1], lines[i + 1:]
            for run in (before, after):
                total = 0
                for n, (_, v) in enumerate(run, 1):
                    total += v
                    if n > 1 and close(total, value, n):
                        del lines[i]
                        found = True
                        break
                if found:
                    break
            if found:
                break
    return lines


def _adding_up(lines, revenue, close):
    """The lines, or an unbroken run of them, that add up to revenue."""
    for length in range(len(lines), 1, -1):
        for i in range(len(lines) - length + 1):
            run = lines[i:i + length]
            for option in (run, _drop_subtotals(run, close)):
                total = sum(v for _, v in option)
                # A full list may miss a sliver, such as currency hedges. A partial one may
                # not: with many runs to try, a near miss would sooner or later be chance.
                if len(option) > 1 and (close(total, revenue, len(option)) or
                                        length == len(lines)
                                        and abs(total - revenue) <= revenue * 0.0009):
                    return option
    return None


def breakdown(facts, revenue):
    """Return [((concept, dimensions), value)] that adds up to revenue, or None."""
    # Figures are rounded to thousands or millions, so each line may be half a unit out.
    values = [v for v in list(facts.values()) + [revenue] if v]
    unit = next((u for u in (1e6, 1e5, 1e3) if all(v % u == 0 for v in values)), 1)

    def close(a, b, lines):
        return abs(a - b) <= unit * (lines + 1) / 2

    options = []
    for concept in CONCEPTS:
        own = [(k, v) for k, v in facts.items() if k[0] == concept and v]
        for axis in (PRODUCT, SEGMENT, REGION):
            allowed = {axis, CONSOLIDATION} if axis == SEGMENT else {axis}
            lines = [(next(iter(k[1]))[1], (k, v)) for k, v in own
                     if len(k[1]) == 1 and next(iter(k[1]))[0] in allowed
                     and not next(iter(k[1]))[1].startswith("ReportableSegmentAggregation")]
            found = None
            for skip in (GENERIC, {"ProductMember"}, GENERIC - {"ProductMember"}, set()):
                kept = [line for member, line in lines if member not in skip]
                if not found and 2 <= len(kept) <= MAX_LINES:
                    found = _adding_up(kept, revenue, close)
            if not found or all(next(iter(k[1]))[1] in GENERIC for k, _ in found):
                continue
            if axis == SEGMENT:
                found = _split_segments(found, own, close)
            options.append((axis, found))
    if not options:
        return None
    # Prefer products or segments over regions, and breakdowns free of sales between
    # segments. Then a real product list wins (some segments are regions), then detail.
    return max(options, key=lambda o: (
        o[0] != REGION, all(v > 0 for _, v in o[1]),
        any(a == PRODUCT for k, _ in o[1] for a, _ in k[1]) and len(o[1]) > 2, len(o[1])))[1]


def _split_segments(lines, own, close):
    """Replace a segment by its products where the filing lists them in full."""
    result = []
    for key, value in lines:
        parts = [(k, v) for k, v in own if len(k[1]) == 2 and key[1] < k[1]
                 and {a for a, _ in k[1]} == {PRODUCT, SEGMENT}
                 and dict(k[1])[PRODUCT] not in GENERIC]
        split = None
        if 2 <= len(parts) <= MAX_LINES:
            clean = _drop_subtotals(parts, close)
            if close(sum(v for _, v in clean), value, len(clean)):
                split = clean
        result += split or [(key, value)]
    products = [dict(k[1]).get(PRODUCT) for k, _ in result if len(k[1]) == 2]
    # "Grocery" in two segments would read as a mistake; keep the segments whole.
    return result if len(products) == len(set(products)) else lines


def read_labels(xml):
    """{member: the company's own name for it}"""
    root = ET.fromstring(xml)
    places, texts, labels = {}, {}, {}
    for e in root.iter(LINK + "loc"):
        places[e.get(XLINK + "label")] = e.get(XLINK + "href").split("#")[-1].split("_")[-1]
    for e in root.iter(LINK + "label"):
        role = e.get(XLINK + "role", "").rsplit("/", 1)[-1]
        rank = {"terseLabel": 2, "label": 1}.get(role, 0)
        if rank and e.text:
            texts.setdefault(e.get(XLINK + "label"), []).append((rank, e.text.strip()))
    for e in root.iter(LINK + "labelArc"):
        member, found = places.get(e.get(XLINK + "from")), texts.get(e.get(XLINK + "to"))
        if member and found:
            labels.setdefault(member, {}).update(found)
    names = {}
    for member, by_rank in labels.items():
        name = by_rank.get(2) or by_rank[1]
        # Spell out a short form such as "CCG" if the full name is there.
        if name.isupper() and " " not in name and by_rank.get(1):
            name = by_rank[1]
        names[member] = name
    return names


def line_name(key, labels):
    dims = dict(key[1])
    member = dims.get(PRODUCT) or dims.get(SEGMENT) or dims.get(REGION) or dims.get(CONSOLIDATION)
    if CONSOLIDATION in dims:
        return "Corporate and other"
    name = NAMES.get(member) or labels.get(member) or re.sub(r"(?<=[a-z])(?=[A-Z])", " ", member.removesuffix("Member"))
    name = re.sub(r"\s+", " ", name)
    if name.isupper() and " " in name:
        name = name.title()
    name = re.sub(r"\s*\[Member\]|\s*\((?:\d+|[a-z])\)$", "", name)
    short = re.sub(r"\s+(Reportable |Operating |Business )?Segment$", "", name, flags=re.I).strip()
    return short or name


def to_segments(lines, labels):
    """Name the lines, and group what would crowd the chart."""
    named = {}
    for key, value in lines:
        name = line_name(key, labels)
        if value < 0 and CONSOLIDATION in dict(key[1]):
            name = "Sales between segments and other adjustments"
        named[name] = named.get(name, 0) + value
    gains = sorted(((n, v) for n, v in named.items() if v > 0), key=lambda i: -i[1])
    if len(gains) > MOST:
        rest = gains[MOST - 1:]
        gains = gains[:MOST - 1] + [(f"{len(rest)} smaller lines", sum(v for _, v in rest))]
    return [{"name": n, "value": v} for n, v in gains + [i for i in named.items() if i[1] < 0]]


def revenue_sources(get, base, period, revenue, minus=None):
    """Read a filing's breakdown. `get(url)` returns bytes.

    `minus` is (base, period, revenue) of a filing to subtract, for a fourth quarter.
    """
    def load(base, period):
        names = [i["name"] for i in
                 json.loads(get(base + "index.json"))["directory"]["item"]]
        instance = find_file(names, "instance")
        if not instance:
            return {}, names
        return read_facts(get(base + instance), period["start"], period["end"]), names

    facts, names = load(base, period)
    lines = breakdown(facts, revenue)
    if not lines:
        return []
    if minus:
        earlier, _ = load(minus[0], minus[1])
        if any(k not in earlier for k, _ in lines):
            return []
        lines = [(k, v - earlier[k]) for k, v in lines]
        target = revenue - minus[2]
        if abs(sum(v for _, v in lines) - target) > abs(target) * 0.0009:
            return []
        lines = [(k, v) for k, v in lines if v]
    label_file = find_file(names, "_lab.xml") or find_file(names, ".xsd")
    return to_segments(lines, read_labels(get(base + label_file)) if label_file else {})
