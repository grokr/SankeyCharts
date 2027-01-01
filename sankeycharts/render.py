"""Lay out an income statement as a Sankey and write a self-contained HTML page."""

from dataclasses import dataclass, field
from html import escape

from .statement import stages

PLOT = 360      # height of the widest point, in px
NODE_W = 14
COL = 190       # distance between columns
GAP = 52        # vertical gap between branches; leaves room for a two-line label
ITEM_GAP = 30
SYMBOLS = {"USD": "$", "EUR": "€", "GBP": "£", "JPY": "¥"}


@dataclass
class Node:
    name: str
    value: float          # signed, as reported
    kind: str             # revenue | profit | cost | loss | internal
    col: int = 0
    y: float = 0
    h: float = 0
    label: str = "above"  # above | left | right
    links_in: list = field(default_factory=list)
    links_out: list = field(default_factory=list)


@dataclass
class Link:
    source: Node
    target: Node
    value: float
    kind: str
    y0: float = 0
    y1: float = 0
    h: float = 0


def money(value, currency="USD"):
    symbol = SYMBOLS.get(currency, currency + " ")
    size = abs(value)
    for limit, suffix in ((1e12, "T"), (1e9, "B"), (1e6, "M"), (1e3, "K"), (0, "")):
        # Compare after rounding, so 999.96M reads as 1.0B and not 1000.0M.
        if size >= limit * 0.99995:
            text = f"{size / (limit or 1):,.{2 if limit == 1e12 else 1 if suffix else 0}f}"
            return f"{'−' if value < 0 else ''}{symbol}{text}{suffix}"


