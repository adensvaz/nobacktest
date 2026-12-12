"""Command line: python -m nobacktest [tick | report | verify]"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from . import engine, ledger, report


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(prog="nobacktest")
    parser.add_argument("command", choices=["tick", "report", "verify"])
    parser.add_argument("--root", default=".", help="repository root")
    parser.add_argument("--repo", default="adensvaz/nobacktest")
    args = parser.parse_args(argv)
    root = Path(args.root).resolve()

    if args.command == "tick":
        print(json.dumps(engine.tick(root)))
        report.write(root, args.repo)
        return 0
    if args.command == "report":
        data = report.write(root, args.repo)
        print(report.markdown_table(data))
        return 0
    ok = True
    for name in (engine.DECISIONS, engine.EQUITY):
        good, message = ledger.verify(root / name)
        ok = ok and good
        print(f"{'OK  ' if good else 'FAIL'} {name}: {message}")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
