#!/usr/bin/env python3
"""Schreibt alle Methodenzaehler aus data.js in die Dokumente, die sie nennen.

Eine Methode zu ergaenzen heisst heute, an mehreren Stellen Zahlen nachzuziehen.
Dieses Skript ist die einzige Stelle, die das tut. Die Zahlen stammen aus dem Block
`counts` in data.js (build.py). Seiten unter src/ und brands/*/brand.json tragen
Platzhalter {{COUNT_*}} statt Ziffern; `--check` meldet fest geschriebene Zahlen. `--check` schreibt nicht,
sondern meldet nur Abweichungen und liefert Exit 1.

Nur Standardbibliothek.
"""

import os, re, sys, json, argparse

import pdtlib

SPACES = ["strategy-space", "problem-space", "solution-space", "product-space", "market-space"]
CMD_FOR_SPACE = {s: s.replace("-space", "") for s in SPACES}
LABEL_FOR_SPACE = {
    "strategy-space": "Strategy Space",
    "problem-space": "Problem Space",
    "solution-space": "Solution Space",
    "product-space": "Product Space",
    "market-space": "Market Space",
}


def load_counts(explorer):
    """Counts from the `counts` block of data.js (written by build.py, the one source)."""
    p = os.path.join(explorer, "data.js")
    data = pdtlib.load_data_js(p)
    if "counts" not in data:
        sys.exit("data.js hat keinen Block counts, build.py laufen lassen")
    c = data["counts"]
    per = {s: c["je_bereich"][CMD_FOR_SPACE[s]]["methoden"] for s in SPACES}
    return per, c["methoden"]


def targets(root, explorer, per, total):
    """Liste von (pfad, [(regex, ersetzung), ...]). Ersetzung darf \\g<1> nutzen."""
    gitbook = os.path.join(root, "gitbook-methods")
    plugin = os.path.join(root, "pdt-claude-plugin", "commands")
    t = []

    # Explorer README, Gesamtzahl
    t.append((os.path.join(explorer, "README.md"), [
        (r"\d+ methods across 5 spaces", f"{total} methods across 5 spaces"),
    ]))

    # GitHub README der Methodenbibliothek: Gesamtzahl, Aufzaehlung, Strukturbaum
    rules = [(r"\*\*[\d+]+ Methoden, Tools und Templates\*\*", f"**{total} Methoden, Tools und Templates**")]
    for s in SPACES:
        rules.append((rf"(\*\*{LABEL_FOR_SPACE[s]}\*\* \()\d+( Methoden\))", rf"\g<1>{per[s]}\g<2>"))
        rules.append((rf"(├── {s}/\s+# )\d+( Methoden)", rf"\g<1>{per[s]}\g<2>"))
    t.append((os.path.join(gitbook, "GITHUB_README.md"), rules))

    # GitBook Landing Page, Gesamtzahl
    t.append((os.path.join(gitbook, "README.md"), [
        (r"\*\*[\d+]+ Methoden, Tools und Templates\*\*", f"**{total} Methoden, Tools und Templates**"),
    ]))

    # Seiten und Markenkonfigurationen nennen Zahlen nicht mehr als Ziffern, sondern
    # als {{COUNT_*}} (build-brands.py fuellt sie aus data.js). Siehe stray_numbers().

    # Space-Commands des Plugins, zwei Zaehler je Datei
    for s in SPACES:
        t.append((os.path.join(plugin, CMD_FOR_SPACE[s] + ".md"), [
            (r"\(\d+ templates\)", f"({per[s]} templates)"),
            (r"## Templates \(\d+\)", f"## Templates ({per[s]})"),
        ]))
    return t


def stray_numbers(explorer):
    """Fest geschriebene Methoden-/Agent-Zahlen in Quellseiten und Markenwerten (sollten {{COUNT_*}} sein)."""
    pat = re.compile(r"\b\d+ (Methoden|Agents|Spaces)\b|<div class=\"fact-n\">\d+<|<span class=\"space-n\">\d+<")
    files = [os.path.join(explorer, "src", f) for f in sorted(os.listdir(os.path.join(explorer, "src")))
             if f.endswith(".html")]
    files += [os.path.join(explorer, "brands", b, "brand.json")
              for b in sorted(os.listdir(os.path.join(explorer, "brands")))]
    out = []
    for path in files:
        if not os.path.isfile(path):
            continue
        for n, line in enumerate(open(path, encoding="utf-8"), 1):
            if pat.search(line):
                out.append(f"{os.path.relpath(path, explorer)}:{n}: fest geschriebene Zahl, {{{{COUNT_*}}}} verwenden")
    return out


def main():
    here = os.path.dirname(os.path.abspath(__file__))
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", default=os.path.dirname(here))
    ap.add_argument("--check", action="store_true", help="nur melden, nichts schreiben")
    args = ap.parse_args()
    root = os.path.abspath(args.root)

    per, total = load_counts(here)
    drift, written = [], []

    for path, rules in targets(root, here, per, total):
        if not os.path.isfile(path):
            drift.append(f"{os.path.relpath(path, root)}: Datei nicht gefunden")
            continue
        src = open(path, encoding="utf-8").read()
        new = src
        for pat, rep in rules:
            if not re.search(pat, new):
                drift.append(f"{os.path.relpath(path, root)}: Muster nicht gefunden, {pat}")
                continue
            new = re.sub(pat, rep, new)
        if new != src:
            rel = os.path.relpath(path, root)
            if args.check:
                drift.append(f"{rel}: Zaehler veraltet")
            else:
                open(path, "w", encoding="utf-8").write(new)
                written.append(rel)

    drift += stray_numbers(here)
    print(f"{total} Methoden: " + ", ".join(f"{CMD_FOR_SPACE[s]} {per[s]}" for s in SPACES))
    if args.check:
        if drift:
            print("\nAbweichungen:")
            for d in drift:
                print(f"  {d}")
            return 1
        print("Alle Zaehler aktuell.")
        return 0
    for w in written:
        print(f"  aktualisiert: {w}")
    for d in drift:
        print(f"  PROBLEM: {d}")
    if not written and not drift:
        print("  nichts zu tun, alle Zaehler waren aktuell")
    return 1 if drift else 0


if __name__ == "__main__":
    sys.exit(main())
