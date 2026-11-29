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
