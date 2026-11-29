#!/usr/bin/env python3
"""Generate data.js from PDT method .md files.

data.js keeps the legacy keys `spaces` and `methods` unchanged (index.html,
sync-counts.py and check-methods.py read them). New keys are only added:
`bereiche` (the five areas), `skills` (one flat entry per method with
id, bereich, licence and download rights), `agents`, `plugins` and `playbooks`
(read from the mirrors in _sources/, see sync-sources.py) and `counts` (the one
place all numbers come from; pages use {{COUNT_*}} placeholders, see pdtlib.counts_vars).

Rights come only from gitbook-methods/rights-exceptions.json, never from the
presence of a file. Validation errors end the build with exit code 1.

It also writes search-index.js (const PDT_INDEX, see build_index) and pdt-data.json,
the public data contract for the website (schema pdt-data/1, see build_contract and
docs/datenvertrag.md). The contract carries names, categories, numbers and the list of all
methods (id, title, area) only, never descriptions, usage texts or commands.

Usage:
  build.py            write data.js, search-index.js and pdt-data.json
  build.py --check    validate and report; exit 1 on errors or if data.js is stale
  --rights PATH       rights-exceptions.json (default: the mirror _sources/rights-exceptions.json
                      written by sync-rights.py, else ../gitbook-methods/rights-exceptions.json;
                      or the environment variable PDT_RIGHTS_FILE)
"""

import os, re, sys, json, argparse, unicodedata, subprocess

import pdtlib
import pdtsources

ROOT = os.path.dirname(os.path.abspath(__file__))
GITBOOK_BASE = "https://productdesigntoolkit.gitbook.io/productdesigntoolkit-docs"

SPACES = {
    "strategy-space": {"name": "Strategy Space", "label": "WHY",  "color": "#04F5D5"},
    "problem-space":  {"name": "Problem Space",  "label": "WHAT", "color": "#FFE43F"},
    "solution-space": {"name": "Solution Space", "label": "WHAT", "color": "#FFE43F"},
    "product-space":  {"name": "Product Space",  "label": "HOW",  "color": "#00BBFA"},
    "market-space":   {"name": "Market Space",   "label": "WHEN", "color": "#F15BB5"},
}

# Area id = space key without the "-space" suffix. Order is sorting only, not a process.
# `beschreibung` is the sub heading of each space README.
BEREICHE = [
    ("strategy-space", "Strategische Grundlagen und Positionierung"),
    ("problem-space",  "Probleme und Nutzer verstehen"),
    ("solution-space", "Lösungskonzeption und Validierung"),
    ("product-space",  "Produktentwicklung und -management"),
    ("market-space",   "Markteinführung und Wachstum"),
]

DEFAULT_LICENSE = {"spdx": "CC-BY-NC-SA-4.0", "rechteinhaber": "Ralph Hutter", "quelle": None}
ID_RE = re.compile(r"^[a-z0-9]+(-[a-z0-9]+)*$")
# An rights entry whose condition names this text is CC BY-SA 3.0 (stated in the entry itself).
CC_BY_SA_3 = "Creative Commons Attribution-ShareAlike 3.0"
# Restricted methods carry no licence id (decision 2026-11-29): spdx stays empty (null),
# only rights holder and source are set.


def get_frontmatter(content):
    fm, rest = pdtlib.parse_frontmatter(content)
    return fm, rest.lstrip("\n")


def get_section(content, heading):
    """Extract content of a markdown section (## or ### heading, with or without colon)."""
    pattern = rf"(?m)^#{'{2,3}'}\s+{re.escape(heading)}:?\s*\n+([\s\S]+?)(?=\n#{'{2,}'}\s|\Z)"
    m = re.search(pattern, content, re.IGNORECASE)
    if not m:
        return ""
    text = m.group(1).strip()
    # Remove markdown bold/italic, links
    text = re.sub(r"\*\*(.+?)\*\*", r"\1", text)
    text = re.sub(r"\[(.+?)\]\(.+?\)", r"\1", text)
    text = re.sub(r"[*_]", "", text)
    # First paragraph only
    para = text.split("\n\n")[0].strip()
    # Remove list markers for single-line descriptions
    para = re.sub(r"^\d+\.\s+|^[-*]\s+", "", para, flags=re.MULTILINE)
    return para[:400]