def layout(st):
    """Return (nodes, links) with positions.

    Each stage joins exactly three nodes (carry, amount, next carry), so the whole
    statement is a tree. Profits run along the top with costs peeling off below. Losses
    run the other way: a loss is a source on the left that pays for costs on its right.
    """
    revenue, segments, chain = stages(st)
    scale = st.get("scale", 1)
    largest = max([revenue] + [abs(s.carry) for s in chain] + [abs(s.amount) for s in chain])
    first = revenue
    if chain[0].kind == "internal":
        first = revenue - chain[0].amount
        largest = max(largest, first)
    px = PLOT / largest
    nodes, links = [], []

    def node(name, value, kind, col=0, y=0.0, label="above"):
        n = Node(name, value * scale, kind, col, y, max(abs(value) * px, 1.5), label)
        nodes.append(n)
        return n

    def link(a, b, value, kind):
        if value > 0:
            l = Link(a, b, value * scale, kind, h=max(value * px, 1.0))
            links.append(l)
            a.links_out.append(l)
            b.links_in.append(l)

    def carry_node(value, name):
        if name == "Revenue":
            return node(name, value, "revenue")
        return node(name, value, "profit" if value >= 0 else "loss")

    last = chain[-1]
    nxt = carry_node(last.carry, last.carry_name)
    nxt.label = "right" if last.carry >= 0 else "left"
    top, floor = nxt.y, nxt.y + nxt.h  # extent used so far

    for i in range(len(chain) - 1, -1, -1):
        s = chain[i]
        prev_value = chain[i - 1].carry if i else first
        prev = carry_node(prev_value, chain[i - 1].carry_name) if i else \
            node("Revenue" if first == revenue else "Before deductions", first, "revenue")
        amount, size = s.amount, abs(s.amount) * px
        adj = node(s.name, amount, "profit" if amount > 0 else
                   "internal" if s.kind == "internal" else "cost")
        adj.h = max(size, 1.5)
        adj.label = "left" if amount > 0 else "right"
        kind = adj.kind
        items_h = (sum(max(v * px, 1.5) for _, v in s.items)
                   + ITEM_GAP * (len(s.items) - 1)) if len(s.items) > 1 else 0
        was_up, is_up = prev_value >= 0, s.carry >= 0

        if was_up and is_up:
            prev.col = nxt.col - 1
            if amount > 0:
                prev.y = nxt.y + size
                adj.col, adj.y = prev.col, top - GAP - adj.h
                top = adj.y
                link(adj, nxt, amount, kind)
                link(prev, nxt, prev_value, "profit")
            else:
                prev.y = nxt.y
                adj.col, band = nxt.col, floor + GAP
                adj.y = band + max(0, (items_h - adj.h) / 2)
                floor = band + max(adj.h, items_h)
                link(prev, nxt, s.carry, nxt.kind)
                link(prev, adj, -amount, kind)
        elif not was_up and not is_up:
            prev.col = nxt.col + 1
            if amount > 0:
                prev.y = nxt.y - size
                adj.col = nxt.col
                top = min(top, prev.y)
                adj.y = top - GAP - adj.h
                link(adj, prev, amount, kind)
                link(nxt, prev, -s.carry, "loss")
            else:
                prev.y = nxt.y + size
                adj.col = prev.col
                adj.y = top - GAP - max(adj.h, items_h) + max(0, (items_h - adj.h) / 2)
                link(nxt, adj, -amount, kind)
                link(nxt, prev, -prev_value, "loss")
            top = min(top, adj.y)
            floor = max(floor, prev.y + prev.h)
        elif was_up:  # a cost bigger than what was left: the profit and the loss both pay it
            prev.col = nxt.col
            prev.y = floor + GAP
            adj.col = nxt.col + 1
            adj.y = (nxt.y + prev.y + prev.h - adj.h) / 2
            top = min(top, adj.y + (adj.h - items_h) / 2)
            floor = max(prev.y + prev.h, adj.y + (adj.h + items_h) / 2)
            link(nxt, adj, -s.carry, "loss")
            link(prev, adj, prev_value, kind)
        else:  # a gain bigger than the loss so far: it covers the loss and the rest is profit
            prev.col = nxt.col
            prev.y = floor + GAP
            adj.col, adj.y = nxt.col - 1, nxt.y
            floor = prev.y + prev.h
            link(adj, nxt, s.carry, "profit")
            link(adj, prev, -prev_value, kind)

        if len(s.items) == 1:
            adj.name = s.items[0][0]
        elif s.items:
            adj.label = "above"
            y = adj.y + (adj.h - items_h) / 2
            for name, value in sorted(s.items, key=lambda i: -i[1]):
                item = node(name, -value, "cost", adj.col + 1, y, "right")
                y += item.h + ITEM_GAP
                link(adj, item, value, "cost")
        nxt = prev

    rev = nxt
    if segments:
        used = [n.y + n.h for n in nodes if n.col <= rev.col - 1]
        total = sum(max(v * px, 1.5) for _, v in segments) + ITEM_GAP * (len(segments) - 1)
        y = rev.y + (rev.h - total) / 2
        y = max([y] + [u + GAP for u in used])
        for name, value in sorted(segments, key=lambda s: -s[1]):
            seg = node(name, value, "revenue", rev.col - 1, y, "left")
            y += seg.h + ITEM_GAP
            link(seg, rev, value, "revenue")
    elif not any(n.col < rev.col for n in nodes):
        rev.label = "left"

    shift_col, shift_y = min(n.col for n in nodes), min(n.y for n in nodes)
    for n in nodes:
        n.col -= shift_col
        n.y -= shift_y
    for n in nodes:
        for ls, end, far in ((n.links_out, "y0", "target"), (n.links_in, "y1", "source")):
            y = n.y
            for l in sorted(ls, key=lambda l: getattr(l, far).y):
                setattr(l, end, y)
                y += l.h
    return nodes, links


