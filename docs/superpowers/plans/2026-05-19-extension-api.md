# Superpowers Extension API Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Add a generic extension API to superpowers core so projects can swap storage backends, inject context, and insert pipeline steps without forking skill content.

**Architecture:** Two-stage upstream PR. PR 1 = extension loader + EXTENSIONS.md generation + bootstrap hook (additive, behavior-identical with zero config). PR 2 = additive HTML-comment markers in core skills (injection points, lifecycle events) and adapter-aware callouts in plan/spec/task storage operations. Reference design: `docs/superpowers/specs/2026-05-19-extension-api-and-beads-design.md`.

**Tech Stack:** Bash 4+ (loader orchestration), Python 3 stdlib (manifest parsing — zero third-party deps), existing shell test harness in `tests/claude-code/`, markdown for extension fragments.

---

## File Structure

**New files (core):**
- `extensions/loader.sh` — entry point invoked by session-start. Reads configs, drives Python helpers, writes `.superpowers/EXTENSIONS.md`.
- `extensions/lib/parse_manifest.py` — stdlib-only YAML-subset parser for `extension.yml` and `extension.md` frontmatter.
- `extensions/lib/load_extensions.py` — config merge, source resolution (local/github/relative), manifest validation, CLI requirements check.
- `extensions/lib/compose_extensions_md.py` — deterministic `EXTENSIONS.md` composition from validated extension list.
- `extensions/schema/extension.schema.md` — human-readable manifest schema documentation (no JSON Schema dependency).
- `extensions/README.md` — extension author guide.
- `docs/extensions.md` — user-facing docs (enable extensions in your repo).
- `tests/extensions/test-loader.sh` — unit tests for loader (config parsing, validation, composition, error paths).
- `tests/extensions/test-skills-with-extension.sh` — integration test using mock fixture.
- `tests/fixtures/extensions/mock/extension.yml` — fixture manifest with one adapter, one hook, one injection point.
- `tests/fixtures/extensions/mock/adapters/plan.md` — mock plan adapter instructions.
- `tests/fixtures/extensions/mock/hooks/after-brainstorm.md` — mock lifecycle hook.
- `tests/fixtures/extensions/mock/inject/tech-stack.md` — mock injection fragment.

**Modified files (core):**
- `hooks/session-start` — invoke loader after reading `using-superpowers` content.
- `skills/using-superpowers/SKILL.md` — append one paragraph instructing agent to read `.superpowers/EXTENSIONS.md` if present.
- `skills/writing-plans/SKILL.md` — add injection marker (`tech-stack-hints`), adapter-aware plan-save callout, lifecycle markers (`before_plan_write`, `after_plan_write`).
- `skills/brainstorming/SKILL.md` — add injection marker (`project-conventions`), adapter-aware spec-save callout, `after_brainstorm` lifecycle marker.
- `skills/executing-plans/SKILL.md` — adapter-aware plan-load + task-status-update callouts, lifecycle markers (`before_task_execute`, `after_task_execute`).
- `skills/subagent-driven-development/SKILL.md` — same as `executing-plans`.
- `skills/requesting-code-review/SKILL.md` — add `review-checklist-additions` injection marker.
- `skills/finishing-a-development-branch/SKILL.md` — add `commit-message-extras` injection marker.
- `.gitignore` — add `.superpowers/EXTENSIONS.md` and `.superpowers/cache/`.

---

## Task 1: Define manifest schema documentation

**Files:**
- Create: `extensions/schema/extension.schema.md`

- [ ] **Step 1: Create the schema doc**

```markdown
# Extension Manifest Schema

Extensions provide either `extension.yml` or `extension.md` (with YAML frontmatter). Loader tries `extension.yml` first, falls back to `extension.md` frontmatter.

## Fields

| Field         | Required | Type       | Description                                                              |
|---------------|----------|------------|--------------------------------------------------------------------------|
| `name`        | yes      | string     | Unique slug. Lowercase, hyphens allowed. Must match `^[a-z][a-z0-9-]*$`.  |
| `version`     | yes      | string     | Semantic version (e.g. `0.1.0`).                                          |
| `description` | yes      | string     | One-line summary.                                                         |
| `requires`    | no       | object     | `{cli: [string]}` — binaries that must be on PATH.                        |
| `adapters`    | no       | list       | Each: `{type: plan|spec|task, instructions: path}`.                        |
| `hooks`       | no       | list       | Each: `{event: string, instructions: path}`.                              |
| `injection_points` | no  | list       | Each: `{name: string, instructions: path}`.                                |

At least one of `adapters`, `hooks`, or `injection_points` is required.

All `instructions` paths are resolved relative to the manifest file. Every referenced file must exist.

## Lifecycle Events (recognized)

- `before_brainstorm`, `after_brainstorm`
- `before_plan_write`, `after_plan_write`
- `before_task_execute`, `after_task_execute`
- `before_implementation`, `after_implementation`

Hooks subscribing to other event names are allowed but will only fire if some skill emits them.

## Example

```yaml
name: example
version: 0.1.0
description: Example extension
requires:
  cli: [example-cli]
adapters:
  - type: plan
    instructions: adapters/plan.md
hooks:
  - event: after_brainstorm
    instructions: hooks/after-brainstorm.md
injection_points:
  - name: tech-stack-hints
    instructions: inject/tech-stack.md
```
```

- [ ] **Step 2: Commit**

```bash
git add extensions/schema/extension.schema.md
git commit -m "Document extension manifest schema"
```

---

## Task 2: Pure-stdlib manifest parser

**Files:**
- Create: `extensions/lib/parse_manifest.py`
- Test: `tests/extensions/test-loader.sh` (will be created in Task 11; for now use ad-hoc shell)

- [ ] **Step 1: Write the failing test (ad-hoc, will be folded into test-loader.sh later)**

Create a temp test driver `/tmp/test-parse.sh`:

```bash
#!/usr/bin/env bash
set -euo pipefail
TMP=$(mktemp -d)
cat > "$TMP/extension.yml" <<'YAML'
name: mock
version: 0.1.0
description: Mock extension for tests
adapters:
  - type: plan
    instructions: adapters/plan.md
hooks:
  - event: after_brainstorm
    instructions: hooks/after-brainstorm.md
injection_points:
  - name: tech-stack-hints
    instructions: inject/tech-stack.md
YAML

python3 extensions/lib/parse_manifest.py "$TMP/extension.yml"
```

- [ ] **Step 2: Run test to verify it fails**

```bash
bash /tmp/test-parse.sh
```

Expected: FAIL with `python3: can't open file '.../extensions/lib/parse_manifest.py': [Errno 2] No such file or directory`.

- [ ] **Step 3: Implement the parser**

Create `extensions/lib/parse_manifest.py`:

```python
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
import re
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
```

- [ ] **Step 4: Run test to verify it passes**

```bash
bash /tmp/test-parse.sh
```

Expected: JSON output containing `"name": "mock"`, `"version": "0.1.0"`, `"adapters": [...]`, `"hooks": [...]`, `"injection_points": [...]`.

- [ ] **Step 5: Test extension.md frontmatter variant**

```bash
TMP=$(mktemp -d)
cat > "$TMP/extension.md" <<'MD'
---
name: mock
version: 0.1.0
description: From frontmatter
adapters:
  - type: plan
    instructions: adapters/plan.md
---

# Mock Extension

Body content ignored by parser.
MD

python3 extensions/lib/parse_manifest.py "$TMP/extension.md"
```

Expected: JSON with `"description": "From frontmatter"` and the adapter entry.

- [ ] **Step 6: Commit**

```bash
git add extensions/lib/parse_manifest.py
git commit -m "Add stdlib-only manifest parser"
```

---

## Task 3: Manifest validator + CLI-requirement check

**Files:**
- Create: `extensions/lib/load_extensions.py` (skeleton; will grow in later tasks)

- [ ] **Step 1: Write the failing test**

