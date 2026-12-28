#!/bin/zsh
# Offline smoke test. No Homebrew, model, connected assistant or login required.
set -euo pipefail
cd "${0:A:h:h}"
tmp=$(mktemp -d -t video-install)
trap 'rm -rf -- "$tmp"' EXIT
export CODEX_HOME="$tmp/模拟 Mac & Codex"
target="$CODEX_HOME/skills/video-transcript"
cli="$target/scripts/read-video"
mkdir -p "$target"
print 'unrelated' > "$target/SKILL.md"
if zsh install.command >/dev/null 2>&1; then print -u2 'Overwrote another skill.'; exit 1; fi
grep -qx unrelated "$target/SKILL.md"

# Upgrade from a previous install. The backup must not be discoverable as a skill.
cp video-transcript/SKILL.md "$target/"
print 'old' > "$target/previous"
zsh install.command
old=("$CODEX_HOME"/skill-backups/video-transcript-*/previous(N))
(( ${#old} == 1 ))
grep -qx old "$old[1]"
[[ -x "$cli" ]]
cmp video-transcript/SKILL.md "$target/SKILL.md"
installed=("$target"/**/*(D.))
(( ${#installed} == 2 ))
zsh tests/dot.zsh "$cli"
zsh tests/check.zsh "$cli"

# The source skill can also be installed by copying the subdirectory alone.
cp -R video-transcript "$tmp/source"
zsh "$tmp/source/scripts/build.zsh"
zsh tests/dot.zsh "$tmp/source/scripts/read-video"
print 'Passed isolated installation, update, two-file layout and standalone source build.'
