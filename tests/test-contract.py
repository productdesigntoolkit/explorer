#!/usr/bin/env python3
"""Tests for pdt-data.json (public data contract, schema pdt-data/1). Standard library only.

Checks the file against pdt-data.schema.json with a small validator that implements exactly the
keywords the schema uses, then checks the content (85 methods, 5 areas, per-area numbers,
numbers equal to counts in data.js, forbidden keys and values) and runs negative cases on
temporary copies: each of them must fail.

Usage: python3 tests/test-contract.py
"""

import copy, json, os, re, sys, tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
import pdtlib  # noqa: E402

EXPECTED_JE_BEREICH = {"strategy": 18, "problem": 17, "solution": 14, "product": 15, "market": 21}
# Keys that must not appear anywhere in the contract (the explorer keeps them in data.js).
FORBIDDEN_KEYS = {"description", "einsatz", "installation", "lizenz", "status", "gitbook",
                  "oneliner", "einzeiler", "ablauf", "url", "homepage", "repository", "download",
                  "zugang", "tags"}
# `beschreibung` is allowed only inside `bereiche` (one line per area).
BESCHREIBUNG_ALLOWED_IN = "bereiche"


# ---------- minimal JSON Schema validator (only the keywords pdt-data.schema.json uses) ----------

def _is_type(v, t):
    if t == "object":
        return isinstance(v, dict)
    if t == "array":
        return isinstance(v, list)
    if t == "string":
        return isinstance(v, str)
    if t == "integer":
        return isinstance(v, int) and not isinstance(v, bool)
    raise ValueError(f"validator does not support type {t!r}")


SUPPORTED = {"$schema", "$id", "title", "description", "$defs", "$ref", "type", "const", "enum",
             "required", "properties", "additionalProperties", "items", "minItems", "maxItems",
             "uniqueItems", "minLength", "minimum", "pattern"}


def validate(value, schema, root, path="$"):
    """Return a list of error strings (empty if valid)."""
    unknown = set(schema) - SUPPORTED
    if unknown:
        raise ValueError(f"schema uses keywords this validator does not implement: {sorted(unknown)}")
    if "$ref" in schema:
        node = root
        for part in schema["$ref"].lstrip("#/").split("/"):
            node = node[part]
        return validate(value, node, root, path)
    errs = []
    if "type" in schema and not _is_type(value, schema["type"]):
        return [f"{path}: expected {schema['type']}, got {type(value).__name__}"]
    if "const" in schema and value != schema["const"]:
        errs.append(f"{path}: expected {schema['const']!r}, got {value!r}")
    if "enum" in schema and value not in schema["enum"]:
        errs.append(f"{path}: {value!r} not in {schema['enum']}")
    if isinstance(value, str):
        if "minLength" in schema and len(value) < schema["minLength"]:
            errs.append(f"{path}: shorter than {schema['minLength']}")
        if "pattern" in schema and not re.search(schema["pattern"], value):
            errs.append(f"{path}: {value!r} does not match {schema['pattern']}")
    if isinstance(value, int) and not isinstance(value, bool):
        if "minimum" in schema and value < schema["minimum"]:
            errs.append(f"{path}: {value} < {schema['minimum']}")
    if isinstance(value, list):
        if "minItems" in schema and len(value) < schema["minItems"]:
            errs.append(f"{path}: fewer than {schema['minItems']} items")
        if "maxItems" in schema and len(value) > schema["maxItems"]:
            errs.append(f"{path}: more than {schema['maxItems']} items")
        if schema.get("uniqueItems") and len({json.dumps(x, sort_keys=True) for x in value}) != len(value):
            errs.append(f"{path}: items not unique")
        if "items" in schema:
            for i, x in enumerate(value):
                errs += validate(x, schema["items"], root, f"{path}[{i}]")
    if isinstance(value, dict):
        for key in schema.get("required", []):
            if key not in value:
                errs.append(f"{path}: missing required key {key!r}")
        props = schema.get("properties", {})
        for key, sub in value.items():
            if key in props:
                errs += validate(sub, props[key], root, f"{path}.{key}")
            elif schema.get("additionalProperties") is False:
                errs.append(f"{path}: additional key {key!r} not allowed")
    return errs


# ---------- content checks ----------

def walk(value, path=""):
    """Yield (path, key, value) for every dict entry and (path, None, value) for strings in lists."""
    if isinstance(value, dict):
        for k, v in value.items():
            yield path, k, v
            yield from walk(v, f"{path}/{k}")
    elif isinstance(value, list):
        for v in value:
            yield from walk(v, path)


