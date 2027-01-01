"""python3 -m sankeycharts fetch AAPL | draw data/AAPL-FY2024.json"""

import argparse
import json
import sys
from pathlib import Path

from .edgar import AUTOMATIC, EdgarError, fetch
from .render import render
from .statement import StatementError

ROOT = Path(__file__).resolve().parent.parent


def draw(path, out=None):
    st = json.loads(Path(path).read_text())
    if not isinstance(st, dict):
        raise StatementError("the file must hold one statement")
    out = Path(out) if out else ROOT / "charts" / (Path(path).stem + ".html")
    page = render(st)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(page, encoding="utf-8")
    print(f"Chart: {out}")
    for note in st.get("notes") or []:
        print(f"Note: {note}")


def main(argv=None):
    p = argparse.ArgumentParser(prog="sankeycharts", description="Income statements as Sankeys.")
    sub = p.add_subparsers(dest="command", required=True)
    f = sub.add_parser("fetch", help="get a statement from the SEC, then draw it")
    f.add_argument("ticker", nargs="+")
    f.add_argument("--year", type=int, help="fiscal year (default: latest)")
    f.add_argument("--quarter", type=int, choices=[1, 2, 3, 4], help="default: full year")
    d = sub.add_parser("draw", help="draw a statement file")
    d.add_argument("file", nargs="+")
    a = p.parse_args(argv)

    failed = 0
    for target in a.ticker if a.command == "fetch" else a.file:
        try:
            if a.command == "fetch":
                st = fetch(target, a.year, a.quarter)
                path = ROOT / "data" / f"{st['ticker']}-{st['period'].replace(' ', '-')}.json"
                if path.exists():  # keep segments that were added by hand
                    old = json.loads(path.read_text())
                    if old.get("segments") and old.get("segments_source") != AUTOMATIC:
                        st["segments"] = old["segments"]
                        st["segments_source"] = old.get("segments_source")
                        st["notes"] = [n for n in st["notes"]
                                       if not n.startswith("Revenue sources are not shown")]
                path.parent.mkdir(exist_ok=True)
                path.write_text(json.dumps(st, indent=2) + "\n")
                print(f"Data: {path}")
                draw(path)
            else:
                draw(target)
        except (EdgarError, StatementError, OSError, json.JSONDecodeError) as e:
            failed = 1
            print(f"{target}: {e}", file=sys.stderr)
    return failed
