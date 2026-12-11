#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
MANIFEST="$SCRIPT_DIR/toolchain-checksums.sha256"
TEMP_BASE="${RUNNER_TEMP:-/tmp}"
STAGE_DIR="$TEMP_BASE/aegis-restore"
DOWNLOADS_DIR="$STAGE_DIR/downloads"
BUILD_DIR="$STAGE_DIR/build"
TOOLS_DIR="$TEMP_BASE/tools"
PYTHON_URL="https://www.python.org/ftp/python/3.15.3/Python-3.15.3.tgz"
BASH_URL="https://ftp.gnu.org/gnu/bash/bash-5.3.tar.gz"
PATCH_BASE_URL="https://ftp.gnu.org/gnu/bash/bash-5.3-patches"

expected_names() {
    printf '%s\n' Python-3.15.3.tgz bash-5.3.tar.gz
    seq -f 'bash53-%03g' 1 20
}

fetch() {
    rm -rf "$STAGE_DIR"
    mkdir -p "$DOWNLOADS_DIR"
    curl -fsSL -o "$DOWNLOADS_DIR/Python-3.15.3.tgz" "$PYTHON_URL"
    curl -fsSL -o "$DOWNLOADS_DIR/bash-5.3.tar.gz" "$BASH_URL"
    local n
    for n in $(seq -f '%03g' 1 20); do
        curl -fsSL -o "$DOWNLOADS_DIR/bash53-$n" "$PATCH_BASE_URL/bash53-$n"
    done
}

verify() {
    local line name count total expected_total
    local format='^[0-9a-f]{64}  [^[:space:]]+$'
    expected_total=$(expected_names | grep -c '')
    total=0
    while IFS= read -r line || [ -n "$line" ]; do
        total=$((total + 1))
        if [[ ! "$line" =~ $format ]]; then
            echo "malformed checksum manifest line: $line" >&2
            return 1
        fi
    done <"$MANIFEST"
    if [ "$total" -ne "$expected_total" ]; then
        echo "checksum manifest entries do not match the expected artifact set" >&2
        return 1
    fi
    while IFS= read -r name; do
        count=$(awk -v n="$name" '$2 == n { c++ } END { print c + 0 }' "$MANIFEST")
        if [ "$count" -ne 1 ]; then
            echo "checksum manifest must list $name exactly once" >&2
            return 1
        fi
    done < <(expected_names)
    (cd "$DOWNLOADS_DIR" && sha256sum --check --strict "$MANIFEST")
}

build() {
    verify
    rm -rf "$BUILD_DIR"
    mkdir -p "$BUILD_DIR" "$TOOLS_DIR"
    tar -xzf "$DOWNLOADS_DIR/Python-3.15.3.tgz" -C "$BUILD_DIR"
    (
        cd "$BUILD_DIR/Python-3.15.3"
        ./configure --prefix="$TOOLS_DIR/python-3.15.3"
        make -j"$(nproc)"
        make install
    )
    if [ -n "${GITHUB_PATH:-}" ]; then
        echo "$TOOLS_DIR/python-3.15.3/bin" >>"$GITHUB_PATH"
    fi
    tar -xzf "$DOWNLOADS_DIR/bash-5.3.tar.gz" -C "$BUILD_DIR"
    (
        cd "$BUILD_DIR/bash-5.3"
        local n
        for n in $(seq -f '%03g' 1 20); do
            patch -p0 <"$DOWNLOADS_DIR/bash53-$n"
        done
        ./configure --prefix="$TOOLS_DIR/bash-5.3.20"
        make -j"$(nproc)"
        make install
    )
}

case "${1:-all}" in
    fetch) fetch ;;
    verify) verify ;;
    build) build ;;
    all)
        fetch
        build
        ;;
    *)
        echo "usage: restore_toolchain.sh [fetch|verify|build|all]" >&2
        exit 2
        ;;
esac
