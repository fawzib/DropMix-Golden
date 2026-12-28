#!/usr/bin/env bash
set -euo pipefail
cd -- "$(dirname -- "$0")"
umask 077
if [[ $(uname -sm) != "Linux x86_64" ]]; then
    echo 'Use an x86-64 Linux system with glibc.' >&2
    exit 1
fi
for tool in curl tar sha256sum; do
    command -v "$tool" >/dev/null || { echo "Please install $tool first." >&2; exit 1; }
done
export UV_CACHE_DIR="$PWD/.cache/uv" UV_PYTHON_INSTALL_DIR="$PWD/.cache/python"
version=0.11.21
archive="uv-x86_64-unknown-linux-gnu.tar.gz"
dir=".cache/bootstrap/$version"
digest=8c88519b0ef0af9801fcdee419bbb12116bd9e6b18e162ae093c932d8b264050
mkdir -p "$dir"
verify() { echo "$digest  $dir/$archive" | sha256sum --check --status; }
if ! verify 2>/dev/null; then
    echo "Downloading uv $version..."
    curl -fLsS --retry 3 "https://github.com/astral-sh/uv/releases/download/$version/$archive" -o "$dir/$archive"
    verify || { echo 'uv checksum mismatch. Stopping.' >&2; exit 1; }
fi
tar -xzf "$dir/$archive" --strip-components=1 -C "$dir" uv-x86_64-unknown-linux-gnu/uv
exec "$dir/uv" run --frozen --managed-python --python 3.12.13 python -u tools/build.py "$@"
