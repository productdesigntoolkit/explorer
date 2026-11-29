"""Readers for the mirrored plugin and playbook sources (_sources/).

All readers return (data, errors, warnings). Errors end the build with exit 1,
warnings are printed only. Nothing here writes. Standard library only.

Sources are mirrored by sync-sources.py, so the GitHub Action can build from
files inside this repo.
"""

import json
import os
import re

import pdtlib

ID_RE = re.compile(r"^[a-z0-9]+(-[a-z0-9]+)*$")
DEFAULT_LICENSE = {"spdx": "CC-BY-NC-SA-4.0", "rechteinhaber": "Ralph Hutter", "quelle": None}
# Orientation commands of the plugin, not methods: the start command and one per area.
WEGWEISER_EXTRA = ["start"]


def _read_json(path, errors):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError) as e:
        errors.append(f"{path}: not readable: {e}")
        return {}


def _first_sentence(text):
    """Text up to the first sentence end or spaced dash, first letter capitalised."""
    text = re.split(r"\s+—\s+|\.\s|\.$", text.strip())[0].strip()
    return text[:1].upper() + text[1:]


def extra_commands(sources, skill_ids, bereich_ids):
    """Plugin commands that are neither directory skills nor orientation commands."""
    man = _read_json(os.path.join(sources, "plugin", "manifest.json"), [])
    skip = set(skill_ids) | set(WEGWEISER_EXTRA) | set(bereich_ids)
    return sorted(c for c in man.get("commands", []) if c not in skip)


# ---------------------------------------------------------------- agents

def read_agents(sources, bereich_ids, skill_ids, extra_command_ids, plugin_id, lizenz):
    """Agents from _sources/plugin/agents/*.md.

    id = frontmatter name (must equal the file name). rolle comes from the prefix:
    space-<bereich> is a bereichs-agent, specialist-<x> is a spezialist.
    name and einzeiler are derived from the German intro sentence of the agent text;
    the frontmatter description is long and English (made for triggering), so it is
    not shown. The colour in the agent file is not part of the model.
    """
    errors, warnings = [], []
    adir = os.path.join(sources, "plugin", "agents")
    agents = []
    if not os.path.isdir(adir):
        return [], [f"{adir}: missing, run sync-sources.py"], []
    known = set(skill_ids) | set(extra_command_ids)
    for fn in sorted(os.listdir(adir)):
        if not fn.endswith(".md"):
            continue
        where = f"agents/{fn}"
        fm, body = pdtlib.read_frontmatter(os.path.join(adir, fn))
        aid = fm.get("name", "")
        if aid != fn[:-3]:
            errors.append(f"{where}: frontmatter name {aid!r} does not match the file name")
            continue
        if not str(fm.get("description", "")).strip():
            errors.append(f"{where}: empty description")
        m = re.match(r"^(space|specialist)-([a-z0-9-]+)$", aid)
        if not m:
            errors.append(f"{where}: id {aid!r} is neither space-<bereich> nor specialist-<name>")
            continue
        intro = next((l.strip() for l in body.splitlines() if l.strip().startswith("Du bist der PDT")), "")
        if not intro:
            errors.append(f"{where}: no intro line starting with 'Du bist der PDT'")
            continue
        entry = {"id": aid, "plugin": plugin_id}
        if m.group(1) == "space":
            bereich = m.group(2)
            if bereich not in bereich_ids:
                errors.append(f"{where}: bereich {bereich!r} is not one of the five areas")
            nm = re.search(r"PDT (\S+-Space-Agent)", intro)
            sentence = re.search(r"Du hast (.+)", intro)
            entry.update(rolle="bereichs-agent", bereich=bereich, name=nm.group(1) if nm else "")
            einzeiler = _first_sentence(sentence.group(1)) if sentence else ""
            sec = re.search(r"(?ms)^## Verfügbare Skills[^\n]*\n(.*?)(?=^## |\Z)", body)
            skills = re.findall(r"/pdt:([a-z0-9-]+)", sec.group(1)) if sec else []
            entry["skills"] = skills
            for sid in skills:
                if sid not in known:
                    errors.append(f"{where}: skill {sid!r} is unknown")
        else:
            entry.update(rolle="spezialist", bereich=None)
            nm = re.search(r'Spezialist "([^"]+)"', intro)
            entry["name"] = nm.group(1) if nm else ""
            rest = re.split(r'"\s+—\s+', intro, maxsplit=1)
            rest = rest[1] if len(rest) == 2 else ""
            rest = re.sub(r"^space-agnostisch,\s*", "", rest)
            einzeiler = _first_sentence(rest)
        if not entry["name"]:
            errors.append(f"{where}: name could not be derived from the intro line")
        if not einzeiler:
            errors.append(f"{where}: einzeiler could not be derived from the intro line")
        entry["einzeiler"] = einzeiler
        entry.update(lizenz=dict(lizenz), download="ja", zugang="explorer")
        agents.append(entry)
    ids = [a["id"] for a in agents]
    for dup in sorted({i for i in ids if ids.count(i) > 1}):
        errors.append(f"duplicate agent id {dup!r}")
    return agents, errors, warnings


