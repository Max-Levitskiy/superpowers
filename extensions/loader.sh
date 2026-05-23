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
