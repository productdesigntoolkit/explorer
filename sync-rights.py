#!/usr/bin/env python3
"""Mirror rights-exceptions.json from gitbook-methods into the explorer.

The GitHub Action builds data.js from files inside this repo only. The rights
file lives in the private repo gitbook-methods, so the build reads a mirror
copy (_sources/rights-exceptions.json), the same way method texts are mirrored
by sync-methods.sh. This script reads ../gitbook-methods/ and writes only into
this repo. It never touches another repo.

Usage:
  sync-rights.py            copy if the source differs
  sync-rights.py --check    write nothing; exit 1 if the mirror is missing or stale
  --root PATH               folder that contains gitbook-methods (default: parent of this repo)

Standard library only.
"""

import argparse
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
MIRROR = os.path.join(HERE, "_sources", "rights-exceptions.json")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--root", default=os.path.dirname(HERE))
    ap.add_argument("--check", action="store_true")
    args = ap.parse_args()

    src = os.path.join(args.root, "gitbook-methods", "rights-exceptions.json")
    if not os.path.isfile(src):
        print(f"missing source: {src}", file=sys.stderr)
        return 1
    with open(src, "rb") as f:
        data = f.read()
    try:
        json.loads(data.decode("utf-8"))
    except ValueError as e:
        print(f"source is not valid JSON: {e}", file=sys.stderr)
        return 1

    current = None
    if os.path.isfile(MIRROR):
        with open(MIRROR, "rb") as f:
            current = f.read()

    if current == data:
        print("rights mirror is current")
        return 0
    if args.check:
        print("rights mirror is " + ("missing" if current is None else "stale") + ", run sync-rights.py",
              file=sys.stderr)
        return 1
    os.makedirs(os.path.dirname(MIRROR), exist_ok=True)
    with open(MIRROR, "wb") as f:
        f.write(data)
    print(f"rights mirror written: {os.path.relpath(MIRROR, HERE)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