# ---------------------------------------------------------------- plugin

def read_plugin(sources, bereich_ids, skills, agent_ids):
    """The plugin entry from plugin.json, marketplace.json and the manifest.

    skills: ids of the directory skills that exist as plugin commands.
    weitere_befehle: plugin commands that are neither a directory skill nor an
    orientation command (today: tech-radar). wegweiser: start plus one per area.
    Installation commands are read for the explorer; the website does not print them.
    """
    errors, warnings = [], []
    base = os.path.join(sources, "plugin")
    pj = _read_json(os.path.join(base, "plugin.json"), errors)
    mj = _read_json(os.path.join(base, "marketplace.json"), errors)
    man = _read_json(os.path.join(base, "manifest.json"), errors)
    if errors:
        return None, errors, warnings
    pid = pj.get("name", "")
    if not ID_RE.match(pid):
        errors.append(f"plugin.json: name {pid!r} is not a valid id")
    for field in ("version", "description", "homepage", "repository", "license"):
        if not str(pj.get(field, "")).strip():
            errors.append(f"plugin.json: empty field {field}")
    by_id = {s["id"]: s for s in skills}
    wegweiser = WEGWEISER_EXTRA + list(bereich_ids)
    commands = man.get("commands", [])
    plugin_skills = sorted(c for c in commands if c in by_id)
    weitere = sorted(c for c in commands if c not in by_id and c not in wegweiser)
    for c in plugin_skills:
        if by_id[c]["download"] == "nein":
            errors.append(f"plugin ships {c!r}, but the rights file forbids it (download nein)")
    missing_wegweiser = [w for w in wegweiser if w not in commands]
    if missing_wegweiser:
        warnings.append(f"plugin has no orientation command for: {', '.join(missing_wegweiser)}")
    entries = [p for p in mj.get("plugins", []) if p.get("name") == pid]
    if not entries:
        errors.append(f"marketplace.json: no plugin entry {pid!r}")
    marketplace = mj.get("name", "")
    author = (pj.get("author") or {}).get("name", "")
    name = pj.get("description", "").split(":")[0].strip() or pid
    plugin = {
        "id": pid, "name": name, "version": pj.get("version", ""), "description": pj.get("description", ""),
        "homepage": pj.get("homepage", ""), "repository": pj.get("repository", ""),
        "skills": plugin_skills, "agents": list(agent_ids),
        "weitere_befehle": weitere, "wegweiser": [w for w in wegweiser if w in commands],
        "hilfs_skills": man.get("skills", []),
        "installation": {"marketplace": marketplace, "installieren": f"claude plugin install {pid}@{marketplace}"},
        "lizenz": {"spdx": pj.get("license") or None, "rechteinhaber": author, "quelle": None},
        "download": "ja", "zugang": "explorer",
        "quelle_stand": {"repo": man.get("repo"), "ref": man.get("ref"), "commit": man.get("commit")},
    }
    return plugin, errors, warnings


# ---------------------------------------------------------------- playbooks

# Ids that appear in playbooks but are no directory skill: the Strategyzer Value Proposition
# Canvas as a whole (the library holds its parts, customer profile and value map, as separate
# methods). Decision B0 2026-11-29: this stays a warning, shown as description only.
COMPOSITE_ALIASES = {"value-proposition-canvas"}


