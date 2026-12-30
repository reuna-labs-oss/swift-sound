#!/bin/sh
# Install the pinned SAW, with its solvers, where toolchain.lock expects it.
set -eu
[ "$(uname -s)" != Linux ] || exec "$(dirname "$0")/fetch-linux.sh" saw
cd "$(dirname "$0")/.."
get() { sed -n "/^\[saw\]/,/^\[/s/^$1 = \"\(.*\)\"/\1/p" toolchain.lock; }
dest="$HOME/.cache/swift-sound/saw-1.6"
[ -x "$dest/bin/saw" ] && { echo "$dest"; exit 0; }
tmp=$(mktemp -d); trap 'rm -rf "$tmp"' EXIT
curl -sSL --fail --proto '=https' -o "$tmp/saw.tgz" "$(get url)"
echo "$(get sha256)  $tmp/saw.tgz" | shasum -a 256 -c -
mkdir -p "$dest"
tar xzf "$tmp/saw.tgz" -C "$dest" --strip-components 1
echo "$dest"