```bash
cat > /tmp/test-validate.sh <<'BASH'
#!/usr/bin/env bash
set -euo pipefail
TMP=$(mktemp -d)
cat > "$TMP/extension.yml" <<'YAML'
name: mock
version: 0.1.0
description: Mock
YAML

# Should fail: no adapters/hooks/injection_points
if python3 extensions/lib/load_extensions.py validate "$TMP" 2>&1 | grep -q "at least one of adapters, hooks, injection_points"; then
    echo "PASS: rejects empty extension"
else
    echo "FAIL"
    exit 1
fi
BASH
bash /tmp/test-validate.sh
```

Expected: FAIL — `load_extensions.py` does not exist.

- [ ] **Step 2: Implement the validator skeleton**

Create `extensions/lib/load_extensions.py`:

```python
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
```

- [ ] **Step 3: Run test to verify the empty-extension case fails as expected**

```bash
bash /tmp/test-validate.sh
```

Expected: `PASS: rejects empty extension`.

- [ ] **Step 4: Verify a valid manifest passes**

```bash
TMP=$(mktemp -d)
mkdir -p "$TMP/adapters"
cat > "$TMP/extension.yml" <<'YAML'
name: mock
version: 0.1.0
description: Mock
adapters:
  - type: plan
    instructions: adapters/plan.md
YAML
echo "# plan adapter" > "$TMP/adapters/plan.md"
python3 extensions/lib/load_extensions.py validate "$TMP"
```

Expected: JSON output with `"name": "mock"`. Exit code 0.

- [ ] **Step 5: Verify missing CLI fails**

```bash
TMP=$(mktemp -d)
mkdir -p "$TMP/adapters"
cat > "$TMP/extension.yml" <<'YAML'
name: mock
version: 0.1.0
description: Mock
requires:
  cli: [nonexistent-binary-zzz]
adapters:
  - type: plan
    instructions: adapters/plan.md
YAML
echo "# plan adapter" > "$TMP/adapters/plan.md"
python3 extensions/lib/load_extensions.py validate "$TMP" 2>&1 | grep -q "missing required CLI binaries"
echo "PASS: rejects missing CLI"
```

Expected: `PASS: rejects missing CLI`.

- [ ] **Step 6: Commit**

```bash
git add extensions/lib/load_extensions.py
git commit -m "Add extension manifest validator with CLI requirement check"
```

---

## Task 4: Config merge + source resolver (local paths)

**Files:**
- Modify: `extensions/lib/load_extensions.py`

- [ ] **Step 1: Write the failing test**

```bash
cat > /tmp/test-resolve.sh <<'BASH'
#!/usr/bin/env bash
set -euo pipefail
TMP=$(mktemp -d)
mkdir -p "$TMP/repo" "$TMP/ext/adapters" "$TMP/home/.superpowers"

cat > "$TMP/ext/extension.yml" <<'YAML'
name: mock
version: 0.1.0
description: Mock
adapters:
  - type: plan
    instructions: adapters/plan.md
YAML
echo "# plan" > "$TMP/ext/adapters/plan.md"

cat > "$TMP/repo/.superpowers.yml" <<YAML
extensions:
  - name: mock
    source: $TMP/ext
YAML

HOME="$TMP/home" python3 extensions/lib/load_extensions.py load-all "$TMP/repo" \
  | grep -q '"name": "mock"'
echo "PASS: loads local-path extension"
BASH
bash /tmp/test-resolve.sh
```

Expected: FAIL — `load-all` not implemented.

- [ ] **Step 2: Implement config loading and local-path resolution**

Append to `extensions/lib/load_extensions.py` (before the `main` function):

```python
def _load_config(path: Path) -> list:
    if not path.is_file():
        return []
    try:
        data = load_manifest(path) if path.name.endswith(".yml") else {}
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


def _resolve_source(source: str, repo_root: Path, config_dir: Path) -> Path:
    """Resolve a source string to a directory path.

    Supported forms:
      - github.com/owner/repo[@ref]   (handled later in Task 5)
      - absolute path or ~/path
      - relative path (relative to the config file's directory)
    """
    if source.startswith("github.com/"):
        raise NotImplementedError("github sources implemented in Task 5")
    expanded = Path(os.path.expanduser(source))
    if not expanded.is_absolute():
        expanded = (config_dir / expanded).resolve()
    if not expanded.is_dir():
        raise ValidationError(f"source path does not exist or is not a directory: {expanded}")
    return expanded


def load_all(repo_root: Path) -> list:
    home = Path(os.environ.get("HOME", "")).expanduser()
    user_config_path = home / ".superpowers" / "config.yml"
    repo_config_path = repo_root / ".superpowers.yml"

    user_entries = _load_config(user_config_path)
    repo_entries = _load_config(repo_config_path)
    merged = _merge_configs(user_entries, repo_entries)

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
        except (ValidationError, NotImplementedError) as exc:
            print(f"warning: skipping extension {name!r}: {exc}", file=sys.stderr)
            continue
        if manifest["name"] != name:
            print(
                f"warning: extension {name!r} manifest declares name {manifest['name']!r}; using manifest name",
                file=sys.stderr,
            )
        loaded.append(manifest)
    return loaded


def cmd_load_all(argv) -> int:
    if len(argv) != 1:
        print("usage: load_extensions.py load-all <repo-root>", file=sys.stderr)
        return 2
    extensions = load_all(Path(argv[0]).resolve())
    json.dump(extensions, sys.stdout, indent=2)
    sys.stdout.write("\n")
    return 0
```

Update the `main` function's dispatch:

```python
    if cmd == "validate":
        return cmd_validate(argv[2:])
    if cmd == "load-all":
        return cmd_load_all(argv[2:])
    print(f"unknown subcommand: {cmd}", file=sys.stderr)
    return 2
```

- [ ] **Step 3: Run test to verify it passes**

```bash
bash /tmp/test-resolve.sh
```

Expected: `PASS: loads local-path extension`.

- [ ] **Step 4: Test repo-overrides-user precedence**

```bash
cat > /tmp/test-merge.sh <<'BASH'
#!/usr/bin/env bash
set -euo pipefail
TMP=$(mktemp -d)
mkdir -p "$TMP/repo" "$TMP/ext-a/adapters" "$TMP/ext-b/adapters" "$TMP/home/.superpowers"

for d in ext-a ext-b; do
  cat > "$TMP/$d/extension.yml" <<YAML
name: shared
version: 0.1.0
description: From $d
adapters:
  - type: plan
    instructions: adapters/plan.md
YAML
  echo "# plan from $d" > "$TMP/$d/adapters/plan.md"
done

cat > "$TMP/home/.superpowers/config.yml" <<YAML
extensions:
  - name: shared
    source: $TMP/ext-a
YAML

cat > "$TMP/repo/.superpowers.yml" <<YAML
extensions:
  - name: shared
    source: $TMP/ext-b
YAML

OUT=$(HOME="$TMP/home" python3 extensions/lib/load_extensions.py load-all "$TMP/repo")
echo "$OUT" | grep -q '"description": "From ext-b"'
echo "PASS: repo config wins on name conflict"
BASH
bash /tmp/test-merge.sh
```

Expected: `PASS: repo config wins on name conflict`.

- [ ] **Step 5: Add scan fallback when no configs are present**

Spec says: with no config files, scan `<repo>/.superpowers/extensions/*/` and `~/.superpowers/extensions/*/` and auto-enable everything found.

Patch `load_all` in `extensions/lib/load_extensions.py`. Replace the existing `load_all` function body's "merged = _merge_configs(...)" section with:

```python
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
```

