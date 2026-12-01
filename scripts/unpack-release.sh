#!/usr/bin/env bash
# Usage: unpack-release.sh <archive.tar.gz> <target-dir>
# Unpacks a git-archive tarball into target-dir (replaces content, keeps nothing else).
set -euo pipefail
archive="$1"; target="$2"
tmp="$(mktemp -d)"
tar -xzf "$archive" -C "$tmp"
src="$(find "$tmp" -mindepth 1 -maxdepth 1 -type d | head -n1)"
rm -rf "$target"
mv "$src" "$target"
rm -rf "$tmp"
echo "Unpacked $archive -> $target"
