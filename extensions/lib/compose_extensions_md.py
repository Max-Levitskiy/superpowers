#!/usr/bin/env python3
"""Compose .superpowers/EXTENSIONS.md from validated extension list (stdin JSON)."""
import json
import sys
from pathlib import Path


HEADER = (
    "# Extensions Loaded This Session\n\n"
    "> Active extensions augment superpowers skills. Skills will reference this file\n"
    "> at lifecycle events, injection points, and adapter operations.\n\n"
)


def _read_fragment(ext_dir: Path, rel: str) -> str:
    path = ext_dir / rel
    try:
        text = path.read_text(encoding="utf-8")
    except OSError as exc:
        return f"_(failed to read fragment {rel}: {exc})_\n"
    return text.rstrip() + "\n"


def _registry_adapters(extensions: list) -> str:
    rows = []
    for ext in extensions:
        for adapter in ext.get("adapters") or []:
            rows.append((adapter.get("type", "?"), ext["name"]))
    if not rows:
        return ""
    out = ["## Adapter Registry\n", "| type | extension | overrides default |", "|------|-----------|-------------------|"]
    for atype, name in rows:
        out.append(f"| {atype} | {name} | yes |")
    out.append("\n(If no extension provides an adapter for a type, core uses md-file default.)\n")
    return "\n".join(out) + "\n"


def _registry_hooks(extensions: list) -> str:
    by_event: dict = {}
    for ext in extensions:
        for hook in ext.get("hooks") or []:
            by_event.setdefault(hook.get("event", "?"), []).append(ext["name"])
    if not by_event:
        return ""
    out = ["## Lifecycle Hook Registry\n", "| event | extensions (in order) |", "|-------|-----------------------|"]
    for event, names in by_event.items():
        out.append(f"| {event} | {', '.join(names)} |")
    return "\n".join(out) + "\n\n"


def _registry_injections(extensions: list) -> str:
    by_point: dict = {}
    for ext in extensions:
        for ip in ext.get("injection_points") or []:
            by_point.setdefault(ip.get("name", "?"), []).append(ext["name"])
    if not by_point:
        return ""
    out = ["## Injection Point Registry\n", "| point | extensions (in order) |", "|-------|-----------------------|"]
    for point, names in by_point.items():
        out.append(f"| {point} | {', '.join(names)} |")
    return "\n".join(out) + "\n\n"


def _extension_section(ext: dict) -> str:
    ext_dir = Path(ext["__dir__"])
    lines = [f"## Extension: {ext['name']} ({ext.get('version', '?')})", ""]
    for adapter in ext.get("adapters") or []:
        lines.append(f"### Adapter: {adapter['type']}")
        lines.append(_read_fragment(ext_dir, adapter["instructions"]))
    for hook in ext.get("hooks") or []:
        lines.append(f"### Hook: {hook['event']}")
        lines.append(_read_fragment(ext_dir, hook["instructions"]))
    for ip in ext.get("injection_points") or []:
        lines.append(f"### Injection: {ip['name']}")
        lines.append(_read_fragment(ext_dir, ip["instructions"]))
    return "\n".join(lines)


def compose(extensions: list) -> str:
    parts = [HEADER]
    parts.append(_registry_adapters(extensions))
    parts.append(_registry_hooks(extensions))
    parts.append(_registry_injections(extensions))
    parts.append("---\n\n")
    for ext in extensions:
        parts.append(_extension_section(ext))
        parts.append("\n---\n\n")
    return "".join(parts)


def main():
    extensions = json.load(sys.stdin)
    sys.stdout.write(compose(extensions))


if __name__ == "__main__":
    main()
