"""Merges a KiwiDesk release's look vocabulary into schema/keys.json.

The release's own binary prints it (`kiwidesk look-schema`): the look
format, every style path with its value rule, the colour paths and
the colours that may be Automatic. This script folds that into
keys.json and keeps what only the gallery knows: tags, auto_tags,
inspired_by, the notes and every retired_style entry.

A number's range is never narrowed: KiwiDesk clamps a number on
import rather than refusing it, so the gallery widens its range to
cover the app's ends and keeps its own caps where the app has none.
An enum keeps the gallery's order, gaining and losing cases with
the app; everything else follows the app exactly. A style path or
colour the app no longer lists is dropped, and one with no
retired_style entry
is reported, since only a person can say which format retired it.

`source` names the release that last changed the vocabulary. When a
release's vocabulary merges to what keys.json already holds, the old
`source` is kept and the file is not written, so the sync opens no
pull request.

Usage: python3 scripts/schema_sync.py <keys.json> <look-schema.json>
       <tag> [report.md]
       python3 scripts/schema_sync.py --probe <stderr>
Prints nothing on success; writes the problems, one per line, to
report.md (empty when there are none). --probe exits 0 when a
KiwiDesk's stderr for `look-schema --probe` is the verb's usage
line, and 3 when that KiwiDesk predates the verb.
"""

import json
import re
import sys
from pathlib import Path

USAGE = "usage: kiwidesk look-schema"
# A new number path the app leaves open at an end takes this end.
NEW_NUMBER = (0, 200)
WRAP = 72
TAG = re.compile(r"^v?\d+\.\d+\.\d+$")


def supported(stderr):
    """Whether a KiwiDesk printed the verb's usage line: one too old
    for the verb sends it to the running app instead."""
    return USAGE in stderr


def ordered(old, new):
    """`new`'s members, those already in `old` in old's order."""
    kept = [item for item in old if item in new]
    return kept + [item for item in new if item not in kept]


def merged_rule(old, new):
    """The gallery's rule for a path the app lists as `new`."""
    if "enum" in new and old is not None and "enum" in old:
        return {"enum": ordered(old["enum"], new["enum"])}
    if "number" not in new:
        return new
    low, high = new["number"]
    if old is not None and "number" in old:
        old_low, old_high = old["number"]
        low = old_low if low is None else min(old_low, low)
        high = old_high if high is None else max(old_high, high)
    else:
        low = NEW_NUMBER[0] if low is None else low
        high = NEW_NUMBER[1] if high is None else high
    return {"number": [low, high]}


def merge(keys, schema, tag):
    """(merged keys, problems): keys.json with the app's vocabulary."""
    problems = []
    style = {}
    for path in ordered(keys["style"], schema["style"]):
        style[path] = merged_rule(keys["style"].get(path),
                                  schema["style"][path])
    retired = keys.get("retired_style", {})
    for path in keys["style"]:
        if path not in schema["style"] and path not in retired:
            problems.append(
                f"style path `{path}` is gone from KiwiDesk {tag} and "
                "has no retired_style entry")
    gone = [c for c in keys["colors"] if c not in schema["colors"]]
    for colour in gone:
        problems.append(f"colour `{colour}` is gone from KiwiDesk {tag}")
    out = {}
    for key, value in keys.items():
        out[key] = value
    out["source"] = keys.get("source")
    out["look_format"] = schema["look_format"]
    out["style"] = style
    out["colors"] = ordered(keys["colors"], schema["colors"])
    out["automatic_colors"] = ordered(keys["automatic_colors"],
                                      schema["automatic_colors"])
    if without_source(out) != without_source(keys):
        out["source"] = f"KiwiCanopy/KiwiDesk@{tag} (kiwidesk look-schema)"
    return out, problems


def without_source(keys):
    """keys.json's content with `source` left out, for comparing."""
    return {key: value for key, value in keys.items() if key != "source"}


def dump(keys):
    """keys.json's text, in the file's hand-kept layout: one rule or
    colour per line, the word lists wrapped."""
    lines = ["{"]
    items = list(keys.items())
    for index, (key, value) in enumerate(items):
        comma = "," if index < len(items) - 1 else ""
        name = json.dumps(key)
        if isinstance(value, dict):
            lines.append(f"  {name}: {{")
            rules = list(value.items())
            for at, (path, rule) in enumerate(rules):
                sep = "," if at < len(rules) - 1 else ""
                lines.append(f"    {json.dumps(path)}: {json.dumps(rule)}{sep}")
            lines.append(f"  }}{comma}")
        elif isinstance(value, list) and key in ("colors",
                                                 "automatic_colors"):
            lines.append(f"  {name}: [")
            for at, item in enumerate(value):
                sep = "," if at < len(value) - 1 else ""
                lines.append(f"    {json.dumps(item)}{sep}")
            lines.append(f"  ]{comma}")
        elif isinstance(value, list):
            lines.append(f"  {name}: [")
            lines.extend(wrapped([json.dumps(item) for item in value]))
            lines.append(f"  ]{comma}")
        else:
            lines.append(f"  {name}: {json.dumps(value)}{comma}")
    lines.append("}")
    return "\n".join(lines) + "\n"


def wrapped(words):
    """Comma-joined words, greedily filled to WRAP columns."""
    lines, line = [], "   "
    for at, word in enumerate(words):
        piece = f" {word}" + ("," if at < len(words) - 1 else "")
        if len(line) + len(piece) > WRAP and line.strip():
            lines.append(line)
            line = "   "
        line += piece
    lines.append(line)
    return lines


def main(argv):
    if len(argv) == 2 and argv[0] == "--probe":
        return 0 if supported(argv[1]) else 3
    if len(argv) not in (3, 4):
        print(__doc__.strip().split("\n\n")[-2])
        return 2
    keys_path, schema_path, tag = Path(argv[0]), Path(argv[1]), argv[2]
    if not TAG.match(tag):
        print(f"not a release tag: {tag!r}", file=sys.stderr)
        return 2
    keys = json.loads(keys_path.read_text())
    schema = json.loads(Path(schema_path).read_text())
    merged, problems = merge(keys, schema, tag)
    if merged != keys:
        keys_path.write_text(dump(merged))
    if len(argv) == 4:
        Path(argv[3]).write_text("".join(f"- {p}\n" for p in problems))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