def content_errors(doc, data_counts):
    errs = []
    if len(doc["skills"]) != 85 or doc["counts"]["methoden"] != 85:
        errs.append(f"expected 85 methods, got skills={len(doc['skills'])} counts.methoden={doc['counts']['methoden']}")
    if len(doc["bereiche"]) != 5 or doc["counts"]["bereiche"] != 5:
        errs.append("expected 5 areas")
    ids = [s["id"] for s in doc["skills"]]
    if len(set(ids)) != len(ids):
        errs.append("skill ids not unique")
    if any(not s["titel"].strip() for s in doc["skills"]):
        errs.append("empty skill title")
    per = {b: sum(1 for s in doc["skills"] if s["bereich"] == b) for b in EXPECTED_JE_BEREICH}
    if per != EXPECTED_JE_BEREICH:
        errs.append(f"skills per area {per}, expected {EXPECTED_JE_BEREICH}")
    if doc["counts"]["je_bereich"] != EXPECTED_JE_BEREICH:
        errs.append(f"counts.je_bereich {doc['counts']['je_bereich']}, expected {EXPECTED_JE_BEREICH}")
    for path, key, value in walk(doc):
        if key in FORBIDDEN_KEYS:
            errs.append(f"forbidden key {key!r} at {path or '/'}")
        if key == "beschreibung" and path != f"/{BESCHREIBUNG_ALLOWED_IN}":
            errs.append(f"key 'beschreibung' outside {BESCHREIBUNG_ALLOWED_IN} at {path or '/'}")
        if isinstance(value, str) and re.search(r"https?://|claude plugin|/plugin ", value):
            errs.append(f"link or command in value at {path}/{key}: {value[:40]!r}")
    # numbers against data.js
    c = data_counts
    pairs = {"methoden": c["methoden"], "bereiche": c["bereiche"], "agents": c["agents"],
             "playbooks": c["playbooks"], "plugins": c["plugins"]}
    for k, v in pairs.items():
        if doc["counts"][k] != v:
            errs.append(f"counts.{k} = {doc['counts'][k]}, data.js has {v}")
    if doc["counts"]["je_bereich"] != {b: x["methoden"] for b, x in c["je_bereich"].items()}:
        errs.append("counts.je_bereich differs from data.js")
    for key, n in (("agents", c["agents"]), ("playbooks", c["playbooks"]), ("plugins", c["plugins"])):
        if len(doc[key]) != n:
            errs.append(f"list {key} has {len(doc[key])} entries, counts say {n}")
    return errs


def all_errors(doc, schema, data_counts):
    errs = validate(doc, schema, schema)
    if not errs:  # content checks assume the structure is right
        errs += content_errors(doc, data_counts)
    return errs


# ---------- run ----------

def main():
    schema = json.load(open(os.path.join(ROOT, "pdt-data.schema.json"), encoding="utf-8"))
    data = pdtlib.load_data_js(os.path.join(ROOT, "data.js")) if hasattr(pdtlib, "load_data_js") else None
    counts = data["counts"]
    doc = json.load(open(os.path.join(ROOT, "pdt-data.json"), encoding="utf-8"))

    failures = []
    errs = all_errors(doc, schema, counts)
    print("positive: pdt-data.json " + ("valid" if not errs else "INVALID"))
    for e in errs:
        print(f"  - {e}")
        failures.append(e)

    def mutate(label, fn):
        """Apply fn to a copy, write it to a temp file, read it back; it must produce errors."""
        bad = copy.deepcopy(doc)
        fn(bad)
        with tempfile.TemporaryDirectory() as tmp:
            p = os.path.join(tmp, "pdt-data.json")
            json.dump(bad, open(p, "w", encoding="utf-8"), ensure_ascii=False)
            got = all_errors(json.load(open(p, encoding="utf-8")), schema, counts)
        ok = bool(got)
        print(f"negative: {label}: {'rejected' if ok else 'ACCEPTED (bad)'}" + (f" ({got[0]})" if ok else ""))
        if not ok:
            failures.append(f"negative case accepted: {label}")

    mutate("extra key einsatz in skills", lambda d: d["skills"][0].update(einsatz="x"))
    mutate("extra key description in agents", lambda d: d["agents"][0].update(description="x"))
    mutate("extra key installation in plugins", lambda d: d["plugins"][0].update(installation="x"))
    mutate("extra key lizenz in skills", lambda d: d["skills"][0].update(lizenz="CC"))
    mutate("extra key status top level", lambda d: d.update(status="intern"))
    mutate("extra key beschreibung in skills", lambda d: d["skills"][1].update(beschreibung="x"))
    mutate("extra key gitbook in playbooks", lambda d: d["playbooks"][0].update(gitbook="x"))
    mutate("extra key in stand", lambda d: d["stand"].update(url="x"))
    mutate("extra key in counts", lambda d: d["counts"].update(skills=80))
    mutate("84 skills", lambda d: d["skills"].pop())
    mutate("duplicate skill id", lambda d: d["skills"][1].update(id=d["skills"][0]["id"]))
    mutate("empty title", lambda d: d["skills"][0].update(titel=""))
    mutate("skill moved to other area", lambda d: d["skills"][0].update(bereich="market"))
    mutate("unknown area id", lambda d: d["skills"][0].update(bereich="tech"))
    mutate("bad frage", lambda d: d["bereiche"][0].update(frage="WHO"))
    mutate("bad rolle", lambda d: d["agents"][0].update(rolle="champion"))
    mutate("wrong schema version", lambda d: d.update(schema="pdt-data/2"))
    mutate("count differs from data.js", lambda d: d["counts"].update(agents=12))
    mutate("missing required key", lambda d: d.pop("plugins"))
    mutate("wrong type dauer_tage", lambda d: d["playbooks"][0].update(dauer_tage="2"))

    if failures:
        print(f"\nFAILED ({len(failures)})", file=sys.stderr)
        return 1
    print("\nall contract tests passed")
    return 0


if __name__ == "__main__":
    sys.exit(main())
