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
