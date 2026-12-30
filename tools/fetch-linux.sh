#!/bin/sh
# Both Linux archives have a single top-level directory. Install only after the checksum matches.
set -eu
cd "$(dirname "$0")/.."
[ "$(uname -sm)" = "Linux x86_64" ] || { echo 'Linux requires an x86_64 host' >&2; exit 1; }
case "$1" in
    swift) prefix=usr/bin; exe=swiftc ;;
    saw) prefix=bin; exe=saw ;;
    *) exit 2 ;;
esac
tool=$1
get() { sed -n "/^\[linux\.$tool\]/,/^\[/s/^$1 = \"\(.*\)\".*/\1/p" toolchain.lock; }
bin=$(get bin)
case "$bin" in
    \~/.cache/swift-sound/*"/$prefix") dest="$HOME/${bin#\~/}"; dest=${dest%/"$prefix"} ;;
    *) echo 'unexpected Linux install path' >&2; exit 1 ;;
esac
[ -x "$dest/$prefix/$exe" ] && { echo "$dest"; exit 0; }
mkdir -p "$(dirname "$dest")"
tmp=$(mktemp -d "$dest.XXXXXXXX"); trap 'rm -rf "$tmp"' EXIT
curl -fsSL --retry 3 --proto '=https' -o "$tmp/archive" "$(get url)"
echo "$(get sha256)  $tmp/archive" | sha256sum -c -
mkdir "$tmp/tools"
tar xzf "$tmp/archive" -C "$tmp/tools" --strip-components 1
[ -x "$tmp/tools/$prefix/$exe" ]
mv -T "$tmp/tools" "$dest"
echo "$dest"
