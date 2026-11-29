#!/usr/bin/env python3
"""Mirror plugin and playbook sources from their repos (branch main) into the explorer.

The GitHub Action builds from files inside this repo only. Agents, plugin and
playbooks live in other repos, so build.py reads mirror copies under _sources/,
like the method texts. This script only READS the other repos (GitHub API via
the gh CLI, ref main, so no local checkout or branch matters) and writes only
into _sources/ of this repo.

  _sources/plugin/    plugin.json, marketplace.json, agents/*.md, manifest.json
                      (manifest: repo, commit, names of commands/ and skills/)
  _sources/playbooks/ playbooks.yaml, <id>/_meta.yaml and README.md, presets/*.yaml, manifest.json

Usage:
  sync-sources.py            mirror
  sync-sources.py --check    write nothing; exit 1 if a mirror is missing or stale

Requires the gh CLI with read access to both repos. Standard library only.
"""

import argparse
import json
import os
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "_sources")
ORG = "productdesigntoolkit"
PLUGIN_REPO = f"{ORG}/pdt-claude-plugin"
PLAYBOOK_REPO = f"{ORG}/pdt-playbook-generator"
REF = "main"


def gh(args, raw=False):
    cmd = ["gh", "api"] + (["-H", "Accept: application/vnd.github.raw"] if raw else []) + args
    r = subprocess.run(cmd, capture_output=True)
    if r.returncode != 0:
        raise RuntimeError(f"gh {' '.join(args)}: {r.stderr.decode('utf-8', 'replace').strip()}")
    return r.stdout


def listing(repo, path):
    out = json.loads(gh([f"repos/{repo}/contents/{path}?ref={REF}"]).decode("utf-8"))
    return [e for e in out if e["type"] in ("file", "dir")]


def fetch(repo, path):
    return gh([f"repos/{repo}/contents/{path}?ref={REF}"], raw=True)


def commit(repo):
    return gh([f"repos/{repo}/commits/{REF}", "-q", ".sha"]).decode("utf-8").strip()


def jdump(obj):
    return (json.dumps(obj, ensure_ascii=False, indent=2) + "\n").encode("utf-8")


def plugin_files():
    files = {}
    for p in (".claude-plugin/plugin.json", ".claude-plugin/marketplace.json"):
        files["plugin/" + os.path.basename(p)] = fetch(PLUGIN_REPO, p)
    agents = [e["name"] for e in listing(PLUGIN_REPO, "agents") if e["name"].endswith(".md")]
    for name in agents:
        files["plugin/agents/" + name] = fetch(PLUGIN_REPO, "agents/" + name)
    commands = sorted(e["name"][:-3] for e in listing(PLUGIN_REPO, "commands") if e["name"].endswith(".md"))
    skills = sorted(e["name"] for e in listing(PLUGIN_REPO, "skills") if e["type"] == "dir")
    files["plugin/manifest.json"] = jdump({
        "repo": PLUGIN_REPO, "ref": REF, "commit": commit(PLUGIN_REPO),
        "commands": commands, "skills": skills})
    return files


def playbook_files():
    files = {"playbooks/playbooks.yaml": fetch(PLAYBOOK_REPO, "_data/playbooks.yaml")}
    for e in listing(PLAYBOOK_REPO, "playbooks"):
        if e["type"] == "dir":
            for fn in ("_meta.yaml", "README.md"):
                files[f"playbooks/{e['name']}/{fn}"] = fetch(PLAYBOOK_REPO, f"playbooks/{e['name']}/{fn}")
    for e in listing(PLAYBOOK_REPO, "_presets"):
        if e["name"].endswith(".yaml"):
            files["playbooks/presets/" + e["name"]] = fetch(PLAYBOOK_REPO, "_presets/" + e["name"])
    files["playbooks/manifest.json"] = jdump({"repo": PLAYBOOK_REPO, "ref": REF, "commit": commit(PLAYBOOK_REPO)})
    return files


def existing():
    found = {}
    for sub in ("plugin", "playbooks"):
        for dirpath, _, names in os.walk(os.path.join(OUT, sub)):
            for n in names:
                p = os.path.join(dirpath, n)
                with open(p, "rb") as f:
                    found[os.path.relpath(p, OUT).replace(os.sep, "/")] = f.read()
    return found


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--check", action="store_true")
    args = ap.parse_args()
    try:
        want = {**plugin_files(), **playbook_files()}
    except RuntimeError as e:
        print(str(e), file=sys.stderr)
        return 1
    have = existing()
    stale = sorted(k for k in want if have.get(k) != want[k]) + sorted(f"{k} (obsolete)" for k in set(have) - set(want))
    if not stale:
        print(f"source mirrors are current ({len(want)} files)")
        return 0
    if args.check:
        print("source mirrors differ, run sync-sources.py:", file=sys.stderr)
        for k in stale:
            print(f"  - {k}", file=sys.stderr)
        return 1
    for k in set(have) - set(want):
        os.remove(os.path.join(OUT, k))
    for k, data in want.items():
        p = os.path.join(OUT, k)
        os.makedirs(os.path.dirname(p), exist_ok=True)
        with open(p, "wb") as f:
            f.write(data)
    print(f"mirrored {len(want)} files into _sources/ ({len(stale)} changed)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
