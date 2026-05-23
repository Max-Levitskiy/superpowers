#!/usr/bin/env python3
"""Load and validate superpowers extensions.

Subcommands:
  validate <dir>            -- parse and validate manifest, exit 0 on success
                               (prints JSON of normalized manifest to stdout)
  load-all <repo-root>      -- read configs, resolve sources, validate each,
                               print JSON array of loaded extensions to stdout
"""
import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

# Import sibling parser without packaging overhead.
sys.path.insert(0, str(Path(__file__).resolve().parent))
from parse_manifest import load_manifest  # noqa: E402

NAME_RE = re.compile(r"^[a-z][a-z0-9-]*$")
ADAPTER_TYPES = {"plan", "spec", "task", "note"}
KNOWN_EVENTS = {
    "before_brainstorm", "after_brainstorm",
    "before_plan_write", "after_plan_write",
    "before_task_execute", "after_task_execute",
    "before_implementation", "after_implementation",
}


class ValidationError(Exception):
    pass


def _find_manifest(directory: Path) -> Path:
    for name in ("extension.yml", "extension.md"):
        candidate = directory / name
        if candidate.is_file():
            return candidate
    raise ValidationError(f"no extension.yml or extension.md in {directory}")


def _check_required(manifest: dict, key: str):
    if key not in manifest or manifest[key] in (None, "", []):
        raise ValidationError(f"missing required field: {key}")


def _check_instructions(directory: Path, items, label: str, key: str = "instructions"):
    for idx, item in enumerate(items or []):
        if not isinstance(item, dict):
            raise ValidationError(f"{label}[{idx}] is not an object")
        if key not in item:
            raise ValidationError(f"{label}[{idx}] missing '{key}'")
        target = directory / item[key]
        if not target.is_file():
            raise ValidationError(f"{label}[{idx}] instructions file not found: {item[key]}")


def validate(directory: Path) -> dict:
    manifest_path = _find_manifest(directory)
    manifest = load_manifest(manifest_path)

    for field in ("name", "version", "description"):
        _check_required(manifest, field)

    if not NAME_RE.match(str(manifest["name"])):
        raise ValidationError(f"invalid name: {manifest['name']!r} (must match {NAME_RE.pattern})")

    has_capability = any(manifest.get(k) for k in ("adapters", "hooks", "injection_points"))
    if not has_capability:
        raise ValidationError("at least one of adapters, hooks, injection_points required")

    for idx, adapter in enumerate(manifest.get("adapters") or []):
        if not isinstance(adapter, dict):
            raise ValidationError(f"adapters[{idx}] is not an object")
        if adapter.get("type") not in ADAPTER_TYPES:
            raise ValidationError(
                f"adapters[{idx}].type must be one of {sorted(ADAPTER_TYPES)}, got {adapter.get('type')!r}"
            )

    for idx, hook in enumerate(manifest.get("hooks") or []):
        if not isinstance(hook, dict):
            raise ValidationError(f"hooks[{idx}] is not an object")
        if "event" not in hook:
            raise ValidationError(f"hooks[{idx}] missing 'event'")

    for idx, ip in enumerate(manifest.get("injection_points") or []):
        if not isinstance(ip, dict):
            raise ValidationError(f"injection_points[{idx}] is not an object")
        if "name" not in ip:
            raise ValidationError(f"injection_points[{idx}] missing 'name'")

    _check_instructions(directory, manifest.get("adapters"), "adapters")
    _check_instructions(directory, manifest.get("hooks"), "hooks")
    _check_instructions(directory, manifest.get("injection_points"), "injection_points")

    requires = manifest.get("requires") or {}
    cli = requires.get("cli") if isinstance(requires, dict) else None
    missing = []
    for binary in cli or []:
        if not shutil.which(str(binary)):
            missing.append(str(binary))
    if missing:
        raise ValidationError(f"missing required CLI binaries on PATH: {missing}")

    manifest["__path__"] = str(manifest_path)
    manifest["__dir__"] = str(directory)
    return manifest


def cmd_validate(argv) -> int:
    if len(argv) != 1:
        print("usage: load_extensions.py validate <dir>", file=sys.stderr)
        return 2
    try:
        normalized = validate(Path(argv[0]))
    except ValidationError as exc:
        print(f"validation error: {exc}", file=sys.stderr)
        return 1
    json.dump(normalized, sys.stdout, indent=2)
    sys.stdout.write("\n")
    return 0


def main(argv):
    if len(argv) < 2:
        print("usage: load_extensions.py {validate|load-all} ...", file=sys.stderr)
        return 2
    cmd = argv[1]
    if cmd == "validate":
        return cmd_validate(argv[2:])
    print(f"unknown subcommand: {cmd}", file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv))
