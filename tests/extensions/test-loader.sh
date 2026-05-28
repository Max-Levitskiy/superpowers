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
    local OUT
    OUT=$(python3 "$REPO_ROOT/extensions/lib/load_extensions.py" validate "$TMP" 2>&1 || true)
    echo "$OUT" | grep -q "must be one of"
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
    local OUT
    OUT=$(python3 "$REPO_ROOT/extensions/lib/load_extensions.py" validate "$TMP" 2>&1 || true)
    echo "$OUT" | grep -q "instructions file not found"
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