def tag_slug(text):
    """ASCII lowercase slug with hyphens: "Synthesis & Analysis" -> "synthesis-analysis"."""
    text = unicodedata.normalize("NFKD", str(text)).encode("ascii", "ignore").decode("ascii")
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")


def derive_tags(group, extra):
    """Tags of a skill: slug of the frontmatter field `group` first, then explicit tags."""
    tags = []
    for t in [group] + list(extra):
        t = tag_slug(t)
        if t and t not in tags:
            tags.append(t)
    return tags


def get_title(content):
    m = re.search(r"^#\s+(.+)$", content, re.MULTILINE)
    return m.group(1).strip() if m else None


def gitbook_url(space_key, filename):
    slug = filename.replace(".md", "").lower()
    return f"{GITBOOK_BASE}/{space_key}/{slug}"




def slug(filename):
    """Method file name -> kebab-case id candidate (Value_Proposition_Jobs_to_be_done.md)."""
    return re.sub(r"[^a-z0-9]+", "-", filename[:-3].lower()).strip("-")


def load_rights(path, errors):
    """rights-exceptions.json without its metadata keys (those start with an underscore)."""
    try:
        with open(path, encoding="utf-8") as f:
            raw = json.load(f)
    except (OSError, ValueError) as e:
        errors.append(f"rights file not readable ({path}): {e}")
        return {}
    rights = {k: v for k, v in raw.items() if not k.startswith("_")}
    for rid, e in rights.items():
        for field in ("rechteinhaber", "quelle"):
            if not str(e.get(field, "")).strip():
                errors.append(f"rights entry {rid}: empty field {field}")
        if "status" in e and not str(e["status"]).strip():
            errors.append(f"rights entry {rid}: status is empty")
    return rights


def rights_for(skill_id, rights):
    """(lizenz, download) for a method. Only rights-exceptions.json decides, never a file."""
    e = rights.get(skill_id)
    if e is None:
        return dict(DEFAULT_LICENSE), "ja"
    spdx = "CC-BY-SA-3.0" if CC_BY_SA_3 in e.get("bedingung", "") else None
    lizenz = {"spdx": spdx, "rechteinhaber": e.get("rechteinhaber"), "quelle": e.get("quelle")}
    return lizenz, ("nein" if "status" in e else "ja")


def default_rights():
    """Environment, else the mirror inside this repo (used by the GitHub Action), else the source repo."""
    env = os.environ.get("PDT_RIGHTS_FILE")
    if env:
        return env
    mirror = os.path.join(ROOT, "_sources", "rights-exceptions.json")
    if os.path.isfile(mirror):
        return mirror
    return os.path.join(os.path.dirname(ROOT), "gitbook-methods", "rights-exceptions.json")


