#!/usr/bin/env bash
set -euo pipefail
cd -- "$(dirname -- "$0")"
umask 077
echo "DropMix Golden - Offline Linux build"
if [[ $(uname -m) != x86_64 ]]; then
    echo "The bundled Linux tools require an x86-64 computer." >&2
    exit 1
fi
bundle=vendor/java-linux-x64.tar.gz
runtime=.cache/java-linux
echo "202beca00875ca45843103651c24218349bba2a64d08fb29dcf72f700f703b20  $bundle" | sha256sum -c -
mkdir -p "$runtime"
tar -xzf "$bundle" -C "$runtime"
"$runtime/bin/java" -Xmx1024m -Dfile.encoding=UTF-8 builder/Builder.java "$@"
