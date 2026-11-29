"""Shared helpers for the PDT explorer scripts. Standard library only.

Three things live here, previously copied into every script:

- frontmatter parsing for method, skill and command files
- reading data.js back into a dict (the build writes it as a script, not JSON)
- a small YAML subset parser (PyYAML is not installed and must not be required)

Import with `import pdtlib`; the scripts sit next to this file.
"""

import json
import re

DATA_JS_PREFIX = "const PDT_DATA = "


# ---------- frontmatter ----------

def _unquote(v):
    """Strip surrounding whitespace and double quotes, as the old parsers did."""
    return v.strip().strip('"')


def _inline_list(v):
    """'[a, "b c"]' -> ['a', 'b c']. Quotes (single or double) are removed."""
    inner = v.strip()[1:-1]
    return [_unquote_any(x) for x in _split_top(inner, ",") if x.strip()]


def _unquote_any(v):
    v = v.strip()
    if len(v) >= 2 and v[0] == v[-1] and v[0] in "\"'":
        return v[1:-1]
    return v


def parse_frontmatter(text, strip_quotes=True):
    """Return (frontmatter dict, rest of the text after the closing '---').

    Scalars stay plain strings (surrounding double quotes removed unless
    strip_quotes is False), exactly like the former per-script parsers.
    New: a key without value followed by indented '- item' lines, or an inline
    '[a, b]', becomes a list; '|' and '>' block scalars are collected as text.
    Indented lines never become keys of their own.
    The rest is returned unstripped; callers that want it left-trimmed call
    .lstrip("\\n") themselves, as before.
    """
    if not text.startswith("---"):
        return {}, text
    end = text.find("\n---", 3)
    if end == -1:
        return {}, text
    fm = {}
    lines = text[4:end].splitlines()
    i = 0
    while i < len(lines):
        line = lines[i]
        i += 1
        if ":" not in line or line.startswith((" ", "\t")):
            continue
        k, v = line.split(":", 1)
        k = k.strip()
        v = v.strip()
        # indented continuation belonging to this key
        block = []
        while i < len(lines) and (lines[i].startswith((" ", "\t")) or not lines[i].strip()):
            block.append(lines[i])
            i += 1
        while block and not block[-1].strip():
            block.pop()
        if v in ("|", "|-", ">", ">-"):
            body = [b.strip() for b in block]
            fm[k] = ("\n" if v.startswith("|") else " ").join(body).strip()
        elif v == "" and block and all(b.strip().startswith("- ") or not b.strip() for b in block):
            fm[k] = [_unquote_any(b.strip()[2:]) for b in block if b.strip()]
        elif v.startswith("[") and v.endswith("]"):
            fm[k] = _inline_list(v)
        else:
            fm[k] = _unquote(v) if strip_quotes else v
    return fm, text[end + 4:]


def read_frontmatter(path, strip_quotes=True):
    """Like parse_frontmatter, for a file path."""
    with open(path, encoding="utf-8") as f:
        return parse_frontmatter(f.read(), strip_quotes=strip_quotes)


# ---------- data.js ----------

def load_data_js(path):
    """Read data.js back into the PDT_DATA dict (the file is a JS assignment)."""
    with open(path, encoding="utf-8") as f:
        src = f.read()
    return json.loads(src.split(DATA_JS_PREFIX, 1)[1].rstrip().rstrip(";\n").rstrip(";"))


# ---------- YAML subset ----------

class YamlError(ValueError):
    pass


def _split_top(s, sep):
    """Split on sep outside quotes and brackets."""
    out, depth, quote, cur = [], 0, None, []
    for ch in s:
        if quote:
            cur.append(ch)
            if ch == quote:
                quote = None
        elif ch in "\"'":
            quote = ch
            cur.append(ch)
        elif ch in "[{":
            depth += 1
            cur.append(ch)
        elif ch in "]}":
            depth -= 1
            cur.append(ch)
        elif ch == sep and depth == 0:
            out.append("".join(cur))
            cur = []
        else:
            cur.append(ch)
    out.append("".join(cur))
    return out


def _strip_comment(s):
    """Remove a trailing '# comment' that is outside quotes."""
    quote = None
    for n, ch in enumerate(s):
        if quote:
            if ch == quote:
                quote = None
        elif ch in "\"'":
            quote = ch
        elif ch == "#" and (n == 0 or s[n - 1] in " \t"):
            return s[:n].rstrip()
    return s.rstrip()


def _scalar(v):
    v = v.strip()
    if v == "":
        return None
    if v[0] in "\"'" and len(v) >= 2 and v[-1] == v[0]:
        return v[1:-1]
    if v.startswith("[") and v.endswith("]"):
        return [_scalar(x) for x in _split_top(v[1:-1], ",") if x.strip()]
    if v.startswith("{") and v.endswith("}"):
        d = {}
        for part in _split_top(v[1:-1], ","):
            if not part.strip():
                continue
            k, val = _split_key(part)
            d[k] = _scalar(val)
        return d
    low = v.lower()
    if low in ("true", "yes"):
        return True
    if low in ("false", "no"):
        return False
    if low in ("null", "~"):
        return None
    if re.fullmatch(r"-?\d+", v):
        return int(v)
    if re.fullmatch(r"-?\d+\.\d+", v):
        return float(v)
    return v