def collect(rights_path):
    """Read all method files. Returns (data dict, list of validation errors)."""
    errors = []
    rights = load_rights(rights_path, errors)
    bereich_ids = [key[:-len("-space")] for key, _ in BEREICHE]

    methods = {}
    skills = []
    seen_ids = {}
    used_rights = set()

    for space_key in SPACES:
        space_dir = os.path.join(ROOT, space_key)
        if not os.path.isdir(space_dir):
            errors.append(f"{space_key}: directory missing")
            continue
        bereich = space_key[:-len("-space")]
        methods[space_key] = []
        for filename in sorted(os.listdir(space_dir)):
            if not filename.endswith(".md") or filename == "README.md":
                continue
            where = f"{space_key}/{filename}"
            filepath = os.path.join(space_dir, filename)
            with open(filepath, encoding="utf-8") as f:
                raw = f.read()
            fm, content = get_frontmatter(raw)
            title = fm.get("title") or get_title(content)
            if not title:
                errors.append(f"{where}: empty title")
                continue
            desc = fm.get("description") or get_section(content, "Kurzbeschreibung")
            use  = get_section(content, "Einsatzzweck")
            skill = fm.get("skill")
            skill_file = os.path.join(ROOT, "skills", f"{skill}.md") if skill else None
            has_skill_file = bool(skill_file and os.path.isfile(skill_file))
            methods[space_key].append({
                "title":    title,
                "space":    space_key,
                "file":     filename,
                "desc":     desc,
                "use":      use,
                "gitbook":  gitbook_url(space_key, filename),
                "skill":    skill if has_skill_file else None,
            })

            # canonical id: frontmatter `skill`, otherwise the key of rights-exceptions.json
            skill_id = skill or slug(filename)
            if not skill and skill_id not in rights:
                errors.append(f"{where}: no skill field and no entry {skill_id!r} in rights-exceptions.json")
            if not ID_RE.match(skill_id):
                errors.append(f"{where}: id {skill_id!r} is not kebab-case")
            if skill_id in seen_ids:
                errors.append(f"{where}: duplicate id {skill_id!r} (also {seen_ids[skill_id]})")
            seen_ids[skill_id] = where
            if skill_id in rights:
                used_rights.add(skill_id)

            space_fm = fm.get("space")
            if space_fm not in (space_key, None, "") or bereich not in bereich_ids:
                errors.append(f"{where}: bereich/space {space_fm!r} does not match folder or the five areas")
            for field, value in (("description", desc), ("oneliner", fm.get("oneliner"))):
                if not str(value or "").strip():
                    errors.append(f"{where}: empty field {field}")

            lizenz, download = rights_for(skill_id, rights)
            tags = fm.get("tags", [])
            skills.append({
                "id":             skill_id,
                "title":          title,
                "bereich":        bereich,
                "group":          fm.get("group", ""),
                "oneliner":       fm.get("oneliner", ""),
                "description":    desc,
                "einsatz":        use,
                "gitbook":        gitbook_url(space_key, filename),
                "file":           filename,
                "tags":           derive_tags(fm.get("group", ""), tags if isinstance(tags, list) else [tags]),
                "lizenz":         lizenz,
                "download":       download,
                "zugang":         "explorer",
                "hat_skill_datei": has_skill_file,
            })
        print(f"{SPACES[space_key]['name']}: {len(methods[space_key])} methods")

    for rid in sorted(set(rights) - used_rights):
        errors.append(f"rights-exceptions.json: id {rid!r} matches no method")

    bereiche = [
        {"id": key[:-len("-space")], "name": SPACES[key]["name"], "frage": SPACES[key]["label"],
         "reihenfolge": n, "beschreibung": text}
        for n, (key, text) in enumerate(BEREICHE, 1)
    ]
    # plugin and agents, read from the mirror _sources/plugin/ (sync-sources.py)
    sources = os.path.join(ROOT, "_sources")
    bereich_ids_ = [b["id"] for b in bereiche]
    skill_ids = [s["id"] for s in skills]
    extra = pdtsources.extra_commands(sources, skill_ids, bereich_ids_)
    agents, e1, w1 = pdtsources.read_agents(sources, bereich_ids_, skill_ids, extra, "pdt", pdtsources.DEFAULT_LICENSE)
    plugin, e2, w2 = pdtsources.read_plugin(sources, bereich_ids_, skills, [a["id"] for a in agents])
    plugins = [plugin] if plugin else []
    playbooks, e3, w3 = pdtsources.read_playbooks(sources, bereich_ids_, skills, [p["id"] for p in plugins])
    errors += e1 + e2 + e3
    for w in w1 + w2 + w3:
        print(f"warning: {w}")
    print(f"Agents: {len(agents)}, plugins: {len(plugins)}, playbooks: {len(playbooks)}")

    data = {"spaces": SPACES, "methods": methods, "bereiche": bereiche, "skills": skills,
            "agents": agents, "plugins": plugins, "playbooks": playbooks}
    if not errors:
        data["counts"] = compute_counts(data)
    return data, errors