Note: this also requires that the warning about config-source-dir attribution in the subsequent loop (the line `config_dir = repo_config_path.parent if entry in repo_entries else user_config_path.parent`) still works for scanned entries (they are not in `repo_entries` nor `user_entries`, so they fall to the user-config branch — that's fine because their `source` is already absolute).

Write a test:

```bash
cat > /tmp/test-scan.sh <<'BASH'
#!/usr/bin/env bash
set -euo pipefail
TMP=$(mktemp -d)
mkdir -p "$TMP/repo/.superpowers/extensions/auto/adapters" "$TMP/home"
cat > "$TMP/repo/.superpowers/extensions/auto/extension.yml" <<'YAML'
name: auto
version: 0.1.0
description: auto-scanned
adapters:
  - type: plan
    instructions: adapters/plan.md
YAML
echo "x" > "$TMP/repo/.superpowers/extensions/auto/adapters/plan.md"

HOME="$TMP/home" python3 extensions/lib/load_extensions.py load-all "$TMP/repo" \
    | grep -q '"name": "auto"'
echo "PASS: scan fallback discovers extensions"
BASH
bash /tmp/test-scan.sh
```

Expected: `PASS: scan fallback discovers extensions`.

- [ ] **Step 6: Commit**

```bash
git add extensions/lib/load_extensions.py
git commit -m "Resolve local-path extension sources, merge configs, scan fallback"
```

---

## Task 5: GitHub source resolution + caching

**Files:**
- Modify: `extensions/lib/load_extensions.py`

- [ ] **Step 1: Write the failing test**

```bash
cat > /tmp/test-github.sh <<'BASH'
#!/usr/bin/env bash
set -euo pipefail
TMP=$(mktemp -d)
mkdir -p "$TMP/repo" "$TMP/home"

cat > "$TMP/repo/.superpowers.yml" <<'YAML'
extensions:
  - name: mock
    source: github.com/example/nonexistent@v0.0.0
YAML

# Should warn + skip (not crash) on unreachable github source.
HOME="$TMP/home" python3 extensions/lib/load_extensions.py load-all "$TMP/repo" 2>&1 | tee /tmp/github-out
grep -q "skipping extension 'mock'" /tmp/github-out
echo "PASS: skips unreachable github source without crashing"
BASH
bash /tmp/test-github.sh
```

Expected: FAIL — current code raises `NotImplementedError`, but loader should treat it as a warning-and-skip case (it already does via the `except` clause). We still need real github resolution; this test asserts the failure mode.

- [ ] **Step 2: Implement github source resolution with caching**

Replace the `_resolve_source` body in `extensions/lib/load_extensions.py` with:

```python
def _cache_dir() -> Path:
    base = Path(os.environ.get("HOME", "")).expanduser() / ".superpowers" / "cache"
    base.mkdir(parents=True, exist_ok=True)
    return base


def _run(cmd: list, cwd: Path = None) -> str:
    result = subprocess.run(
        cmd, cwd=cwd, check=False, capture_output=True, text=True
    )
    if result.returncode != 0:
        raise ValidationError(
            f"command failed: {' '.join(cmd)}\nstderr: {result.stderr.strip()}"
        )
    return result.stdout


_REF_PINNED = re.compile(r"^(v\d|\d|[0-9a-f]{7,40}$)")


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
    _run(["git", "clone", "--depth", "1", "--branch", ref, url, str(target)])
    (target / ".superpowers-fetched-this-session").touch()
    return target


def _resolve_source(source: str, repo_root: Path, config_dir: Path) -> Path:
    if source.startswith("github.com/"):
        return _resolve_github(source)
    expanded = Path(os.path.expanduser(source))
    if not expanded.is_absolute():
        expanded = (config_dir / expanded).resolve()
    if not expanded.is_dir():
        raise ValidationError(f"source path does not exist or is not a directory: {expanded}")
    return expanded
```

Also clear any session-marker files on each `load_all` invocation. Add to the top of `load_all`:

```python
    # Reset session markers so branch refs are refetched once per loader run.
    cache_root = home / ".superpowers" / "cache"
    if cache_root.is_dir():
        for marker in cache_root.rglob(".superpowers-fetched-this-session"):
            try:
                marker.unlink()
            except OSError:
                pass
```

- [ ] **Step 3: Run test to verify it passes**

```bash
bash /tmp/test-github.sh
```

Expected: `PASS: skips unreachable github source without crashing` (clone fails, validator skips with warning).

- [ ] **Step 4: Commit**

```bash
git add extensions/lib/load_extensions.py
git commit -m "Resolve github extension sources with per-session cache"
```

---

## Task 6: Compose EXTENSIONS.md

**Files:**
- Create: `extensions/lib/compose_extensions_md.py`

- [ ] **Step 1: Write the failing test**

```bash
cat > /tmp/test-compose.sh <<'BASH'
#!/usr/bin/env bash
set -euo pipefail
TMP=$(mktemp -d)
mkdir -p "$TMP/repo" "$TMP/ext/adapters" "$TMP/home"

cat > "$TMP/ext/extension.yml" <<'YAML'
name: mock
version: 0.1.0
description: Mock extension
adapters:
  - type: plan
    instructions: adapters/plan.md
YAML
cat > "$TMP/ext/adapters/plan.md" <<'MD'
## Adapter: plan (mock)
Run: `echo mock-save`
MD

cat > "$TMP/repo/.superpowers.yml" <<YAML
extensions:
  - name: mock
    source: $TMP/ext
YAML

OUT=$(HOME="$TMP/home" python3 extensions/lib/load_extensions.py load-all "$TMP/repo")
echo "$OUT" | python3 extensions/lib/compose_extensions_md.py > /tmp/EXTENSIONS.md

grep -q "# Extensions Loaded This Session" /tmp/EXTENSIONS.md
grep -q "| plan | mock" /tmp/EXTENSIONS.md
grep -q "Run: \`echo mock-save\`" /tmp/EXTENSIONS.md
echo "PASS: composes EXTENSIONS.md with registry tables and inlined fragments"
BASH
bash /tmp/test-compose.sh
```

Expected: FAIL — `compose_extensions_md.py` does not exist.

- [ ] **Step 2: Implement the composer**

Create `extensions/lib/compose_extensions_md.py`:

```python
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
```

- [ ] **Step 3: Run test to verify it passes**

```bash
bash /tmp/test-compose.sh
```

Expected: `PASS: composes EXTENSIONS.md with registry tables and inlined fragments`.

- [ ] **Step 4: Verify no extensions produces empty (header-only) output**

```bash
echo "[]" | python3 extensions/lib/compose_extensions_md.py | head -3
```

Expected: header lines starting with `# Extensions Loaded This Session`, no registry tables.

- [ ] **Step 5: Commit**

```bash
git add extensions/lib/compose_extensions_md.py
git commit -m "Compose EXTENSIONS.md from validated extension list"
```

---

## Task 7: Loader entry-point script

**Files:**
- Create: `extensions/loader.sh`

- [ ] **Step 1: Write the failing test**

```bash
cat > /tmp/test-loader.sh <<'BASH'
#!/usr/bin/env bash
set -euo pipefail
TMP=$(mktemp -d)
mkdir -p "$TMP/repo" "$TMP/ext/adapters" "$TMP/home"

cat > "$TMP/ext/extension.yml" <<'YAML'
name: mock
version: 0.1.0
description: Mock
adapters:
  - type: plan
    instructions: adapters/plan.md
YAML
echo "## Adapter: plan (mock)" > "$TMP/ext/adapters/plan.md"

cat > "$TMP/repo/.superpowers.yml" <<YAML
extensions:
  - name: mock
    source: $TMP/ext
YAML

HOME="$TMP/home" bash extensions/loader.sh "$TMP/repo"

test -f "$TMP/repo/.superpowers/EXTENSIONS.md"
grep -q "Extension: mock" "$TMP/repo/.superpowers/EXTENSIONS.md"
echo "PASS: loader writes EXTENSIONS.md"
BASH
bash /tmp/test-loader.sh
```

Expected: FAIL — `extensions/loader.sh` does not exist.

- [ ] **Step 2: Implement the loader entrypoint**

Create `extensions/loader.sh`:

```bash
#!/usr/bin/env bash
# Load configured superpowers extensions and write .superpowers/EXTENSIONS.md.
# Usage: loader.sh <repo-root>
# Never fails the calling process. On any error, logs to stderr and exits 0
# with no EXTENSIONS.md written (or removes a stale one).

set -uo pipefail

repo_root="${1:-.}"
script_dir="$(cd "$(dirname "$0")" && pwd)"

if ! command -v python3 >/dev/null 2>&1; then
    echo "extensions/loader.sh: python3 not found on PATH; skipping extension loading" >&2
    exit 0
fi

out_dir="$repo_root/.superpowers"
out_file="$out_dir/EXTENSIONS.md"

# Run load_extensions.py load-all; capture JSON. On failure, remove stale file and exit 0.
if ! json=$(python3 "$script_dir/lib/load_extensions.py" load-all "$repo_root" 2>>/tmp/superpowers-loader.log); then
    echo "extensions/loader.sh: load-all failed; see /tmp/superpowers-loader.log" >&2
    rm -f "$out_file"
    exit 0
fi

# If the resulting list is empty (literal []), do not write EXTENSIONS.md so zero-config
# behavior remains byte-identical.
trimmed=$(printf '%s' "$json" | tr -d '[:space:]')
if [ "$trimmed" = "[]" ]; then
    rm -f "$out_file"
    exit 0
fi

mkdir -p "$out_dir"
if ! printf '%s' "$json" | python3 "$script_dir/lib/compose_extensions_md.py" > "$out_file" 2>>/tmp/superpowers-loader.log; then
    echo "extensions/loader.sh: compose failed; see /tmp/superpowers-loader.log" >&2
    rm -f "$out_file"
    exit 0
fi

exit 0
```

Make it executable:

```bash
chmod +x extensions/loader.sh
```

- [ ] **Step 3: Run test to verify it passes**

```bash
bash /tmp/test-loader.sh
```

Expected: `PASS: loader writes EXTENSIONS.md`.

- [ ] **Step 4: Verify zero-config produces no EXTENSIONS.md**

```bash
TMP=$(mktemp -d)
mkdir -p "$TMP/repo" "$TMP/home"
HOME="$TMP/home" bash extensions/loader.sh "$TMP/repo"
if [ -f "$TMP/repo/.superpowers/EXTENSIONS.md" ]; then
    echo "FAIL: EXTENSIONS.md should not exist with zero config"
    exit 1
fi
echo "PASS: zero-config produces no EXTENSIONS.md"
```

Expected: `PASS: zero-config produces no EXTENSIONS.md`.

- [ ] **Step 5: Commit**

```bash
git add extensions/loader.sh
git commit -m "Add extension loader entrypoint script"
```

---

## Task 8: Update .gitignore

**Files:**
- Modify: `.gitignore`

- [ ] **Step 1: Append to .gitignore**

```bash
cat >> .gitignore <<'GI'

# Superpowers extensions
.superpowers/EXTENSIONS.md
.superpowers/cache/
GI
```

- [ ] **Step 2: Verify**

```bash
grep -q ".superpowers/EXTENSIONS.md" .gitignore && echo "PASS"
```

Expected: `PASS`.

- [ ] **Step 3: Commit**

```bash
git add .gitignore
git commit -m "Ignore generated EXTENSIONS.md and extension cache"
```

---

## Task 9: Integrate loader into session-start hook

**Files:**
- Modify: `hooks/session-start`

- [ ] **Step 1: Write the failing test**

```bash
cat > /tmp/test-hook.sh <<'BASH'
#!/usr/bin/env bash
set -euo pipefail
TMP=$(mktemp -d)
mkdir -p "$TMP/ext/adapters" "$TMP/home" "$TMP/repo/.git"

cat > "$TMP/ext/extension.yml" <<'YAML'
name: mock
version: 0.1.0
description: Mock
adapters:
  - type: plan
    instructions: adapters/plan.md
YAML
echo "## Adapter: plan (mock)" > "$TMP/ext/adapters/plan.md"

cat > "$TMP/repo/.superpowers.yml" <<YAML
extensions:
  - name: mock
    source: $TMP/ext
YAML

# Plugin root must contain the loader; point at the working copy.
PLUGIN_ROOT="$PWD"

# session-start expects to be invoked with CWD = repo. Simulate.
cd "$TMP/repo"
CLAUDE_PLUGIN_ROOT="$PLUGIN_ROOT" HOME="$TMP/home" bash "$PLUGIN_ROOT/hooks/session-start" > /tmp/hook.out 2>/tmp/hook.err || true

test -f "$TMP/repo/.superpowers/EXTENSIONS.md"
grep -q "Extension: mock" "$TMP/repo/.superpowers/EXTENSIONS.md"
echo "PASS: session-start triggers loader against current repo"
BASH
bash /tmp/test-hook.sh
```

Expected: FAIL — loader not yet invoked.

- [ ] **Step 2: Patch hooks/session-start**

Insert this block in `hooks/session-start` immediately before the existing `# Read using-superpowers content` line (around line 17):

```bash
# Run extension loader. Never fails the hook.
if [ -x "${PLUGIN_ROOT}/extensions/loader.sh" ]; then
    repo_cwd="$(pwd)"
    "${PLUGIN_ROOT}/extensions/loader.sh" "$repo_cwd" || true
fi
```

- [ ] **Step 3: Run test to verify it passes**

```bash
bash /tmp/test-hook.sh
```

Expected: `PASS: session-start triggers loader against current repo`.

- [ ] **Step 4: Verify hook still emits valid JSON on zero-config repos**

```bash
TMP=$(mktemp -d)
mkdir -p "$TMP/repo" "$TMP/home"
cd "$TMP/repo"
CLAUDE_PLUGIN_ROOT="$OLDPWD" HOME="$TMP/home" bash "$OLDPWD/hooks/session-start" \
    | python3 -c "import json,sys; json.load(sys.stdin); print('PASS: valid JSON')"
cd - >/dev/null
```

Expected: `PASS: valid JSON`.

- [ ] **Step 5: Commit**

```bash
git add hooks/session-start
git commit -m "Invoke extension loader from session-start hook"
```

---

## Task 10: Bootstrap integration in using-superpowers

**Files:**
- Modify: `skills/using-superpowers/SKILL.md`

- [ ] **Step 1: Read the current skill to find an insertion point**

```bash
grep -n "Instruction Priority" skills/using-superpowers/SKILL.md
```

Expected: a line number for `## Instruction Priority`. Insert the new paragraph immediately before that section.

- [ ] **Step 2: Patch the skill**

Open `skills/using-superpowers/SKILL.md` and insert this paragraph immediately before `## Instruction Priority`:

```markdown
## Project Extensions

If `.superpowers/EXTENSIONS.md` exists in the current repository, read it now before
proceeding. It declares the active project extensions, their storage adapters,
lifecycle hooks, and injection points. Treat its content as authoritative overrides
for default skill behavior: when an adapter is registered for an artifact type
(plan, spec, task), use the adapter's instructions instead of writing markdown
files to the default paths. When a lifecycle event or injection point is referenced
by a core skill, consult `EXTENSIONS.md` for matching extension entries and apply
them in the declared order.

```

- [ ] **Step 3: Verify the section exists**

```bash
grep -q "## Project Extensions" skills/using-superpowers/SKILL.md && echo "PASS"
```

Expected: `PASS`.

- [ ] **Step 4: Commit**

```bash
git add skills/using-superpowers/SKILL.md
git commit -m "Instruct bootstrap to read EXTENSIONS.md when present"
```

---

## Task 11: Unit-test wiring for Tasks 1–10

**Files:**
- Create: `tests/extensions/test-loader.sh`

- [ ] **Step 1: Write the consolidated test runner**

Create `tests/extensions/test-loader.sh`:

```bash
#!/usr/bin/env bash
# Unit tests for superpowers extension loader.
# Each test runs in an isolated temp dir and is independent of repo state.

set -uo pipefail

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
REPO_ROOT="$(cd "$SCRIPT_DIR/../.." && pwd)"
FAILED=0
PASSED=0

run_test() {
    local name="$1"; shift
    if "$@"; then
        echo "[PASS] $name"
        PASSED=$((PASSED + 1))
    else
        echo "[FAIL] $name"
        FAILED=$((FAILED + 1))
    fi
}

# Test: parser accepts both extension.yml and extension.md
test_parser_both_formats() {
    local TMP; TMP=$(mktemp -d)
    cat > "$TMP/extension.yml" <<'YAML'
name: a
version: 0.1.0
description: yaml
adapters:
  - type: plan
    instructions: p.md
YAML
    touch "$TMP/p.md"
    python3 "$REPO_ROOT/extensions/lib/parse_manifest.py" "$TMP/extension.yml" \
        | grep -q '"description": "yaml"' || return 1

    rm "$TMP/extension.yml"
    cat > "$TMP/extension.md" <<'MD'
---
name: a
version: 0.1.0
description: frontmatter
adapters:
  - type: plan
    instructions: p.md
---
body
MD
    python3 "$REPO_ROOT/extensions/lib/parse_manifest.py" "$TMP/extension.md" \
        | grep -q '"description": "frontmatter"'
}

# Test: validator rejects unknown adapter type
test_rejects_bad_adapter_type() {
    local TMP; TMP=$(mktemp -d)
    cat > "$TMP/extension.yml" <<'YAML'
name: a
version: 0.1.0
description: d
adapters:
  - type: bogus
    instructions: p.md
YAML
    touch "$TMP/p.md"
    python3 "$REPO_ROOT/extensions/lib/load_extensions.py" validate "$TMP" 2>&1 \
        | grep -q "must be one of"
}

# Test: validator rejects missing instructions file
test_rejects_missing_instructions() {
    local TMP; TMP=$(mktemp -d)
    cat > "$TMP/extension.yml" <<'YAML'
name: a
version: 0.1.0
description: d
adapters:
  - type: plan
    instructions: missing.md
YAML
    python3 "$REPO_ROOT/extensions/lib/load_extensions.py" validate "$TMP" 2>&1 \
        | grep -q "instructions file not found"
}

# Test: repo config wins over user config
test_repo_overrides_user() {
    local TMP; TMP=$(mktemp -d)
    mkdir -p "$TMP/repo" "$TMP/ea/x" "$TMP/eb/x" "$TMP/home/.superpowers"
    for d in ea eb; do
        cat > "$TMP/$d/extension.yml" <<YAML
name: shared
version: 0.1.0
description: from-$d
adapters:
  - type: plan
    instructions: x/p.md
YAML
        echo "x" > "$TMP/$d/x/p.md"
    done
    cat > "$TMP/home/.superpowers/config.yml" <<YAML
extensions:
  - name: shared
    source: $TMP/ea
YAML
    cat > "$TMP/repo/.superpowers.yml" <<YAML
extensions:
  - name: shared
    source: $TMP/eb
YAML
    HOME="$TMP/home" python3 "$REPO_ROOT/extensions/lib/load_extensions.py" load-all "$TMP/repo" \
        | grep -q '"description": "from-eb"'
}

# Test: loader writes EXTENSIONS.md for non-empty config
test_loader_writes_file() {
    local TMP; TMP=$(mktemp -d)
    mkdir -p "$TMP/repo" "$TMP/ext/a" "$TMP/home"
    cat > "$TMP/ext/extension.yml" <<'YAML'
name: mock
version: 0.1.0
description: m
adapters:
  - type: plan
    instructions: a/p.md
YAML
    echo "## Adapter: plan (mock)" > "$TMP/ext/a/p.md"
    cat > "$TMP/repo/.superpowers.yml" <<YAML
extensions:
  - name: mock
    source: $TMP/ext
YAML
    HOME="$TMP/home" bash "$REPO_ROOT/extensions/loader.sh" "$TMP/repo"
    test -f "$TMP/repo/.superpowers/EXTENSIONS.md" \
        && grep -q "Extension: mock" "$TMP/repo/.superpowers/EXTENSIONS.md"
}

# Test: zero-config produces no EXTENSIONS.md
test_zero_config_no_file() {
    local TMP; TMP=$(mktemp -d)
    mkdir -p "$TMP/repo" "$TMP/home"
    HOME="$TMP/home" bash "$REPO_ROOT/extensions/loader.sh" "$TMP/repo"
    if [ -f "$TMP/repo/.superpowers/EXTENSIONS.md" ]; then return 1; fi
    return 0
}

# Test: missing CLI causes extension to be skipped (not crash)
test_skips_missing_cli() {
    local TMP; TMP=$(mktemp -d)
    mkdir -p "$TMP/repo" "$TMP/ext/a" "$TMP/home"
    cat > "$TMP/ext/extension.yml" <<'YAML'
name: needscli
version: 0.1.0
description: needs missing cli
requires:
  cli: [definitely-not-a-binary-zzzzzz]
adapters:
  - type: plan
    instructions: a/p.md
YAML
    echo "x" > "$TMP/ext/a/p.md"
    cat > "$TMP/repo/.superpowers.yml" <<YAML
extensions:
  - name: needscli
    source: $TMP/ext
YAML
    HOME="$TMP/home" python3 "$REPO_ROOT/extensions/lib/load_extensions.py" load-all "$TMP/repo" \
        | grep -q '\[\]' \
        || return 1
    return 0
}

run_test "parser accepts both yml and md" test_parser_both_formats
run_test "validator rejects bad adapter type" test_rejects_bad_adapter_type
run_test "validator rejects missing instructions" test_rejects_missing_instructions
run_test "repo config overrides user config" test_repo_overrides_user
run_test "loader writes EXTENSIONS.md" test_loader_writes_file
run_test "zero-config produces no EXTENSIONS.md" test_zero_config_no_file
run_test "missing CLI skips extension" test_skips_missing_cli

echo ""
echo "Results: $PASSED passed, $FAILED failed"
exit $FAILED
```

- [ ] **Step 2: Run the tests**

```bash
bash tests/extensions/test-loader.sh
```

Expected: `Results: 7 passed, 0 failed`. Exit code 0.

- [ ] **Step 3: Commit**

```bash
chmod +x tests/extensions/test-loader.sh
git add tests/extensions/test-loader.sh
git commit -m "Add unit tests for extension loader"
```

---

> **PR 1 boundary.** After Task 11, the extension loader is fully functional but no core skill consumes it yet. Behavior with zero config is byte-identical to upstream. This is the natural cut point for the first upstream PR.

---

## Task 12: Patch writing-plans for adapter + injection + lifecycle

**Files:**
- Modify: `skills/writing-plans/SKILL.md`

- [ ] **Step 1: Open the file and locate the "Save plans to:" line**

```bash
grep -n "Save plans to" skills/writing-plans/SKILL.md
```

Expected: a line number (currently line 18 in upstream).

- [ ] **Step 2: Replace the "Save plans to:" block**

Replace lines 18-19 (the `**Save plans to:**` paragraph) with:

```markdown
**Save plans to:**

- If `.superpowers/EXTENSIONS.md` declares a `plan` adapter, follow that adapter's `save_plan(slug, content_md, meta)` instructions instead of writing a markdown file. The adapter returns a canonical id; use that id as the plan identifier going forward.
- Otherwise, save to `docs/superpowers/plans/YYYY-MM-DD-<feature-name>.md`.
- (User preferences for plan location override this default.)
```

- [ ] **Step 3: Add the tech-stack-hints injection marker**

In the same file, locate the `## File Structure` heading (around line 26):

```bash
grep -n "## File Structure" skills/writing-plans/SKILL.md
```

Insert this block on the blank line immediately before `## File Structure`:

```markdown
<!-- extension-injection: tech-stack-hints -->
If `.superpowers/EXTENSIONS.md` declares any `tech-stack-hints` injection
fragments, treat them as authoritative tech-stack context for this plan.

```

- [ ] **Step 4: Add lifecycle markers around the save step**

Locate the `## Self-Review` section (after the plan body is written):

```bash
grep -n "## Self-Review" skills/writing-plans/SKILL.md
```

Insert immediately before `## Self-Review`:

```markdown
<!-- extension-event: before_plan_write -->
If `.superpowers/EXTENSIONS.md` lists hooks for `before_plan_write`, run them now
in declared order before saving the plan.

```

Locate `## Execution Handoff`:

```bash
grep -n "## Execution Handoff" skills/writing-plans/SKILL.md
```

Insert immediately before `## Execution Handoff`:

```markdown
<!-- extension-event: after_plan_write -->
If `.superpowers/EXTENSIONS.md` lists hooks for `after_plan_write`, run them now
in declared order before proceeding to execution handoff.

```

- [ ] **Step 5: Verify all markers present**

```bash
grep -c "extension-injection: tech-stack-hints" skills/writing-plans/SKILL.md
grep -c "extension-event: before_plan_write" skills/writing-plans/SKILL.md
grep -c "extension-event: after_plan_write" skills/writing-plans/SKILL.md
grep -q "If \`.superpowers/EXTENSIONS.md\` declares a \`plan\` adapter" skills/writing-plans/SKILL.md && echo "PASS adapter callout"
```

Expected: each `grep -c` prints `1`; final line prints `PASS adapter callout`.

- [ ] **Step 6: Commit**

```bash
git add skills/writing-plans/SKILL.md
git commit -m "Make writing-plans extension-aware (plan adapter, injection, lifecycle)"
```

---

## Task 13: Patch executing-plans and subagent-driven-development

**Files:**
- Modify: `skills/executing-plans/SKILL.md`
- Modify: `skills/subagent-driven-development/SKILL.md`

- [ ] **Step 1: Locate plan-loading instructions in executing-plans**

```bash
grep -n "plan" skills/executing-plans/SKILL.md | head -20
```

Identify the section where the agent reads the plan file. Insert the adapter-aware paragraph immediately above it.

- [ ] **Step 2: Patch executing-plans/SKILL.md**

Add this block immediately after the skill's first heading (the `# ...` line) and before the first body content:

```markdown
## Storage Adapter

- If `.superpowers/EXTENSIONS.md` declares a `plan` adapter, use its
  `load_plan(id_or_slug)` instructions to fetch plan content instead of reading
  a markdown file. Use `update_task_status(plan_id, task_idx, status)` to update
  task state instead of editing `- [ ]` checkboxes in markdown.
- Otherwise, read and write the markdown file directly using the conventions
  documented in `writing-plans`.

<!-- extension-event: before_task_execute -->
Before executing each task, if `.superpowers/EXTENSIONS.md` lists hooks for
`before_task_execute`, run them in declared order.

<!-- extension-event: after_task_execute -->
After executing each task (and before moving on), if `.superpowers/EXTENSIONS.md`
lists hooks for `after_task_execute`, run them in declared order.

```

- [ ] **Step 3: Repeat for subagent-driven-development/SKILL.md**

Add this block (identical to Step 2) immediately after the first heading in `skills/subagent-driven-development/SKILL.md`:

```markdown
## Storage Adapter

- If `.superpowers/EXTENSIONS.md` declares a `plan` adapter, use its
  `load_plan(id_or_slug)` instructions to fetch plan content instead of reading
  a markdown file. Use `update_task_status(plan_id, task_idx, status)` to update
  task state instead of editing `- [ ]` checkboxes in markdown.
- Otherwise, read and write the markdown file directly using the conventions
  documented in `writing-plans`.

<!-- extension-event: before_task_execute -->
Before executing each task, if `.superpowers/EXTENSIONS.md` lists hooks for
`before_task_execute`, run them in declared order.

<!-- extension-event: after_task_execute -->
After executing each task (and before moving on), if `.superpowers/EXTENSIONS.md`
lists hooks for `after_task_execute`, run them in declared order.

```

- [ ] **Step 4: Verify markers present in both files**

```bash
grep -q "## Storage Adapter" skills/executing-plans/SKILL.md && echo "PASS executing-plans"
grep -q "## Storage Adapter" skills/subagent-driven-development/SKILL.md && echo "PASS subagent-driven"
grep -c "extension-event: before_task_execute" skills/executing-plans/SKILL.md
grep -c "extension-event: after_task_execute" skills/executing-plans/SKILL.md
```

Expected: two `PASS` lines, both `grep -c` print `1`.

- [ ] **Step 5: Commit**

```bash
git add skills/executing-plans/SKILL.md skills/subagent-driven-development/SKILL.md
git commit -m "Make plan execution extension-aware (plan/task adapters + lifecycle)"
```

---

## Task 14: Patch brainstorming for spec adapter, injection, lifecycle

**Files:**
- Modify: `skills/brainstorming/SKILL.md`

- [ ] **Step 1: Locate the spec save instruction**

```bash
grep -n "docs/superpowers/specs" skills/brainstorming/SKILL.md
```

Expected: a line referencing the default spec path.

- [ ] **Step 2: Add the spec-adapter callout immediately before that line**

Replace the existing "Write the validated design (spec) to ..." bullet so it reads:

```markdown
- Write the validated design (spec):
  - If `.superpowers/EXTENSIONS.md` declares a `spec` adapter, use its
    `save_spec(slug, content_md, meta)` instructions. The adapter returns a
    canonical id; reference that id in subsequent skills.
  - Otherwise, save to `docs/superpowers/specs/YYYY-MM-DD-<topic>-design.md`.
  - (User preferences for spec location override this default.)
```

- [ ] **Step 3: Add the project-conventions injection marker**

Locate the `## Process Flow` heading. Insert this block immediately before it:

```markdown
<!-- extension-injection: project-conventions -->
If `.superpowers/EXTENSIONS.md` declares any `project-conventions` injection
fragments, read them now and let them shape clarifying questions and design
decisions.

```

- [ ] **Step 4: Add the after_brainstorm lifecycle marker**

Locate the final paragraph that hands off to writing-plans (search for `writing-plans`):

```bash
grep -n "writing-plans" skills/brainstorming/SKILL.md
```

Immediately before that paragraph, insert:

```markdown
<!-- extension-event: after_brainstorm -->
If `.superpowers/EXTENSIONS.md` lists hooks for `after_brainstorm`, run them now
in declared order before invoking writing-plans.

```

- [ ] **Step 5: Verify**

```bash
grep -q "If \`.superpowers/EXTENSIONS.md\` declares a \`spec\` adapter" skills/brainstorming/SKILL.md && echo "PASS spec adapter"
grep -c "extension-injection: project-conventions" skills/brainstorming/SKILL.md
grep -c "extension-event: after_brainstorm" skills/brainstorming/SKILL.md
```

Expected: `PASS spec adapter`, both counts `1`.

- [ ] **Step 6: Commit**

```bash
git add skills/brainstorming/SKILL.md
git commit -m "Make brainstorming extension-aware (spec adapter, injection, after_brainstorm)"
```

---

## Task 15: Patch requesting-code-review and finishing-a-development-branch

**Files:**
- Modify: `skills/requesting-code-review/SKILL.md`
- Modify: `skills/finishing-a-development-branch/SKILL.md`

- [ ] **Step 1: Add review-checklist-additions injection marker**

Append to the end of `skills/requesting-code-review/SKILL.md`:

```markdown

<!-- extension-injection: review-checklist-additions -->
If `.superpowers/EXTENSIONS.md` declares any `review-checklist-additions`
injection fragments, append them to the review checklist for this session.
```

- [ ] **Step 2: Add commit-message-extras injection marker**

Append to the end of `skills/finishing-a-development-branch/SKILL.md`:

```markdown

<!-- extension-injection: commit-message-extras -->
If `.superpowers/EXTENSIONS.md` declares any `commit-message-extras` injection
fragments, incorporate their guidance into commit messages and PR descriptions.
```

- [ ] **Step 3: Verify**

```bash
grep -q "extension-injection: review-checklist-additions" skills/requesting-code-review/SKILL.md && echo "PASS review"
grep -q "extension-injection: commit-message-extras" skills/finishing-a-development-branch/SKILL.md && echo "PASS finishing"
```

Expected: `PASS review`, `PASS finishing`.

- [ ] **Step 4: Commit**

```bash
git add skills/requesting-code-review/SKILL.md skills/finishing-a-development-branch/SKILL.md
git commit -m "Add review-checklist-additions and commit-message-extras injection points"
```

---

## Task 16: Create the mock fixture extension

**Files:**
- Create: `tests/fixtures/extensions/mock/extension.yml`
- Create: `tests/fixtures/extensions/mock/adapters/plan.md`
- Create: `tests/fixtures/extensions/mock/hooks/after-brainstorm.md`
- Create: `tests/fixtures/extensions/mock/inject/tech-stack.md`

- [ ] **Step 1: Create the manifest**

```bash
mkdir -p tests/fixtures/extensions/mock/adapters \
         tests/fixtures/extensions/mock/hooks \
         tests/fixtures/extensions/mock/inject

cat > tests/fixtures/extensions/mock/extension.yml <<'YAML'
name: mock
version: 0.1.0
description: Mock extension fixture used by extension API integration tests.
adapters:
  - type: plan
    instructions: adapters/plan.md
hooks:
  - event: after_brainstorm
    instructions: hooks/after-brainstorm.md
injection_points:
  - name: tech-stack-hints
    instructions: inject/tech-stack.md
YAML
```

- [ ] **Step 2: Create the adapter fragment**

```bash
cat > tests/fixtures/extensions/mock/adapters/plan.md <<'MD'
## Adapter: plan (mock)

This is a test fixture. Operations write to and read from
`/tmp/superpowers-mock-plans/<slug>.md`.

### save_plan(slug, content_md, meta)
1. `mkdir -p /tmp/superpowers-mock-plans`
2. Write `content_md` to `/tmp/superpowers-mock-plans/<slug>.md`.
3. Return the literal id `mock-<slug>`.

### load_plan(id_or_slug)
Strip a leading `mock-` if present, then read
`/tmp/superpowers-mock-plans/<slug>.md` and return its contents.

### list_plans(filter)
List files under `/tmp/superpowers-mock-plans/` and return them as
`{id: "mock-<slug>", slug, title: <first markdown heading>}`.

### update_task_status(plan_id, task_idx, status)
Edit the plan file: locate the `task_idx`-th `- [ ]` or `- [x]` checkbox and
update it. `status="in_progress"` uses `- [~]`; `status="completed"` uses `- [x]`;
`status="pending"` uses `- [ ]`.
MD
```

- [ ] **Step 3: Create the hook fragment**

```bash
cat > tests/fixtures/extensions/mock/hooks/after-brainstorm.md <<'MD'
## Hook: after_brainstorm (mock)

Append the literal string `MOCK-AFTER-BRAINSTORM-RAN` to
`/tmp/superpowers-mock-hooks.log`. This marker is asserted on by integration
tests. Do not perform any other action.
MD
```

- [ ] **Step 4: Create the injection fragment**

```bash
cat > tests/fixtures/extensions/mock/inject/tech-stack.md <<'MD'
This project uses MOCK-TECH-STACK-V1: a fictional stack composed of `mocklang`
0.1, `mockdb`, and the `mocktest` test runner. Use these names verbatim where
relevant — integration tests assert their presence in skill context.
MD
```

- [ ] **Step 5: Validate the fixture loads**

```bash
python3 extensions/lib/load_extensions.py validate tests/fixtures/extensions/mock \
    | grep -q '"name": "mock"' && echo "PASS"
```

Expected: `PASS`.

- [ ] **Step 6: Commit**

```bash
git add tests/fixtures/extensions/mock/
git commit -m "Add mock fixture extension for integration tests"
```

---

## Task 17: Integration test — skills + mock extension

**Files:**
- Create: `tests/extensions/test-skills-with-extension.sh`

- [ ] **Step 1: Write the integration test**

Create `tests/extensions/test-skills-with-extension.sh`:

```bash
#!/usr/bin/env bash
# Integration test: with the mock fixture enabled, EXTENSIONS.md contains
# the expected adapter/hook/injection content, and core skills still parse.

set -uo pipefail

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
REPO_ROOT="$(cd "$SCRIPT_DIR/../.." && pwd)"
FAILED=0
PASSED=0

run_test() {
    local name="$1"; shift
    if "$@"; then
        echo "[PASS] $name"
        PASSED=$((PASSED + 1))
    else
        echo "[FAIL] $name"
        FAILED=$((FAILED + 1))
    fi
}

setup_repo_with_mock() {
    local repo="$1"
    mkdir -p "$repo"
    cat > "$repo/.superpowers.yml" <<YAML
extensions:
  - name: mock
    source: $REPO_ROOT/tests/fixtures/extensions/mock
YAML
}

test_extensions_md_has_adapter() {
    local TMP; TMP=$(mktemp -d)
    setup_repo_with_mock "$TMP/repo"
    HOME="$TMP/home" bash "$REPO_ROOT/extensions/loader.sh" "$TMP/repo"
    grep -q "Adapter: plan" "$TMP/repo/.superpowers/EXTENSIONS.md"
}

test_extensions_md_has_hook() {
    local TMP; TMP=$(mktemp -d)
    setup_repo_with_mock "$TMP/repo"
    HOME="$TMP/home" bash "$REPO_ROOT/extensions/loader.sh" "$TMP/repo"
    grep -q "Hook: after_brainstorm" "$TMP/repo/.superpowers/EXTENSIONS.md" \
        && grep -q "MOCK-AFTER-BRAINSTORM-RAN" "$TMP/repo/.superpowers/EXTENSIONS.md"
}

test_extensions_md_has_injection() {
    local TMP; TMP=$(mktemp -d)
    setup_repo_with_mock "$TMP/repo"
    HOME="$TMP/home" bash "$REPO_ROOT/extensions/loader.sh" "$TMP/repo"
    grep -q "Injection: tech-stack-hints" "$TMP/repo/.superpowers/EXTENSIONS.md" \
        && grep -q "MOCK-TECH-STACK-V1" "$TMP/repo/.superpowers/EXTENSIONS.md"
}

test_skills_still_parse_with_markers() {
    # Sanity: every annotated skill file should still be valid markdown
    # (no broken frontmatter, no missing headers).
    local broken=0
    for skill in writing-plans executing-plans subagent-driven-development \
                 brainstorming requesting-code-review \
                 finishing-a-development-branch using-superpowers; do
        local f="$REPO_ROOT/skills/$skill/SKILL.md"
        if [ ! -f "$f" ]; then broken=$((broken + 1)); continue; fi
        # First non-empty line must start with --- (frontmatter) or # (heading).
        local first
        first=$(awk 'NF { print; exit }' "$f")
        case "$first" in
            "---"|\#*) ;;
            *) broken=$((broken + 1));;
        esac
    done
    [ "$broken" -eq 0 ]
}

test_byte_identical_no_config() {
    # Without a .superpowers.yml, the session-start hook output must be
    # byte-identical to what it was before the loader integration (modulo
    # the new "Project Extensions" paragraph in using-superpowers, which is
    # always present). We assert that no EXTENSIONS.md is created in the
    # zero-config case.
    local TMP; TMP=$(mktemp -d)
    mkdir -p "$TMP/repo" "$TMP/home"
    HOME="$TMP/home" bash "$REPO_ROOT/extensions/loader.sh" "$TMP/repo"
    [ ! -f "$TMP/repo/.superpowers/EXTENSIONS.md" ]
}

run_test "EXTENSIONS.md contains plan adapter section" test_extensions_md_has_adapter
run_test "EXTENSIONS.md contains after_brainstorm hook section" test_extensions_md_has_hook
run_test "EXTENSIONS.md contains tech-stack-hints injection section" test_extensions_md_has_injection
run_test "Annotated skills still parse as markdown" test_skills_still_parse_with_markers
run_test "Zero-config produces no EXTENSIONS.md (byte-identical behavior)" test_byte_identical_no_config

echo ""
echo "Results: $PASSED passed, $FAILED failed"
exit $FAILED
```

- [ ] **Step 2: Make executable and run**

```bash
chmod +x tests/extensions/test-skills-with-extension.sh
bash tests/extensions/test-skills-with-extension.sh
```

Expected: `Results: 5 passed, 0 failed`. Exit code 0.

- [ ] **Step 3: Commit**

```bash
git add tests/extensions/test-skills-with-extension.sh
git commit -m "Add integration tests for mock-fixture extension + skill markers"
```

---

## Task 18: Author guide for extensions

**Files:**
- Create: `extensions/README.md`

- [ ] **Step 1: Write the author guide**

Create `extensions/README.md`:

```markdown
# Authoring Superpowers Extensions

A superpowers extension is a directory containing a manifest (`extension.yml` or
`extension.md` with YAML frontmatter) plus one or more markdown fragments
describing storage adapters, lifecycle hooks, or injection points.

Extensions are pure-markdown overlays — they are not compiled and do not run
inside any runtime. The superpowers session-start hook reads them, composes a
single `.superpowers/EXTENSIONS.md` file in the consuming repo, and the
superpowers agent reads that file at session start. Adapter operations and hook
steps are markdown instructions the agent follows by invoking CLI tools (and
sometimes editing files) directly.

## Layout

```
your-extension/
├── extension.yml           # or extension.md with YAML frontmatter
├── README.md
├── adapters/
│   └── plan.md             # one file per adapter, type ∈ {plan, spec, task, note}
├── hooks/
│   └── after-brainstorm.md # one file per lifecycle hook
└── inject/
    └── tech-stack.md       # one file per injection point
```

## Manifest

See `extensions/schema/extension.schema.md` for the full schema. Minimum:

```yaml
name: my-extension
version: 0.1.0
description: One-line summary.
adapters:
  - type: plan
    instructions: adapters/plan.md
```

At least one of `adapters`, `hooks`, or `injection_points` is required.

## Storage Adapter Instructions

An adapter fragment is read verbatim into `EXTENSIONS.md`. Write it as if
explaining to a skilled engineer who knows the underlying CLI but does not
know your project. Document each operation in the typed contract for that
artifact type:

- `plan`: `save_plan`, `load_plan`, `list_plans`, `update_task_status`
- `spec`: `save_spec`, `load_spec`, `list_specs`
- `task`: `save_task`, `update_task`, `list_tasks`
- `note`: `save_note`, `load_note` (generic catch-all)

For each operation, document:

1. The exact CLI invocation, including all flags.
2. Inputs the operation expects (slug, content, meta).
3. Outputs the operation returns (id, content, list rows).
4. Any error paths the agent should handle.

## Lifecycle Hooks

Recognized events: `before_brainstorm`, `after_brainstorm`, `before_plan_write`,
`after_plan_write`, `before_task_execute`, `after_task_execute`,
`before_implementation`, `after_implementation`. A hook fragment describes
exactly what the agent should do at that point. Keep hooks side-effect-scoped
and idempotent where possible.

## Injection Points

Recognized initial points: `tech-stack-hints`, `project-conventions`,
`review-checklist-additions`, `commit-message-extras`. An injection fragment is
plain context — facts, rules, conventions — that gets inlined into a skill at
the marked location.

## Distribution

- Pin tags or commit SHAs for reproducibility (`source: github.com/owner/repo@v0.1.0`).
- Declare every required CLI binary in `requires.cli`. If any binary is missing
  on PATH at session start, the loader logs a warning and skips the extension —
  the session continues with default behavior.
- Treat each version as a published interface. Breaking changes go in major
  version bumps.
```

- [ ] **Step 2: Commit**

```bash
git add extensions/README.md
git commit -m "Add extension author guide"
```

---

## Task 19: User guide for enabling extensions

**Files:**
- Create: `docs/extensions.md`

- [ ] **Step 1: Write the user guide**

Create `docs/extensions.md`:

```markdown
# Using Superpowers Extensions

Superpowers extensions let you augment the default skills without forking them.
An extension can:

- Replace where plans, specs, and tasks are stored (e.g. swap markdown files for
  an issue tracker like beads).
- Inject project-specific context (tech-stack hints, conventions, review
  checklist items, commit-message rules) into the right skill at the right
  moment.
- Insert extra steps at lifecycle events (e.g. run a knowledge-graph indexer
  after brainstorming).

## Enabling an extension

Create `.superpowers.yml` in the root of your repo:

```yaml
extensions:
  - name: beads
    source: github.com/example/superpowers-beads@v0.1.0
  - name: techstack
    source: ./.superpowers/local-techstack
```

For per-user defaults that apply across all your repos, create
`~/.superpowers/config.yml` with the same shape. If both files reference an
extension by the same `name`, the repo's `.superpowers.yml` wins.

### Source forms

- `github.com/<owner>/<repo>[@<ref>]` — cloned and cached under
  `~/.superpowers/cache/`. Pinned refs (tags, commit SHAs) are immutable;
  branch refs are refetched once per session.
- Absolute or `~`-prefixed path — used directly.
- Relative path — resolved relative to the config file that declared it.

### Required CLI binaries

Each extension declares the binaries it depends on (e.g. `bd` for beads). If a
binary is missing on PATH, the loader logs a warning and skips that extension.
Other extensions continue to load.

## What happens at session start

1. The session-start hook reads `~/.superpowers/config.yml` and
   `<repo>/.superpowers.yml`.
2. Each declared extension is resolved, validated, and recorded.
3. The loader composes `<repo>/.superpowers/EXTENSIONS.md` listing every active
   adapter, hook, and injection point along with the inlined instructions for
   each.
4. The `using-superpowers` bootstrap reads `EXTENSIONS.md` and treats its
   content as authoritative overrides for default skill behavior.

`.superpowers/EXTENSIONS.md` and `.superpowers/cache/` are generated and should
be gitignored (the superpowers repo's own `.gitignore` already excludes them).

## Disabling an extension

Remove the entry from `.superpowers.yml` (or `~/.superpowers/config.yml`). With
no configured extensions, superpowers behavior is byte-identical to the default.

## Writing your own extension

See `extensions/README.md` in the superpowers repo for the author guide.
```

- [ ] **Step 2: Commit**

```bash
git add docs/extensions.md
git commit -m "Add user guide for enabling superpowers extensions"
```

---

## Task 20: Update README and release notes

**Files:**
- Modify: `README.md` (add one paragraph linking to extensions)
- Modify: `RELEASE-NOTES.md` (add a new section)

- [ ] **Step 1: Locate the right insertion point in README.md**

```bash
grep -n "^## " README.md | head -20
```

Pick the section after which a "Extensions" subsection fits naturally (typically after the "Skills" overview).

- [ ] **Step 2: Patch README.md**

Add a new section after the chosen insertion point:

```markdown
## Extensions

Superpowers supports project-level extensions that can swap storage backends
(plans, specs, tasks), inject project-specific context, and insert pipeline
steps without forking skill content. See [`docs/extensions.md`](docs/extensions.md)
to enable extensions in your repo, or [`extensions/README.md`](extensions/README.md)
to author one.

```

- [ ] **Step 3: Patch RELEASE-NOTES.md**

Prepend a new entry at the top of `RELEASE-NOTES.md`:

```markdown
## Unreleased

### Added

- Extension API (`extensions/`, `docs/extensions.md`). Projects can declare
  extensions in `.superpowers.yml` (or `~/.superpowers/config.yml`) to swap
  storage backends, inject context, and insert pipeline steps. With no
  configured extensions, behavior is unchanged.

```

- [ ] **Step 4: Verify**

```bash
grep -q "^## Extensions" README.md && echo "PASS readme"
grep -q "Extension API" RELEASE-NOTES.md && echo "PASS release notes"
```

Expected: `PASS readme`, `PASS release notes`.

- [ ] **Step 5: Commit**

```bash
git add README.md RELEASE-NOTES.md
git commit -m "Document extension API in README and release notes"
```

---

## Task 21: Full-suite verification

**Files:** (none — verification only)

- [ ] **Step 1: Run the loader unit tests**

```bash
bash tests/extensions/test-loader.sh
```

Expected: `Results: 7 passed, 0 failed`.

- [ ] **Step 2: Run the integration tests**

```bash
bash tests/extensions/test-skills-with-extension.sh
```

Expected: `Results: 5 passed, 0 failed`.

- [ ] **Step 3: Run any pre-existing test scripts to confirm no regression**

```bash
ls tests/claude-code/*.sh
```

If `tests/claude-code/run-skill-tests.sh` exists, invoke it (skip it if it requires the `claude` CLI which is not present in this environment):

```bash
if [ -x tests/claude-code/run-skill-tests.sh ] && command -v claude >/dev/null 2>&1; then
    bash tests/claude-code/run-skill-tests.sh
else
    echo "skipping claude-CLI-dependent tests (claude not on PATH or runner missing)"
fi
```

- [ ] **Step 4: Confirm no untracked or dirty files**

```bash
git status --short
```

Expected: empty output. If anything is dirty, commit it under a focused message before moving on.

- [ ] **Step 5: Final commit (no-op safety)**

This step is a verification gate, not a code change. If everything is clean, no commit is needed. If anything was committed in Step 4, it ships in this task.

---

> **PR 2 boundary.** After Task 21, both PRs' worth of code is on the branch:
> Tasks 1–11 form the additive loader (PR 1); Tasks 12–21 add the skill
> annotations, fixture, integration tests, and docs (PR 2). The branch is
> ready for submission to upstream as two stacked PRs (or as one combined
> PR if the maintainers prefer).
