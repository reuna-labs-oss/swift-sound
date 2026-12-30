#!/bin/sh
# Install the pinned Swift toolchain for this user, where toolchain.lock expects it.
set -eu
[ "$(uname -s)" != Linux ] || exec "$(dirname "$0")/fetch-linux.sh" swift
cd "$(dirname "$0")/.."
get() { sed -n "/^\[swift\]/,/^\[/s/^$1 = \"\(.*\)\".*/\1/p" toolchain.lock; }
dest="$HOME/Library/Developer/Toolchains/$(get version).xctoolchain"
[ -x "$dest/usr/bin/swiftc" ] && { echo "$dest"; exit 0; }
tmp=$(mktemp -d); trap 'rm -rf "$tmp"' EXIT
curl -sSL --fail --proto '=https' -o "$tmp/swift.pkg" "$(get url)"
echo "$(get sha256)  $tmp/swift.pkg" | shasum -a 256 -c -
installer -pkg "$tmp/swift.pkg" -target CurrentUserHomeDirectory
[ -x "$dest/usr/bin/swiftc" ]
echo "$dest"
