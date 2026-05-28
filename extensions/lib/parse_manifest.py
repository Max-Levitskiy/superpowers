#!/usr/bin/env python3
"""Parse extension manifest (extension.yml or extension.md frontmatter).

Stdlib-only. Supports the manifest subset only — not full YAML.
Outputs JSON to stdout on success; exit code 1 with stderr message on failure.

Supported YAML subset:
- Scalars: strings (with or without quotes), ints
- Lists of scalars or lists of inline objects on subsequent lines
- Nested objects up to depth 2
"""
import json
import sys
from pathlib import Path


def _strip_comment(line: str) -> str:
    in_single = in_double = False
    out = []
    for ch in line:
        if ch == "'" and not in_double:
            in_single = not in_single
        elif ch == '"' and not in_single:
            in_double = not in_double
        elif ch == "#" and not in_single and not in_double:
            break
        out.append(ch)
    return "".join(out).rstrip()


def _parse_scalar(value: str):
    value = value.strip()
    if not value:
        return ""
    if value.startswith("[") and value.endswith("]"):
        inner = value[1:-1].strip()
        if not inner:
            return []
        # Split on commas; each element goes through _parse_scalar recursively
        # so that strings, ints, bools, and quoted scalars all work.
        return [_parse_scalar(elem) for elem in inner.split(",")]
    if (value.startswith('"') and value.endswith('"')) or (
        value.startswith("'") and value.endswith("'")
    ):
        return value[1:-1]
    if value.lower() == "true":
        return True
    if value.lower() == "false":
        return False
    if value.lower() == "null" or value == "~":
        return None
    try:
        return int(value)
    except ValueError:
        return value


def _indent(line: str) -> int:
    return len(line) - len(line.lstrip(" "))


def parse_yaml_subset(text: str) -> dict:
    """Parse a small YAML subset sufficient for extension manifests."""
    raw_lines = text.splitlines()
    lines = []
    for ln in raw_lines:
        stripped = _strip_comment(ln)
        if stripped.strip() == "":
            continue
        lines.append((_indent(stripped), stripped.rstrip()))

    result: dict = {}
    i = 0
    n = len(lines)

    while i < n:
        indent, line = lines[i]
        if indent != 0:
            raise ValueError(f"Unexpected indentation at top level: {line!r}")
        stripped = line.strip()
        if ":" not in stripped:
            raise ValueError(f"Expected 'key: value' at top level: {line!r}")
        key, _, value = stripped.partition(":")
        key = key.strip()
        value = value.strip()
        if value:
            result[key] = _parse_scalar(value)
            i += 1
            continue
        # Block: either list of items or sub-object
        i += 1
        if i >= n:
            result[key] = None
            continue
        next_indent, next_line = lines[i]
        if next_indent <= indent:
            result[key] = None
            continue
        if next_line.lstrip().startswith("- "):
            items, consumed = _parse_list(lines, i, next_indent)
            result[key] = items
            i += consumed
        else:
            obj, consumed = _parse_object(lines, i, next_indent)
            result[key] = obj
            i += consumed

    return result


def _parse_list(lines, start, base_indent):
    items = []
    i = start
    n = len(lines)
    while i < n:
        indent, line = lines[i]
        if indent < base_indent:
            break
        stripped = line.strip()
        if not stripped.startswith("- "):
            break
        first = stripped[2:].strip()
        if ":" in first:
            # Inline first key of an object item
            key, _, value = first.partition(":")
            obj = {key.strip(): _parse_scalar(value.strip())}
            i += 1
            # Subsequent same-indent (relative) keys belong to this object
            child_indent = base_indent + 2
            while i < n:
                ci, cl = lines[i]
                if ci < child_indent:
                    break
                if ci > child_indent:
                    raise ValueError(f"Unexpected deeper indent in list item: {cl!r}")
                cstripped = cl.strip()
                if cstripped.startswith("- "):
                    break
                ckey, _, cvalue = cstripped.partition(":")
                obj[ckey.strip()] = _parse_scalar(cvalue.strip())
                i += 1
            items.append(obj)
        else:
            items.append(_parse_scalar(first))
            i += 1
    return items, i - start


def _parse_object(lines, start, base_indent):
    obj = {}
    i = start
    n = len(lines)
    while i < n:
        indent, line = lines[i]
        if indent < base_indent:
            break
        if indent > base_indent:
            raise ValueError(f"Unexpected indent in object: {line!r}")
        stripped = line.strip()
        if stripped.startswith("- "):
            break
        if ":" not in stripped:
            raise ValueError(f"Expected 'key: value' in object: {line!r}")
        key, _, value = stripped.partition(":")
        value = value.strip()
        if value:
            obj[key.strip()] = _parse_scalar(value)
            i += 1
            continue
        i += 1
        if i >= n:
            obj[key.strip()] = None
            continue
        ni, nl = lines[i]
        if ni <= base_indent:
            obj[key.strip()] = None
            continue
        if nl.lstrip().startswith("- "):
            items, consumed = _parse_list(lines, i, ni)
            obj[key.strip()] = items
            i += consumed
        else:
            child, consumed = _parse_object(lines, i, ni)
            obj[key.strip()] = child
            i += consumed
    return obj, i - start


def extract_frontmatter(text: str) -> str:
    """Pull YAML frontmatter from a markdown file with --- delimiters."""
    if not text.startswith("---"):
        raise ValueError("extension.md does not start with '---' frontmatter delimiter")
    rest = text[3:]
    end = rest.find("\n---")
    if end < 0:
        raise ValueError("extension.md frontmatter not terminated with '---'")
    return rest[: end + 1].lstrip("\n")


def load_manifest(path: Path) -> dict:
    text = path.read_text(encoding="utf-8")
    if path.name == "extension.yml":
        return parse_yaml_subset(text)
    if path.name == "extension.md":
        return parse_yaml_subset(extract_frontmatter(text))
    raise ValueError(f"Unsupported manifest filename: {path.name}")


def main(argv):
    if len(argv) != 2:
        print("usage: parse_manifest.py <path-to-extension.yml-or-extension.md>", file=sys.stderr)
        return 2
    path = Path(argv[1])
    try:
        manifest = load_manifest(path)
    except Exception as exc:
        print(f"parse error: {exc}", file=sys.stderr)
        return 1
    json.dump(manifest, sys.stdout, indent=2)
    sys.stdout.write("\n")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