CSS = """
.viz-root{color-scheme:light;--page:#f9f9f9;--surface:#fff;--ink:#191919;--ink2:#666;
--line:#e7e7e7;--revenue:#008a17;--internal:#8a8a8a;--profit:#257de0;--cost:#ec4647;--flow:.32}
@media (prefers-color-scheme:dark){:root:where(:not([data-theme="light"])) .viz-root{
color-scheme:dark;--page:#0b0b0b;--surface:#191919;--ink:#efefef;--ink2:#9c9c9c;
--line:#303030;--revenue:#0aac23;--profit:#338ced;--cost:#eb6263;--flow:.4}}
:root[data-theme="dark"] .viz-root{color-scheme:dark;--page:#0b0b0b;--surface:#191919;
--ink:#efefef;--ink2:#9c9c9c;--line:#303030;--revenue:#0aac23;--profit:#338ced;--cost:#eb6263;--flow:.4}
*{box-sizing:border-box}
body{margin:0;padding:24px 16px;background:var(--page);color:var(--ink);
font:14px/1.45 system-ui,-apple-system,"Segoe UI",sans-serif}
main{max-width:1320px;margin:auto}
h1{font-size:22px;line-height:1.25;margin:0 0 4px}
.sub,.notes,.source{color:var(--ink2)} .sub{margin:0 0 16px}
.card{background:var(--surface);border:1px solid var(--line);border-radius:12px;padding:16px}
.legend{display:flex;flex-wrap:wrap;gap:6px 18px;color:var(--ink2);font-size:13px}
.legend i{display:inline-block;width:12px;height:12px;border-radius:3px;margin-right:6px;
vertical-align:-1px}
.scroll{overflow-x:auto} svg{display:block;width:100%;height:auto;margin-top:8px}
.link{fill-opacity:var(--flow);outline:none} .link:hover,.link:focus{fill-opacity:.65}
.node{outline:none} .node:hover,.node:focus{stroke:var(--ink);stroke-width:1.5}
.revenue{fill:var(--revenue)} .internal{fill:var(--internal)} .profit{fill:var(--profit)} .cost,.loss{fill:var(--cost)}
text{font-size:13px;fill:var(--ink2);pointer-events:none;
paint-order:stroke;stroke:var(--surface);stroke-width:3px;stroke-linejoin:round}
text .v{fill:var(--ink);font-weight:600}
details{margin-top:16px} summary{cursor:pointer}
a{color:var(--profit)}
table{border-collapse:collapse;margin-top:8px;width:100%;max-width:560px}
th,td{text-align:left;padding:6px 8px;border-bottom:1px solid var(--line)}
th{font-weight:500;color:var(--ink2)}
.source{overflow-wrap:anywhere} td+td{white-space:nowrap}
td+td,th+th{text-align:right;font-variant-numeric:tabular-nums}
#tip{position:fixed;display:none;pointer-events:none;background:var(--surface);
color:var(--ink2);border:1px solid var(--line);border-radius:8px;padding:8px 10px;
box-shadow:0 4px 16px rgba(0,0,0,.18);max-width:280px;z-index:2}
#tip b{display:block;color:var(--ink);font-size:15px}
"""

JS = """
const tip=document.getElementById('tip');
function show(el,x,y){tip.replaceChildren();const b=document.createElement('b');
b.textContent=el.dataset.v;tip.append(b,el.dataset.n);tip.style.display='block';
const r=tip.getBoundingClientRect();
tip.style.left=Math.max(8,Math.min(x+14,innerWidth-r.width-8))+'px';
tip.style.top=Math.max(8,Math.min(y+14,innerHeight-r.height-8))+'px'}
const hide=()=>tip.style.display='none';
document.querySelectorAll('[data-v]').forEach(el=>{
el.addEventListener('pointermove',e=>show(el,e.clientX,e.clientY));
el.addEventListener('pointerleave',hide);el.addEventListener('blur',hide);
el.addEventListener('focus',()=>{const r=el.getBoundingClientRect();
show(el,r.left+r.width/2,r.top+r.height/2)})});
"""