def compute_counts(data):
    """The single source of all numbers shown on pages and in READMEs.

    methoden: methods in the library (85). skills: methods that ship as plugin skills
    (download ja, 80). Pages use {{COUNT_*}} placeholders filled from this block.
    """
    skills, agents = data["skills"], data["agents"]
    shipped = set(data["plugins"][0]["skills"]) if data["plugins"] else set()
    je = {}
    for b in data["bereiche"]:
        mine = [s for s in skills if s["bereich"] == b["id"]]
        je[b["id"]] = {"methoden": len(mine), "skills": sum(1 for s in mine if s["id"] in shipped)}
    return {
        "methoden": len(skills),
        "skills": len(shipped),
        "agents": len(agents),
        "bereichs_agents": sum(1 for a in agents if a["rolle"] == "bereichs-agent"),
        "spezialisten": sum(1 for a in agents if a["rolle"] == "spezialist"),
        "plugins": len(data["plugins"]),
        "playbooks": len(data["playbooks"]),
        "bereiche": len(data["bereiche"]),
        "hilfs_skills": len(data["plugins"][0]["hilfs_skills"]) if data["plugins"] else 0,
        "je_bereich": je,
    }


TYP_DIR = {"skill": "skills", "agent": "agents", "plugin": "plugins", "playbook": "playbooks"}


def build_index(data):
    """Flat search index over skills, agents, plugins and playbooks.

    Fields: id, typ, titel, bereich (one area or null), bereiche (list), einzeiler,
    beschreibung, tags, pfad. pfad is the planned directory page (B2), relative to the
    site root: directory/<typ>s/<id>/. Written as a script (search-index.js), not JSON,
    because index.html also runs from file:// where fetch cannot read neighbouring files.
    """
    def path(typ, i):
        return f"directory/{TYP_DIR[typ]}/{i}/"

    def first_sentence(text):
        text = " ".join(str(text or "").split())
        m = re.match(r"(.+?[.!?])(\s|$)", text)
        return m.group(1) if m else text

    c = data["counts"]
    idx = []
    for s in data["skills"]:
        idx.append({"id": s["id"], "typ": "skill", "titel": s["title"], "bereich": s["bereich"],
                    "bereiche": [s["bereich"]], "einzeiler": s["oneliner"], "beschreibung": s["description"],
                    "tags": s["tags"], "pfad": path("skill", s["id"])})
    for a in data["agents"]:
        titel = a["name"] if a["rolle"] == "bereichs-agent" else f"Spezialist {a['name']}"
        idx.append({"id": a["id"], "typ": "agent", "titel": titel, "bereich": a["bereich"],
                    "bereiche": [a["bereich"]] if a["bereich"] else [], "einzeiler": a["einzeiler"],
                    "beschreibung": a["einzeiler"], "tags": [a["rolle"]], "pfad": path("agent", a["id"])})
    for p in data["plugins"]:
        einzeiler = (f"{c['skills']} Methoden als Befehle, {c['bereichs_agents']} Bereichs-Agents "
                     f"und {c['spezialisten']} Spezialisten f\u00fcr Claude Code")
        idx.append({"id": p["id"], "typ": "plugin", "titel": p["name"], "bereich": None, "bereiche": [],
                    "einzeiler": einzeiler, "beschreibung": einzeiler, "tags": [], "pfad": path("plugin", p["id"])})
    for pb in data["playbooks"]:
        idx.append({"id": pb["id"], "typ": "playbook", "titel": pb["name"], "bereich": None,
                    "bereiche": pb["bereiche"], "einzeiler": first_sentence(pb["description"]),
                    "beschreibung": pb["description"], "tags": pb["tags"], "pfad": path("playbook", pb["id"])})
    return idx


def render_index(index):
    return ("// Auto-generated by build.py \u2013 do not edit manually\n"
            f"const PDT_INDEX = {json.dumps(index, ensure_ascii=False, indent=1)};\n")


CONTRACT_SCHEMA = "pdt-data/1"
# Generated outputs never count as source changes when the contract looks for its commit.
GENERATED_PATHSPEC = [":(exclude)data.js", ":(exclude)search-index.js", ":(exclude)pdt-data.json",
                      ":(exclude)*.html", ":(exclude)hwz"]


def source_stand():
    """(commit sha, commit date) of the last commit that changed a source file.

    Generated files are excluded, so committing build output does not change the stand and the
    build stays deterministic. Falls back to ('unbekannt', 'unbekannt') without git history.
    """
    try:
        out = subprocess.run(["git", "log", "-1", "--format=%H %cs", "--", ".", *GENERATED_PATHSPEC],
                             cwd=ROOT, capture_output=True, text=True, check=True).stdout.split()
        if len(out) == 2:
            return out[0], out[1]
    except (OSError, subprocess.CalledProcessError):
        pass
    return "unbekannt", "unbekannt"


