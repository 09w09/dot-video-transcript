#!/bin/zsh
# No Homebrew, model, connected assistant or login required.
set -euo pipefail
cd "${0:A:h:h}"
tmp=$(mktemp -d -t video-install)
trap 'rm -rf -- "$tmp"' EXIT
export HOME="$tmp/模拟 Mac & 家目录"
mkdir "$HOME"
unset CODEX_HOME CLAUDE_CONFIG_DIR

reject() {
  if zsh install.command "$@" </dev/null > "$tmp/log" 2>&1; then
    print -u2 "Unexpected installer success: $*"
    exit 1
  fi
}
zsh install.command --help >/dev/null
reject --target unknown
reject --target cli --target claude
reject --skills-dir relative
reject --setup --offline
reject --unknown
reject --target
reject --check --setup
# Keep the source-protection regression check isolated from this checkout.
mkdir "$tmp/checkout"
cp install.command "$tmp/checkout/"
cp -R video-transcript examples "$tmp/checkout/"
(cd "$tmp/checkout" && reject --skills-dir "$PWD")
[[ -f "$tmp/checkout/video-transcript/Sources/main.swift" ]]
reject --check
[[ ! -e "$HOME/.cache/whisper" && ! -e "$HOME/.agents" ]]
# An invalid model must not be overwritten, even if all external tools are available.
mkdir -p "$HOME/.cache/whisper"
print 'not a model' > "$HOME/.cache/whisper/ggml-small.bin"
reject --check
grep -q '模型校验失败' "$tmp/log"
grep -qx 'not a model' "$HOME/.cache/whisper/ggml-small.bin"

# New Codex users and legacy installs have separate discovery locations.
zsh install.command </dev/null > "$tmp/log"
fresh="$HOME/.agents/skills/video-transcript"
[[ -x "$fresh/scripts/read-video" && ! -e "$HOME/.codex" && ! -e "$HOME/Movies" ]]
grep -Fq '下午有雷雨' "$tmp/log"
grep -Fq 'zsh install.command --target codex --setup' "$tmp/log"
mv "$HOME/.agents" "$HOME/.codex"
zsh install.command --offline
[[ ! -e "$fresh" && -x "$HOME/.codex/skills/video-transcript/scripts/read-video" ]]
print 'Passed environment preflight, offline demo and legacy Codex discovery.'

export CODEX_HOME="$tmp/模拟 Mac & Codex"
target="$CODEX_HOME/skills/video-transcript"
cli="$target/scripts/read-video"
mkdir -p "$target"
print 'unrelated' > "$target/SKILL.md"
reject --offline
grep -qx unrelated "$target/SKILL.md"

# Upgrade from a previous install. The backup must not be discoverable as a skill.
cp video-transcript/SKILL.md "$target/"
print 'old' > "$target/previous"
zsh install.command --target codex
old=("$CODEX_HOME"/skill-backups/video-transcript-*/previous(N))
(( ${#old} == 1 ))
grep -qx old "$old[1]"
[[ -x "$cli" ]]
cmp video-transcript/SKILL.md "$target/SKILL.md"
installed=("$target"/**/*(D.))
(( ${#installed} == 2 ))
zsh tests/dot.zsh "$cli"
zsh tests/check.zsh "$cli"

# Every integration shares the same default archive, even with a custom HOME.
zsh install.command --target claude --offline
claude="$HOME/.claude/skills/video-transcript"
cmp "$target/SKILL.md" "$claude/SKILL.md"
first=$("$claude/scripts/read-video" --agent --offline --file examples/demo.srt)
[[ "$first" == "$HOME"/Movies/VideoTranscript/*/transcript.txt && -s "$first" ]]
[[ $("$cli" --dot --offline --file examples/demo.srt) == "$first" ]]

other="$tmp/custom skills & 示例"
zsh install.command --skills-dir "$other" > "$tmp/log"
cmp "$target/SKILL.md" "$other/video-transcript/SKILL.md"
[[ -x "$other/video-transcript/scripts/read-video" ]]
grep -Fq -- "--skills-dir ${(q)other} --setup" "$tmp/log"

standalone="$HOME/.local/bin/read-video"
mkdir -p "${standalone:h}"
print 'another command' > "$standalone"
reject --target cli
grep -qx 'another command' "$standalone"
mv "$standalone" "$tmp/original"
zsh install.command --target cli --offline
[[ -x "$standalone" && ! -e "$HOME/.local/libexec/video-transcript/SKILL.md" ]]
"$standalone" --offline --file examples/demo.srt > "$tmp/out.json"
[[ $(plutil -extract cached raw -o - "$tmp/out.json") == true ]]
[[ $(plutil -extract txt raw -o - "$tmp/out.json") == "$first" ]]
print 'Passed Claude Code, custom skills directory and independent CLI installation.'

# The source skill can also be installed by copying the subdirectory alone.
cp -R video-transcript "$tmp/source"
zsh "$tmp/source/scripts/build.zsh"
zsh tests/dot.zsh "$tmp/source/scripts/read-video"
print 'Passed isolated installation, update, two-file layout and standalone source build.'
