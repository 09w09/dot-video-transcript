#!/bin/zsh
# Run with zsh tests/routing.zsh [path/to/whisper.cpp/jfk.wav].
# Only yt-dlp is stubbed. FFmpeg, whisper-cli and the local small model are real.
set -euo pipefail
src=${0:A:h:h}/video-transcript/Sources
sample=${1:-}
if [[ -z $sample ]]; then
  for p in /{opt/homebrew,usr/local}/opt/{whisper-cpp,whisper.cpp}; do
    if [[ -f "$p/share/whisper.cpp/jfk.wav" ]]; then sample="$p/share/whisper.cpp/jfk.wav"; break; fi
  done
fi
[[ -f "$sample" ]] || { print -u2 "Please pass whisper.cpp's jfk.wav as the first argument."; exit 2; }
tmp=$(mktemp -d /private/tmp/video-routing.XXXXXXXX)
trap 'rm -rf -- "$tmp"' EXIT
cp "$sample" "$tmp/jfk.wav"
cp "$src"/*.swift "$tmp/"
cd "$tmp"
mkdir bin
export TMPDIR="$tmp"

# No fallback to a system yt-dlp, even when the stub is missing. Fail closed
# if the Swift lookup changes and the temporary patch no longer applies.
sed -i '' 's@\["/opt/homebrew/bin", "/usr/local/bin", "/usr/bin"\]@(name == "yt-dlp" ? ["'"$tmp"'/bin"] : &)@' Pipeline.swift
grep -Fq "name == \"yt-dlp\" ? [\"$tmp/bin\"]" Pipeline.swift
cat > bin/yt-dlp <<'STUB'
#!/bin/sh
set -eu
root=$(dirname "$0")/..
case " $* " in
  *" --simulate "*)
    echo metadata >> "$root/calls"
    echo '{"title":"Offline XML fixture","duration":11,"subtitles":{"danmaku":[{"ext":"xml"}]}}' ;;
  *" --no-simulate --print after_move:"*)
    echo direct >> "$root/calls"
    cp "$root/jfk.wav" clip.wav
    if [ -f "$root/long-duration" ]; then
      echo '{"title":"Single command","duration":60}'
    else
      echo '{"title":"Single command","duration":11}'
    fi ;;
  *" --format bestaudio"*)
    echo audio >> "$root/calls"
    cp "$root/jfk.wav" clip.wav ;;
  *)
    echo unexpected >> "$root/calls"
    exit 1 ;;
esac
STUB
chmod +x bin/yt-dlp
swiftc -swift-version 5 -module-cache-path "$tmp/cache" *.swift -o read-video

run_test() {
  ./read-video --link "https://www.bilibili.com/video/BV1aBC23De45?t=99" --lang en --output "$tmp/library" "$@"
}
field() { /usr/bin/plutil -extract "$2" raw -o - "$1"; }
if run_test --offline > miss.json 2> miss.log; then
  print -u2 'Expected an offline cache miss.'; exit 1
fi
[[ ! -e calls ]]
run_test > first.json
printf 'metadata\naudio\n' > expected
cmp expected calls
[[ $(field first.json cached) == false ]]
for key in audio txt srt md; do [[ -s "$(field first.json "$key")" ]]; done
grep -qi 'country' "$(field first.json txt)"

# Missing model makes an unintended repeat transcription fail.
run_test --model "$tmp/missing-model" > hit.json
[[ $(field hit.json cached) == true && $(field hit.json txt) == $(field first.json txt) ]]
cmp expected calls

run_test --transcribe --offline > retry.json
cmp expected calls
[[ $(field retry.json cached) == false && $(field retry.json txt) != $(field first.json txt) ]]
grep -qi 'country' "$(field retry.json txt)"
print 'Passed offline miss, automatic XML fallback, cache hit and offline re-transcription.'

# The assistant gets metadata with the audio and emits only one file path.
run_assistant() {
  ./read-video --link "https://www.bilibili.com/video/BV1aBC23De45" --lang en --output "$tmp/agent" "$@"
}
run_assistant --agent > handoff 2> session.log
echo direct >> expected
cmp expected calls
[[ ! -s session.log && $(wc -l < handoff) -eq 1 ]]
txt=$(<handoff)
[[ -s "$txt" && -s "${txt:h}/audio.m4a" ]]
grep -qi 'country' "$txt"
for mode in --dot --agent; do
  run_assistant "$mode" --model "$tmp/missing-model" > cached 2> session.log
  cmp expected calls
  cmp handoff cached
  [[ ! -s session.log ]]
done
mv "$txt" "${txt:h}/saved.txt"
run_assistant --dot > recovered 2> session.log
cmp expected calls
[[ ! -s session.log && $(wc -l < recovered) -eq 1 ]]
txt=$(<recovered)
grep -qi 'country' "$txt"
print 'Passed single audio fetch, silent --agent/--dot handoff, cache and archived audio recovery.'


# A partial audio track must be visible to the caller, including on cache hits.
touch "$tmp/long-duration"
./read-video --agent --link "https://www.bilibili.com/video/BV1aBC23De45" --lang en --output "$tmp/partial" > handoff 2> session.log
echo direct >> expected
cmp expected calls
[[ $(wc -l < handoff) -eq 1 && -s "$(cat handoff)" ]]
grep -Fq '解码音轨短于视频' session.log
./read-video --agent --offline --link "https://www.bilibili.com/video/BV1aBC23De45" --output "$tmp/partial" > cached 2> session.log
cmp handoff cached
cmp expected calls
grep -Fq '解码音轨短于视频' session.log
print 'Passed incomplete audio warning and cached warning.'