def _readme_description(path):
    """First paragraph under '## Beschreibung' of a playbook README."""
    try:
        with open(path, encoding="utf-8") as f:
            text = f.read()
    except OSError:
        return ""
    m = re.search(r"(?ms)^## Beschreibung\s*\n+(.+?)(?=\n\s*\n|\Z)", text)
    return " ".join(m.group(1).split()) if m else ""


def _skill_ref(sid, minuten, by_id, where, errors, warnings, tag=None, notiz=None):
    ref = {"id": sid, "minuten": minuten}
    if tag is not None:
        ref["tag"] = tag
    if notiz:
        ref["notiz"] = notiz
    if sid in by_id:
        ref["nur_beschreibung"] = by_id[sid]["download"] == "nein"
    elif sid in COMPOSITE_ALIASES:
        ref["nur_beschreibung"] = True
        ref["skill_bekannt"] = False
        warnings.append(f"{where}: {sid!r} is no directory skill (Strategyzer composite), shown as description only")
    else:
        errors.append(f"{where}: unknown skill id {sid!r}")
        ref["nur_beschreibung"] = False
    return ref


def _finish(pb, where, bereich_ids, errors):
    for field in ("id", "name", "description", "sprache"):
        if not str(pb.get(field) or "").strip():
            errors.append(f"{where}: empty field {field}")
    if not ID_RE.match(pb.get("id") or ""):
        errors.append(f"{where}: id {pb.get('id')!r} is not kebab-case")
    for b in pb["bereiche"]:
        if b not in bereich_ids:
            errors.append(f"{where}: bereich {b!r} is not one of the five areas")
    if not pb["skills"] or pb["dauer"]["tage"] < 1:
        errors.append(f"{where}: no skills or no days")
    # unique skills with summed minutes, in order of first appearance
    agg = {}
    for day in pb["ablauf"]:
        for r in day["skills"]:
            a = agg.setdefault(r["id"], {k: v for k, v in r.items() if k not in ("tag", "notiz", "minuten")})
            a["minuten"] = a.get("minuten", 0) + (r["minuten"] or 0)
    pb["skills"] = list(agg.values())


