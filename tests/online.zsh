#!/bin/zsh
# Opt-in smoke test against two short videos the operator is authorized to process.
# No account cookies, transcript contents or audio are published.
set -euo pipefail
cd "${0:A:h:h}"
[[ $# == 2 && $1 == https://www.bilibili.com/video/* && ( $2 == https://www.youtube.com/watch\?* || $2 == https://youtu.be/* ) ]] || {
  print -u2 'Usage: zsh tests/online.zsh "https://www.bilibili.com/video/..." "https://www.youtube.com/watch?v=..."'
  exit 2
}
cli="$PWD/video-transcript/scripts/read-video"
[[ -x $cli ]] || zsh video-transcript/scripts/build.zsh
tmp=$(mktemp -d -t video-online)
trap 'rm -rf -- "$tmp"' EXIT
field() { /usr/bin/plutil -extract "$2" raw -o - "$1"; }
for url in "$@"; do
  out="$tmp/library"
  "$cli" --agent --link "$url" --output "$out" > "$tmp/handoff"
  [[ $(wc -l < "$tmp/handoff") -eq 1 ]]
  txt=$(<"$tmp/handoff")
  [[ -s "$txt" && -s "${txt:h}/audio.m4a" && -s "${txt:h}/transcript.md" && -s "${txt:h}/transcript.srt" ]]
  "$cli" --offline --link "$url" --output "$out" > "$tmp/hit.json"
  [[ $(field "$tmp/hit.json" cached) == true ]]
  [[ $(field "$tmp/hit.json" method) == '在线音轨 · Whisper' ]]
  [[ $(field "$tmp/hit.json" txt) -ef "$txt" ]]
  (( $(field "$tmp/hit.json" segments) > 0 ))
  print 'Passed real video download, local transcription, artifacts and offline cache reuse.'
done