def build_contract(data):
    """Public data layer pdt-data.json (schema pdt-data/1): names, categories, numbers only.

    Counts come from data["counts"]. No description, usage, installation, licence or status text
    ever enters this dict; pdt-data.schema.json (additionalProperties false) and
    tests/test-contract.py enforce that.
    """
    c = data["counts"]
    sha, date = source_stand()
    return {
        "schema": CONTRACT_SCHEMA,
        "stand": {"explorer_commit": sha, "erzeugt": date},
        "counts": {
            "methoden": c["methoden"], "bereiche": c["bereiche"], "agents": c["agents"],
            "playbooks": c["playbooks"], "plugins": c["plugins"],
            "je_bereich": {b: v["methoden"] for b, v in c["je_bereich"].items()},
        },
        "bereiche": [{k: b[k] for k in ("id", "name", "frage", "reihenfolge", "beschreibung")}
                     for b in data["bereiche"]],
        "skills": [{"id": k["id"], "titel": k["title"], "bereich": k["bereich"]} for k in data["skills"]],
        "agents": [{"id": a["id"], "name": a["name"], "rolle": a["rolle"]} for a in data["agents"]],
        "playbooks": [{"id": p["id"], "name": p["name"], "bereiche": list(p["bereiche"]),
                       "dauer_tage": p["dauer"]["tage"]} for p in data["playbooks"]],
        "plugins": [{"id": p["id"], "name": p["name"], "version": p["version"],
                     "agents": len(p["agents"]), "skills": len(p["skills"])} for p in data["plugins"]],
    }


def render_contract(contract):
    return json.dumps(contract, ensure_ascii=False, indent=2) + "\n"


def contract_matches(current_text, expected):
    """True if the file equals the expectation. Only `stand` may differ (it names the commit that
    contains the file itself, which a check on a not yet committed tree cannot know); its shape is
    still checked."""
    try:
        cur = json.loads(current_text)
    except ValueError:
        return False
    st = cur.get("stand")
    if not isinstance(st, dict) or set(st) != {"explorer_commit", "erzeugt"}:
        return False
    cur["stand"] = expected["stand"]
    return cur == expected


def render(data):
    return ("// Auto-generated by build.py \u2013 do not edit manually\n"
            f"const PDT_DATA = {json.dumps(data, ensure_ascii=False, indent=2)};\n")


def build(rights_path, check=False):
    data, errors = collect(rights_path)
    if errors:
        print(f"\n{len(errors)} validation error(s):", file=sys.stderr)
        for e in errors:
            print(f"  - {e}", file=sys.stderr)
        return 1
    total = len(data["skills"])
    nein = sum(1 for s in data["skills"] if s["download"] == "nein")
    contract = build_contract(data)
    outputs = {"data.js": render(data), "search-index.js": render_index(build_index(data)),
               "pdt-data.json": render_contract(contract)}
    if check:
        print(f"\n{total} methods, {nein} with download nein, {len({s['id'] for s in data['skills']})} unique ids, "
              f"{len(build_index(data))} index entries")
        stale = []
        for name, out in outputs.items():
            target = os.path.join(ROOT, name)
            current = open(target, encoding="utf-8").read() if os.path.isfile(target) else ""
            if name == "pdt-data.json":
                if not contract_matches(current, contract):
                    stale.append(name)
            elif current != out:
                stale.append(name)
        if stale:
            print(f"{', '.join(stale)} stale, run build.py", file=sys.stderr)
            return 1
        print("data.js, search-index.js and pdt-data.json are current")
        return 0
    for name, out in outputs.items():
        with open(os.path.join(ROOT, name), "w", encoding="utf-8") as f:
            f.write(out)
    print(f"\n\u2713 data.js, search-index.js and pdt-data.json written \u2014 {total} methods total, {nein} with download nein, "
          f"{len(build_index(data))} index entries")
    return 0


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--check", action="store_true", help="validate and compare, write nothing")
    ap.add_argument("--rights", default=default_rights())
    args = ap.parse_args()
    sys.exit(build(args.rights, check=args.check))