def _svg(st, nodes, links):
    currency = st.get("currency", "USD")
    revenue = st["revenue"] * st.get("scale", 1)

    last_col = max(n.col for n in nodes)

    def room(side):
        """Margin needed so that no label on this side runs off the plot."""
        need = 60
        for n in nodes:
            if n.label == side:
                columns = n.col if side == "left" else last_col - n.col
                chars = max(len(n.name), len(money(n.value, currency)) + 1)
                need = max(need, 7.4 * chars + 20 - columns * COL)
        return need

    left, right, top = room("left"), room("right"), 48
    width = left + last_col * COL + NODE_W + right
    height = top + max(n.y + n.h for n in nodes) + 28

    def tip(name, value):
        share = f"{abs(value) / revenue:.1%} of revenue"
        v, n = money(value, currency), f"{name} · {share}"
        return (f'tabindex="0" role="img" data-v="{escape(v)}" data-n="{escape(n)}" '
                f'aria-label="{escape(f"{name}: {v}, {share}")}"')

    flows, bars, labels = [], [], []
    for l in links:
        x0, x1 = left + l.source.col * COL + NODE_W, left + l.target.col * COL
        mid, a, b = (x0 + x1) / 2, top + l.y0, top + l.y1
        flows.append(
            f'<path class="link {l.kind}" d="M{x0:.1f} {a:.1f}C{mid:.1f} {a:.1f} {mid:.1f} '
            f'{b:.1f} {x1:.1f} {b:.1f}V{b + l.h:.1f}C{mid:.1f} {b + l.h:.1f} {mid:.1f} '
            f'{a + l.h:.1f} {x0:.1f} {a + l.h:.1f}Z" '
            f'{tip(f"{l.source.name} → {l.target.name}", l.value)}/>')
    for n in nodes:
        x, y = left + n.col * COL, top + n.y
        # Costs are stored negative; the colour and name already say they are costs.
        shown = abs(n.value) if n.kind in ("cost", "internal") else n.value
        bars.append(f'<rect class="node {n.kind}" x="{x:.1f}" y="{y:.1f}" width="{NODE_W}" '
                    f'height="{n.h:.1f}" rx="2" {tip(n.name, shown)}/>')
        value = f'<tspan class="v">{escape(money(shown, currency))}</tspan>'
        if n.label == "above":
            tx, anchor, ys = x + NODE_W / 2, "middle", (y - 23, y - 7)
        else:
            tx = x - 8 if n.label == "left" else x + NODE_W + 8
            anchor = "end" if n.label == "left" else "start"
            ys = (y + n.h / 2 - 4, y + n.h / 2 + 12)
        labels.append(f'<text text-anchor="{anchor}"><tspan x="{tx:.1f}" y="{ys[0]:.1f}">'
                      f'{escape(n.name)}</tspan><tspan x="{tx:.1f}" y="{ys[1]:.1f}">{value}'
                      f'</tspan></text>')
    return (f'<svg viewBox="0 0 {width:.0f} {height:.0f}" style="min-width:{width * .8:.0f}px;max-width:{width * 1.15:.0f}px" '
            f'role="group" aria-label="Sankey chart of the income statement">'
            + "".join(flows + bars + labels) + "</svg>")


def _table(st):
    revenue, segments, chain = stages(st)
    scale, currency = st.get("scale", 1), st.get("currency", "USD")
    rows = [(f"{n} (revenue)", v, False) for n, v in segments]
    if chain[0].kind != "internal":
        rows.append(("Revenue", revenue, True))
    for s in chain:
        rows += [(n, -v, False) for n, v in s.items] if s.items else [(s.name, s.amount, False)]
        rows.append((s.carry_name, s.carry, True))
    body = "".join(
        f"<tr><td>{'<b>' if b else ''}{escape(n)}{'</b>' if b else ''}</td>"
        f"<td>{escape(money(v * scale, currency))}</td><td>{v / revenue:.1%}</td></tr>"
        for n, v, b in rows)
    return ("<details><summary>Show as a table</summary><table><thead><tr><th>Line</th>"
            f"<th>Amount</th><th>% of revenue</th></tr></thead><tbody>{body}</tbody></table>"
            "</details>")


def render(st):
    """Return the chart as a complete HTML page."""
    nodes, links = layout(st)
    title = f"{st.get('company', 'Income statement')}, {st.get('period', '')}".rstrip(", ")
    dates = " to ".join(d for d in (st.get("period_start"), st.get("period_end")) if d)
    source = str(st.get("source") or "")
    if source.startswith("https://"):
        source = f'<a href="{escape(source)}">{escape(source)}</a>'
    else:
        source = escape(source)
    if st.get("segments") and st.get("segments_source"):
        source += f"<br>Revenue by segment: {escape(str(st['segments_source']))}"
    internal = ('<span><i style="background:var(--internal)"></i>Taken off to reach revenue</span>'
                if any(n.kind == "internal" for n in nodes) else "")
    notes = "".join(f"<li>{escape(str(n))}</li>" for n in st.get("notes") or [])
    return f"""<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>{escape(title)}</title><style>{CSS}</style></head>
<body class="viz-root"><main>
<h1>{escape(title)}</h1>
<p class="sub">Income statement{" · " + escape(dates) if dates else ""}</p>
<div class="card"><div class="legend">
<span><i style="background:var(--revenue)"></i>Revenue</span>
<span><i style="background:var(--profit)"></i>Profit and gains</span>
<span><i style="background:var(--cost)"></i>Costs and losses</span>{internal}</div>
<div class="scroll">{_svg(st, nodes, links)}</div></div>
{_table(st)}
{f'<ul class="notes">{notes}</ul>' if notes else ""}
{f'<p class="source">Source: {source}</p>' if source else ""}
</main><div id="tip" role="status"></div><script>{JS}</script></body></html>
"""
