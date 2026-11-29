#!/usr/bin/env python3
"""Acceptance test for the Bereich/Skill model in build.py.

Positive: 85 methods, exactly 5 with download "nein" (the five Strategyzer
methods named by rights-exceptions.json), all ids unique, legacy keys intact.
Negative: unknown ids, duplicates, empty required fields and a wrong bereich
must each produce a validation error. Negative cases run on a temporary copy.

Run: python3 test-skill-model.py [--rights PATH]
Exit 1 on any failed check. Standard library only.
"""

import argparse
import importlib.util
import json
import os
import re
import shutil
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
EXPECTED_METHODS = 85
EXPECTED_NO_DOWNLOAD = 5
SPACE_DIRS = ["strategy-space", "problem-space", "solution-space", "product-space", "market-space"]

sys.path.insert(0, HERE)
import pdtsources  # noqa: E402

spec = importlib.util.spec_from_file_location("build", os.path.join(HERE, "build.py"))
build = importlib.util.module_from_spec(spec)
spec.loader.exec_module(build)

failed = []


def check(name, ok, detail=""):
    print(("ok   " if ok else "FAIL ") + name + (f"  {detail}" if detail else ""))
    if not ok:
        failed.append(name)


def quiet_collect(rights):
    """build.collect prints progress lines; keep the test output readable."""
    real_stdout = sys.stdout
    sys.stdout = open(os.devnull, "w")
    try:
        return build.collect(rights)
    finally:
        sys.stdout.close()
        sys.stdout = real_stdout


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--rights", default=build.default_rights())
    args = ap.parse_args()

    # ---- positive ----
    data, errors = quiet_collect(args.rights)
    check("no validation errors", not errors, "; ".join(errors[:3]))
    skills = data["skills"]
    check(f"{EXPECTED_METHODS} methods", len(skills) == EXPECTED_METHODS, str(len(skills)))
    ids = [s["id"] for s in skills]
    check("all ids unique", len(ids) == len(set(ids)))
    nein = sorted(s["id"] for s in skills if s["download"] == "nein")
    check(f"exactly {EXPECTED_NO_DOWNLOAD} with download nein", len(nein) == EXPECTED_NO_DOWNLOAD, str(nein))
    with open(args.rights, encoding="utf-8") as f:
        raw = json.load(f)
    with_status = sorted(k for k, v in raw.items() if not k.startswith("_") and "status" in v)
    check("download nein equals the rights entries with status", nein == with_status)
    check("all other methods have download ja", all(s["download"] == "ja" for s in skills if s["id"] not in nein))
    check("lean-canvas stays public", next(s for s in skills if s["id"] == "lean-canvas")["download"] == "ja")
    check("five bereiche in order", [b["id"] for b in data["bereiche"]] ==
          ["strategy", "problem", "solution", "product", "market"])
    check("every skill has zugang explorer and a tags list",
          all(s["zugang"] == "explorer" and isinstance(s["tags"], list) for s in skills))
    restricted = sorted(k for k, v in raw.items() if not k.startswith("_") and "status" in v
                        and "Creative Commons Attribution-ShareAlike 3.0" not in v.get("bedingung", ""))
    no_spdx = sorted(s["id"] for s in skills if not s["lizenz"]["spdx"])
    check("licence id empty exactly for the four restricted Strategyzer methods",
          no_spdx == restricted and len(no_spdx) == 4, str(no_spdx))
    check("all other methods carry an SPDX id (default CC-BY-NC-SA-4.0)",
          all(s["lizenz"]["spdx"] for s in skills if s["id"] not in no_spdx) and
          next(s for s in skills if s["id"] == "personas")["lizenz"]["spdx"] == "CC-BY-NC-SA-4.0")
    check("tags derive from group (ASCII slug)",
          all(s["tags"][:1] == [build.tag_slug(s["group"])] for s in skills if s["group"]) and
          next(s for s in skills if s["id"] == "personas")["tags"] == ["synthesis-analysis"] and
          all(re.fullmatch(r"[a-z0-9]+(-[a-z0-9]+)*", t) for s in skills for t in s["tags"]))
    check("legacy keys spaces and methods present",
          set(data) >= {"spaces", "methods"} and
          all(set(m) == {"title", "space", "file", "desc", "use", "gitbook", "skill"}
              for v in data["methods"].values() for m in v))
    check("methods and skills agree per space",
          {k: len(v) for k, v in data["methods"].items()} ==
          {k: sum(1 for s in skills if s["bereich"] + "-space" == k) for k in data["methods"]})

    # ---- agents and plugin (B1.3) ----
    agents, plugins = data["agents"], data["plugins"]
    aids = [a["id"] for a in agents]
    check("11 agents, ids unique", len(agents) == 11 and len(set(aids)) == 11, str(len(agents)))
    check("5 bereichs-agents (one per bereich) and 6 spezialisten",
          sorted(a["bereich"] for a in agents if a["rolle"] == "bereichs-agent") ==
          sorted(b["id"] for b in data["bereiche"]) and
          sum(1 for a in agents if a["rolle"] == "spezialist" and a["bereich"] is None) == 6)
    check("agent fields complete", all(a["id"] and a["name"] and a["einzeiler"] and a["plugin"] == "pdt"
                                       and a["download"] == "ja" for a in agents))
    check("agent skill references are known skills or plugin commands",
          all(sid in set(ids) | set(plugins[0]["weitere_befehle"]) for a in agents for sid in a.get("skills", [])))
    check("one plugin pdt, agents list equals the 11 ids", len(plugins) == 1 and plugins[0]["id"] == "pdt"
          and plugins[0]["agents"] == aids)
    check("plugin skills are directory skills with download ja, none of the five",
          all(i in set(ids) and i not in nein for i in plugins[0]["skills"]) and len(plugins[0]["skills"]) == 80,
          str(len(plugins[0]["skills"])))
    check("plugin lists version, installation, 2 helper skills",
          plugins[0]["version"] and plugins[0]["installation"]["installieren"] and
          plugins[0]["hilfs_skills"] == ["method-finder", "pdt-memory"])

    # ---- playbooks (B1.4) ----
    pbs = data["playbooks"]
    check("4 playbooks: discovery-sprint-2d, discovery-sprint-3d, full-journey, strategy-deep-dive",
          sorted(p["id"] for p in pbs) == ["discovery-sprint-2d", "discovery-sprint-3d", "full-journey",
                                           "strategy-deep-dive"])
    check("playbook fields complete (dauer, zielgruppe, bereiche, skills, tags)",
          all(p["name"] and p["description"] and p["dauer"]["tage"] >= 1 and p["dauer"]["minuten"] > 0 and
              p["zielgruppe"] and p["bereiche"] and p["skills"] and p["tags"] and p["plugins"] == ["pdt"]
              for p in pbs))
    check("durations derived: 2d = 2 days / 1035 min, 3d = 3 days, full-journey = 5, deep-dive = 2",
          {p["id"]: (p["dauer"]["tage"]) for p in pbs} ==
          {"discovery-sprint-2d": 2, "discovery-sprint-3d": 3, "full-journey": 5, "strategy-deep-dive": 2}
          and next(p for p in pbs if p["id"] == "discovery-sprint-2d")["dauer"]["minuten"] == 1035)
    composite = pdtsources.COMPOSITE_ALIASES
    unresolved = {r["id"] for p in pbs for r in p["skills"] if r["id"] not in set(ids)}
    check("every playbook skill id is a known skill (only the Strategyzer composite is an allowed alias)",
          unresolved <= composite, str(unresolved))
    check("Strategyzer skills in playbooks are nur_beschreibung, all others are not",
          all(r["nur_beschreibung"] == (r["id"] in set(nein) or r["id"] in composite)
              for p in pbs for r in p["skills"]))

    # ---- negative, on a temporary copy ----
    tmp = tempfile.mkdtemp(prefix="pdt-skill-model-")
    real_root = build.ROOT
    try:
        for d in SPACE_DIRS + ["skills", "_sources"]:
            shutil.copytree(os.path.join(HERE, d), os.path.join(tmp, d))
        build.ROOT = tmp

        def mutate(rel, fn):
            p = os.path.join(tmp, rel)
            orig = open(p, encoding="utf-8").read()
            with open(p, "w", encoding="utf-8") as f:
                f.write(fn(orig))
            return p, orig

        def restore(p, orig):
            with open(p, "w", encoding="utf-8") as f:
                f.write(orig)

        def errs(rights=args.rights):
            return quiet_collect(rights)[1]

        check("clean copy has no errors", errs() == [])

        a, b = "problem-space/Affinity_Mapping.md", "problem-space/Competitive_Analysis.md"
        p, o = mutate(b, lambda s: s.replace("skill: competitive-analysis", "skill: affinity-mapping"))
        check("duplicate id is an error", any("duplicate id" in e for e in errs()))
        restore(p, o)

        p, o = mutate(a, lambda s: re.sub(r'^oneliner:.*$', 'oneliner: ""', s, flags=re.M))
        check("empty oneliner is an error", any("empty field oneliner" in e for e in errs()))
        restore(p, o)

        p, o = mutate(a, lambda s: re.sub(r'^title:.*$', 'title: ""', s, count=1, flags=re.M)
                      .replace("# Affinity Mapping", "Affinity Mapping"))
        check("empty title is an error", any("empty title" in e for e in errs()))
        restore(p, o)

        p, o = mutate(a, lambda s: s.replace("space: problem-space", "space: wrong-space"))
        check("bereich outside the five is an error", any("bereich/space" in e for e in errs()))
        restore(p, o)

        p, o = mutate("strategy-space/Business_Model_Canvas.md",
                      lambda s: s.replace("space: strategy-space", "space: strategy-space\nskill: business-model-kanvas"))
        check("unknown id (rights entry without method) is an error",
              any("matches no method" in e for e in errs()))
        restore(p, o)

        p, o = mutate(a, lambda s: s.replace("skill: affinity-mapping", ""))
        check("method without skill field and without rights entry is an error",
              any("no skill field" in e for e in errs()))
        restore(p, o)

        p, o = mutate("_sources/playbooks/presets/full-journey.yaml",
                      lambda s: s.replace("id: okr-framework", "id: okr-frameworkk"))
        check("unknown skill id in a playbook is an error", any("unknown skill id" in e for e in errs()))
        restore(p, o)

        p, o = mutate("_sources/playbooks/discovery-sprint-2d/_meta.yaml",
                      lambda s: s.replace("  days: 2", "  days: 3", 1))
        check("stated duration that differs from the schedule is an error",
              any("duration.days" in e for e in errs()))
        restore(p, o)

        p, o = mutate("_sources/plugin/agents/space-problem.md", lambda s: s.replace("/pdt:personas", "/pdt:personaz"))
        check("unknown skill id in an agent is an error", any("skill 'personaz' is unknown" in e for e in errs()))
        restore(p, o)

        p, o = mutate("_sources/plugin/manifest.json",
                      lambda s: s.replace('"commands": [', '"commands": [\n    "business-model-canvas",', 1))
        check("plugin that ships a method with download nein is an error", any("forbids it" in e for e in errs()))
        restore(p, o)

        p, o = mutate("_sources/plugin/agents/specialist-legal.md", lambda s: s.replace("name: specialist-legal", "name: specialist-law", 1))
        check("agent name that differs from the file name is an error", any("does not match the file name" in e for e in errs()))
        restore(p, o)

        bad = os.path.join(tmp, "rights.json")
        broken = {k: dict(v) for k, v in raw.items() if not k.startswith("_")}
        broken["lean-canvas"]["rechteinhaber"] = ""
        with open(bad, "w", encoding="utf-8") as f:
            json.dump(broken, f)
        check("empty rights field is an error", any("empty field rechteinhaber" in e for e in errs(bad)))
        check("missing rights file is an error", any("not readable" in e for e in errs(os.path.join(tmp, "none.json"))))
    finally:
        build.ROOT = real_root
        shutil.rmtree(tmp, ignore_errors=True)

    print(f"\n{'FAILED: ' + ', '.join(failed) if failed else 'all checks passed'}")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
