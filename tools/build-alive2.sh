#!/bin/sh
# Standalone alive-tv only. No LLVM pass plugin or changes to the Swift toolchain.
set -eu
cd "$(dirname "$0")/.."
rev=913e1556032ee70a9ebf147b5a0c7e10086b7490 # AliveToolkit/alive2 v21.0
dest="$PWD/.sound/alive2"
mkdir -p "$dest"
tmp=$(mktemp -d "$dest/build.XXXXXXXX")
trap 'rm -rf "$tmp"' EXIT
git init -q "$tmp/src"
git -C "$tmp/src" fetch -q --depth 1 https://github.com/AliveToolkit/alive2.git "$rev"
git -C "$tmp/src" checkout -q --detach "$rev"
test "$(git -C "$tmp/src" rev-parse HEAD)" = "$rev"
cmake -S "$tmp/src" -B "$tmp/bin" -G Ninja \
    -DLLVM_DIR="$(llvm-config-21 --cmakedir)" \
    -DBUILD_LLVM_UTILS=ON -DCMAKE_DISABLE_FIND_PACKAGE_hiredis=ON \
    -DCMAKE_BUILD_TYPE=Release -DCMAKE_CXX_FLAGS_RELEASE=-O1
cmake --build "$tmp/bin" --target alive-tv --parallel "${SOUND_JOBS:-2}"
"$tmp/bin/alive-tv" --version
mv "$tmp/bin/alive-tv" "$dest/alive-tv"
