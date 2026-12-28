#!/bin/zsh
# Build in place for a source-only skill, or into the installer's staging directory.
set -euo pipefail
src=${0:A:h:h}/Sources
dest=${1:-${0:A:h}}
if [[ $OSTYPE != darwin* ]] || ! /usr/bin/xcrun --find swiftc >/dev/null 2>&1; then
  print -u2 "需要 Mac 和 Swift 编译器。请先运行 xcode-select --install。"
  exit 1
fi
work=$(mktemp -d "$dest/.build-XXXXXXXX")
trap 'rm -rf -- "$work"' EXIT
/usr/bin/xcrun swiftc -swift-version 5 -O -module-cache-path "$work/cache" "$src"/*.swift -o "$work/read-video"
"$work/read-video" --help >/dev/null
mv -f "$work/read-video" "$dest/read-video"