def read_playbooks(sources, bereich_ids, skills, plugin_ids):
    """Playbooks: the generated playbook(s) under playbooks/<id>/_meta.yaml and the presets.

    All of them are playbooks in the directory (decision 2026-11-29). Duration is derived
    from the data (days of the schedule, sum of minutes) and compared with the stated value;
    a deviation is an error. Skills that are Strategyzer methods (download nein) or the
    composite Value Proposition Canvas are flagged nur_beschreibung.
    """
    errors, warnings = [], []
    base = os.path.join(sources, "playbooks")
    if not os.path.isdir(base):
        return [], [f"{base}: missing, run sync-sources.py"], []
    by_id = {s["id"]: s for s in skills}
    try:
        index = {e["id"]: e for e in pdtlib.load_yaml(os.path.join(base, "playbooks.yaml")).get("playbooks", [])}
    except Exception as e:
        return [], [f"playbooks.yaml: not readable: {e}"], []
    plugins = list(plugin_ids)
    out = []

    for d in sorted(os.listdir(base)):
        meta_path = os.path.join(base, d, "_meta.yaml")
        if d == "presets" or not os.path.isfile(meta_path):
            continue
        where = f"playbook {d}"
        try:
            meta = pdtlib.load_yaml(meta_path)
        except Exception as e:
            errors.append(f"{where}: _meta.yaml not readable: {e}")
            continue
        if meta.get("id") != d:
            errors.append(f"{where}: id {meta.get('id')!r} does not match the folder")
        idx = index.get(d)
        if idx is None:
            warnings.append(f"{where}: not listed in playbooks.yaml")
            idx = {}
        tpl = sorted(meta.get("templates", []), key=lambda t: (t.get("day", 0), t.get("sequence", 0)))
        days = {}
        for t in tpl:
            days.setdefault(int(t["day"]), []).append(
                _skill_ref(t["id"], t.get("duration_minutes"), by_id, f"{where}, template", errors, warnings, tag=int(t["day"])))
        ablauf = [{"tag": n, "titel": None, "fokus": None,
                   "minuten": sum(r["minuten"] or 0 for r in refs), "skills": refs} for n, refs in sorted(days.items())]
        tage = max(days) if days else 0
        minuten = sum(day["minuten"] for day in ablauf)
        dur = meta.get("duration", {})
        for label, stated, derived in (("duration.days", dur.get("days"), tage),
                                       ("duration.minutes_total", dur.get("minutes_total"), minuten),
                                       ("playbooks.yaml days", idx.get("days", tage), tage),
                                       ("playbooks.yaml templates_count", idx.get("templates_count", len(tpl)), len(tpl))):
            if stated != derived:
                errors.append(f"{where}: {label} says {stated}, the data gives {derived}")
        audience = idx.get("audience") or ([meta["audience"]] if meta.get("audience") else [])
        pb = {
            "id": meta.get("id"), "name": meta.get("name"),
            "description": _readme_description(os.path.join(base, d, "README.md")),
            "herkunft": "generiert",
            "dauer": {"tage": tage, "minuten": minuten, "stunden": round(minuten / 60, 2)},
            "zielgruppe": audience, "sprache": meta.get("language"),
            "bereiche": (meta.get("scope") or {}).get("spaces", []),
            "plugins": plugins, "skills": [], "ablauf": ablauf, "kontext": None,
            "tags": idx.get("tags") or meta.get("tags", []),
            "lizenz": dict(DEFAULT_LICENSE), "download": "ja", "zugang": "explorer",
        }
        pb["skills"] = [r for day in ablauf for r in day["skills"]]
        _finish(pb, where, bereich_ids, errors)
        out.append(pb)

    pdir = os.path.join(base, "presets")
    for fn in sorted(os.listdir(pdir)) if os.path.isdir(pdir) else []:
        if not fn.endswith(".yaml"):
            continue
        where = f"preset {fn[:-5]}"
        try:
            pre = pdtlib.load_yaml(os.path.join(pdir, fn))
        except Exception as e:
            errors.append(f"{where}: not readable: {e}")
            continue
        if pre.get("id") != fn[:-5]:
            errors.append(f"{where}: id {pre.get('id')!r} does not match the file name")
        structure = pre.get("structure", {})
        ablauf = []
        for key in sorted(structure, key=lambda k: int(re.sub(r"\D", "", k) or 0)):
            if not re.fullmatch(r"day_\d+", key):
                continue
            n = int(key.split("_")[1])
            day = structure[key]
            refs = [_skill_ref(t["id"], t.get("duration"), by_id, f"{where}, {key}", errors, warnings,
                               tag=n, notiz=t.get("note")) for t in day.get("templates", [])]
            total = sum(r["minuten"] or 0 for r in refs)
            if day.get("total_minutes") not in (None, total):
                errors.append(f"{where}, {key}: total_minutes says {day.get('total_minutes')}, the data gives {total}")
            ablauf.append({"tag": n, "titel": day.get("title"), "fokus": day.get("focus"), "minuten": total, "skills": refs})
        tage = len(ablauf)
        minuten = sum(d_["minuten"] for d_ in ablauf)
        stated = (pre.get("defaults") or {}).get("days")
        if stated != tage:
            errors.append(f"{where}: defaults.days says {stated}, the schedule has {tage} days")
        pb = {
            "id": pre.get("id"), "name": pre.get("name"), "description": pre.get("description"),
            "herkunft": "preset",
            "dauer": {"tage": tage, "minuten": minuten, "stunden": round(minuten / 60, 2)},
            "zielgruppe": (pre.get("defaults") or {}).get("audience", []),
            "sprache": (pre.get("defaults") or {}).get("language"),
            "bereiche": (pre.get("scope") or {}).get("spaces", []),
            "plugins": plugins, "skills": [r for d_ in ablauf for r in d_["skills"]], "ablauf": ablauf,
            "kontext": None, "tags": pre.get("tags", []),
            "lizenz": dict(DEFAULT_LICENSE), "download": "ja", "zugang": "explorer",
        }
        _finish(pb, where, bereich_ids, errors)
        out.append(pb)

    ids = [p["id"] for p in out]
    for dup in sorted({i for i in ids if ids.count(i) > 1}):
        errors.append(f"duplicate playbook id {dup!r}")
    for gone in sorted(set(index) - {p["id"] for p in out if p["herkunft"] == "generiert"}):
        errors.append(f"playbooks.yaml lists {gone!r} but there is no playbook folder")
    return out, errors, warnings