def _split_key(s):
    """Split 'key: value' at the first ':' outside quotes that is followed by space or end."""
    quote = None
    for n, ch in enumerate(s):
        if quote:
            if ch == quote:
                quote = None
        elif ch in "\"'":
            quote = ch
        elif ch == ":" and (n + 1 == len(s) or s[n + 1] in " \t"):
            key = s[:n].strip()
            if len(key) >= 2 and key[0] == key[-1] and key[0] in "\"'":
                key = key[1:-1]
            return key, s[n + 1:].strip()
    raise YamlError(f"no 'key: value' in line: {s!r}")


def parse_yaml(text):
    """Parse a small YAML subset: maps, lists, list of maps, inline [..] and {..},
    quoted and plain scalars, '|' and '>' block scalars, comments.
    Anchors, tags, multi-document files and multi-line flow collections are not supported.
    """
    raw = text.splitlines()
    lines = []  # (indent, content, original index)
    for n, line in enumerate(raw):
        if line.lstrip().startswith("#") or not line.strip():
            continue
        if line.strip() == "---":
            continue
        indent = len(line) - len(line.lstrip(" "))
        lines.append((indent, line.strip(), n))
    pos = [0]

    def block_scalar(parent_indent, style):
        """Collect lines more indented than parent_indent (from the raw text)."""
        start_raw = lines[pos[0] - 1][2] + 1
        body = []
        end_raw = start_raw
        for n in range(start_raw, len(raw)):
            ln = raw[n]
            if ln.strip() and (len(ln) - len(ln.lstrip(" "))) <= parent_indent:
                break
            body.append(ln.strip())
            end_raw = n + 1
        # advance pos past consumed raw lines
        while pos[0] < len(lines) and lines[pos[0]][2] < end_raw:
            pos[0] += 1
        while body and not body[-1]:
            body.pop()
        return ("\n" if style.startswith("|") else " ").join(body)

    def parse_block(indent):
        if pos[0] >= len(lines):
            return None
        ind, content, _ = lines[pos[0]]
        if content.startswith("- ") or content == "-":
            return parse_list(ind)
        return parse_map(ind)

    def parse_value(rest, indent):
        """rest is the text after 'key:' or '- '; nested block follows on next lines."""
        rest = _strip_comment(rest)
        if rest in ("|", "|-", ">", ">-"):
            return block_scalar(indent, rest)
        if rest == "":
            if pos[0] < len(lines) and (lines[pos[0]][0] > indent or
                                        (lines[pos[0]][0] == indent and
                                         lines[pos[0]][1].startswith("- "))):
                return parse_block(lines[pos[0]][0])
            return None
        return _scalar(rest)

    def parse_map(indent):
        d = {}
        while pos[0] < len(lines):
            ind, content, _ = lines[pos[0]]
            if ind < indent:
                break
            if ind > indent:
                raise YamlError(f"unexpected indent at line {lines[pos[0]][2] + 1}")
            if content.startswith("- "):
                break
            k, rest = _split_key(content)
            pos[0] += 1
            if k in d:
                raise YamlError(f"duplicate key {k!r} at line {lines[pos[0] - 1][2] + 1}")
            d[k] = parse_value(rest, indent)
        return d

    def parse_list(indent):
        out = []
        while pos[0] < len(lines):
            ind, content, _ = lines[pos[0]]
            if ind < indent or not (content.startswith("- ") or content == "-"):
                break
            if ind > indent:
                raise YamlError(f"unexpected indent at line {lines[pos[0]][2] + 1}")
            item = content[1:].strip()
            if item == "":
                pos[0] += 1
                out.append(parse_value("", indent))
                continue
            # '- key: value' starts a map whose further keys are indented by 2 more
            is_map = False
            try:
                _split_key(_strip_comment(item))
                is_map = not (item.startswith("[") or item.startswith("{")
                              or (item[0] in "\"'" and item[-1] == item[0]))
            except YamlError:
                pass
            if is_map:
                # rewrite the current line as the first key of a nested map
                child_indent = ind + (len(content) - len(item))
                lines[pos[0]] = (child_indent, item, lines[pos[0]][2])
                out.append(parse_map(child_indent))
            else:
                pos[0] += 1
                out.append(parse_value(item, indent))
        return out

    result = parse_block(0) if lines else None
    if pos[0] < len(lines):
        raise YamlError(f"could not parse line {lines[pos[0]][2] + 1}: {lines[pos[0]][1]!r}")
    return result


def load_yaml(path):
    with open(path, encoding="utf-8") as f:
        return parse_yaml(f.read())


def counts_vars(counts):
    """Placeholder values for pages: {"COUNT_METHODEN": "85", ...} from the `counts` block of data.js.

    COUNT_<BEREICH>_METHODEN and COUNT_<BEREICH>_SKILLS exist for each bereich id.
    """
    out = {f"COUNT_{k.upper()}": str(v) for k, v in counts.items() if not isinstance(v, dict)}
    for bid, c in counts.get("je_bereich", {}).items():
        for k, v in c.items():
            out[f"COUNT_{bid.upper()}_{k.upper()}"] = str(v)
    return out
