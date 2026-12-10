#!/usr/bin/env bash

set -u

failures=0

check_exact() {
    if [ "$2" = "$3" ]; then
        echo "OK   $1: $3"
    else
        echo "FAIL $1: expected $2, found ${3:-not found}"
        failures=$((failures + 1))
    fi
}

python_bin="$(command -v python3.15 || true)"
if [ -n "$python_bin" ]; then
    python_version="$("$python_bin" --version 2>/dev/null | awk '{print $2}')"
else
    python_version=""
fi
check_exact "python3.15" "3.15.3" "$python_version"

bash_bin="${AEGIS_BASH:-$HOME/workspace/tools/bash-5.3.20/bin/bash}"
if [ -x "$bash_bin" ]; then
    bash_version="$("$bash_bin" --version | head -1 | sed -E 's/.*version ([0-9]+\.[0-9]+\.[0-9]+).*/\1/')"
else
    bash_version=""
fi
check_exact "bash (pinned build)" "5.3.20" "$bash_version"

if [ "$failures" -gt 0 ]; then
    echo "Toolchain check FAILED: $failures pin(s) not met. See docs/TOOLCHAIN.md."
    exit 1
fi
echo "Toolchain check passed."
