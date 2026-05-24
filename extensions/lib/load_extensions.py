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


def _load_config(path: Path) -> list:
    if not path.is_file():
        return []
    try:
        from parse_manifest import parse_yaml_subset
        data = parse_yaml_subset(path.read_text(encoding="utf-8")) if path.name.endswith(".yml") else {}
    except Exception as exc:
        print(f"warning: failed to parse config {path}: {exc}", file=sys.stderr)
        return []
    entries = data.get("extensions") or []
    if not isinstance(entries, list):
        print(f"warning: 'extensions' in {path} is not a list; ignoring", file=sys.stderr)
        return []
    return entries


def _merge_configs(user_entries: list, repo_entries: list) -> list:
    """Merge user + repo entries. Repo wins on name conflict."""
    by_name = {}
    for entry in user_entries:
        if isinstance(entry, dict) and entry.get("name"):
            by_name[entry["name"]] = entry
    for entry in repo_entries:
        if isinstance(entry, dict) and entry.get("name"):
            by_name[entry["name"]] = entry
    return list(by_name.values())


def _cache_dir() -> Path:
    home = os.environ.get("HOME") or os.path.expanduser("~")
    if not home or home == "~":
        home = "/tmp"
    base = Path(home) / ".superpowers" / "cache"
    base.mkdir(parents=True, exist_ok=True)
    return base


def _run(cmd: list, cwd: Path = None) -> str:
    try:
        result = subprocess.run(
            cmd, cwd=cwd, check=False, capture_output=True, text=True
        )
    except FileNotFoundError:
        raise ValidationError(f"command not found: {cmd[0]}")
    if result.returncode != 0:
        raise ValidationError(
            f"command failed: {' '.join(cmd)}\nstderr: {result.stderr.strip()}"
        )
    return result.stdout


_REF_PINNED = re.compile(r"^(v\d+([.\-+][0-9a-zA-Z.\-+]*)?|\d+(\.\d+)*|[0-9a-f]{7,40})$")


def _resolve_github(source: str) -> Path:
    # source form: github.com/owner/repo[@ref]
    payload = source[len("github.com/"):]
    if "@" in payload:
        repo_part, ref = payload.split("@", 1)
    else:
        repo_part, ref = payload, "HEAD"
    owner_repo = repo_part.strip("/")
    if owner_repo.count("/") != 1:
        raise ValidationError(f"github source must be 'github.com/owner/repo[@ref]': {source}")

    target = _cache_dir() / "github.com" / owner_repo.replace("/", os.sep) / ref
    pinned = bool(_REF_PINNED.match(ref))

    if target.is_dir():
        if pinned:
            return target
        # branch / HEAD: refetch once per session
        marker = target / ".superpowers-fetched-this-session"
        if marker.exists():
            return target
        _run(["git", "-C", str(target), "fetch", "origin", ref])
        _run(["git", "-C", str(target), "reset", "--hard", f"origin/{ref}"])
        marker.touch()
        return target

    target.mkdir(parents=True, exist_ok=True)
    url = f"https://github.com/{owner_repo}.git"
    if ref == "HEAD":
        _run(["git", "clone", "--depth", "1", url, str(target)])
    else:
        _run(["git", "clone", "--depth", "1", "--branch", ref, url, str(target)])
    (target / ".superpowers-fetched-this-session").touch()
    return target


def _resolve_source(source: str, repo_root: Path, config_dir: Path) -> Path:
    """Resolve a source string to a directory path.

    Supported forms:
      - github.com/owner/repo[@ref]
      - absolute path or ~/path
      - relative path (relative to the config file's directory)
    """
    if source.startswith("github.com/"):
        return _resolve_github(source)
    expanded = Path(os.path.expanduser(source))
    if not expanded.is_absolute():
        expanded = (config_dir / expanded).resolve()
    if not expanded.is_dir():
        raise ValidationError(f"source path does not exist or is not a directory: {expanded}")
    return expanded


def load_all(repo_root: Path) -> list:
    home = Path(os.environ.get("HOME", "")).expanduser()
    # Reset session markers so branch refs are refetched once per loader run.
    cache_root = home / ".superpowers" / "cache"
    if cache_root.is_dir():
        for marker in cache_root.rglob(".superpowers-fetched-this-session"):
            try:
                marker.unlink()
            except OSError:
                pass
    user_config_path = home / ".superpowers" / "config.yml"
    repo_config_path = repo_root / ".superpowers.yml"

    user_entries = _load_config(user_config_path)
    repo_entries = _load_config(repo_config_path)
    merged = _merge_configs(user_entries, repo_entries)

    if not merged:
        # No configs declared; scan default extension directories.
        scan_roots = [repo_root / ".superpowers" / "extensions",
                      home / ".superpowers" / "extensions"]
        for root in scan_roots:
            if not root.is_dir():
                continue
            for child in sorted(root.iterdir()):
                if not child.is_dir():
                    continue
                # Synthesize an entry pointing at the scanned dir.
                manifest_path = None
                for n in ("extension.yml", "extension.md"):
                    p = child / n
                    if p.is_file():
                        manifest_path = p
                        break
                if manifest_path is None:
                    continue
                # Use the directory name as a provisional name; the manifest's
                # own name field will override at validation time.
                merged.append({"name": child.name, "source": str(child)})

    loaded = []
    for entry in merged:
        if not isinstance(entry, dict):
            print(f"warning: skipping non-object extension entry: {entry!r}", file=sys.stderr)
            continue
        name = entry.get("name")
        source = entry.get("source")
        if not name or not source:
            print(f"warning: skipping entry missing name/source: {entry!r}", file=sys.stderr)
            continue
        config_dir = repo_config_path.parent if entry in repo_entries else user_config_path.parent
        try:
            ext_dir = _resolve_source(source, repo_root, config_dir)
            manifest = validate(ext_dir)
        except ValidationError as exc:
            print(f"warning: skipping extension {name!r}: {exc}", file=sys.stderr)
            continue
        if manifest["name"] != name:
            print(
                f"warning: extension {name!r} manifest declares name {manifest['name']!r}; using manifest name",
                file=sys.stderr,
            )
        loaded.append(manifest)

    # Adapter conflict resolution: first-declared wins. Shadowed entries are
    # removed from the loaded extension's adapter list and a warning is logged.
    seen_types: dict = {}
    for ext in loaded:
        kept = []
        for adapter in ext.get("adapters") or []:
            atype = adapter.get("type")
            if atype in seen_types:
                print(
                    f"warning: extension {ext['name']!r} adapter type {atype!r} "
                    f"shadowed by earlier-declared extension {seen_types[atype]!r}; "
                    f"dropping shadowed adapter",
                    file=sys.stderr,
                )
                continue
            seen_types[atype] = ext["name"]
            kept.append(adapter)
        ext["adapters"] = kept

    return loaded


def cmd_load_all(argv) -> int:
    if len(argv) != 1:
        print("usage: load_extensions.py load-all <repo-root>", file=sys.stderr)
        return 2
    extensions = load_all(Path(argv[0]).resolve())
    json.dump(extensions, sys.stdout, indent=2)
    sys.stdout.write("\n")
    return 0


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
    if cmd == "load-all":
        return cmd_load_all(argv[2:])
    print(f"unknown subcommand: {cmd}", file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv))
