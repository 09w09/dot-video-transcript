#!/bin/zsh
set -euo pipefail
cli=${1:?Usage: zsh check.zsh /absolute/path/to/cli}
[[ $cli == /* && -x $cli ]] || { print -u2 "Expected executable: $cli"; exit 2; }
tmp=$(mktemp -d -t video-workflow)
trap 'rm -rf -- "$tmp"' EXIT
cd "$tmp"
id=BV1aBC23De45
link="https://www.bilibili.com/video/$id?p=2&t=99"
mkdir "样例 & 字幕"
sub="样例 & 字幕/旅行 [$id] P2.srt"
printf '1\r\n00:00:00,000 --> 00:00:02,200\r\n出发去海边。\r\n\r\n2\r\n00:00:04,000 --> 00:00:06,500\r\n潮水退了。\r\n' > "$sub"
printf 'WEBVTT\n\n00:01.000 --> 00:02.500\n<c>小船靠岸。</c>\n' > "样例 & 字幕/旅行 [$id].vtt"
printf '%s\n' '{"transcription":[{"offsets":{"from":500,"to":2450},"text":"太阳落山。"}]}' > voice.json
printf '回家了。\n' > notes.txt

check() {
  local out=$1 phrase=$2
  shift 2
  "$cli" "$@" --offline --output "$out" --lang zh >/dev/null
  local -a dirs=("$out"/*(N/))
  (( ${#dirs} == 1 ))
  result=$dirs[1]
  grep -Fq "$phrase" "$result/transcript.txt"
  grep -Fq "$phrase" "$result/transcript.md"
  if [[ $out != plain ]]; then grep -Fq "$phrase" "$result/transcript.srt"; fi
}
check timed 潮水退了 --file "$sub" --link "$link"
grep -Fq "$id?p=2&t=4" "$result/transcript.md"
grep -Fq '00:00:04,000 --> 00:00:06,500' "$result/transcript.srt"
printf '保留此行\n' >> "$result/transcript.txt"
"$cli" --file "$sub" --link "$link" --output timed --lang zh >/dev/null
copies=(timed/*/transcript.txt(N))
(( ${#copies} == 2 ))
grep -Fq '保留此行' "$result/transcript.txt"
check matched 潮水退了 --link "$link" --folder "样例 & 字幕"
check vtt 小船靠岸 --link "https://www.bilibili.com/video/$id" --folder "样例 & 字幕"
check json 太阳落山 --file voice.json
grep -Fq '00:00:00,500 --> 00:00:02,450' "$result/transcript.srt"
check plain 回家了 --file notes.txt
[[ ! -e "$result/transcript.srt" ]]
printf '%s\n' '{"body":[{"from":5,"to":7,"content":"我听见潮声。"}]}' > captions.json
check bili 我听见潮声 --file captions.json
check youtube 小船靠岸 --file "样例 & 字幕/旅行 [$id].vtt" --link 'https://youtu.be/Xy_z-A12345?t=80'
grep -Fq 'watch?v=Xy_z-A12345&t=1' "$result/transcript.md"
printf '00:00:03,000 --> 00:00:02,000\n倒序。\n' > bad.srt
printf '[00:01] 这一行缺少结束时间\n' > bad.vtt
printf '这不是字幕\n' > bad.json
printf '再次确认。\n再次确认。\n再次确认。\n再次确认。\n' > repeat.txt
"$cli" --file repeat.txt --output repeated | grep -F '连续重复' >/dev/null
grep -Fq '连续重复' repeated/*/transcript.md
[[ $(grep -Fc '再次确认。' repeated/*/transcript.txt) == 4 ]]
for broken in bad.srt bad.vtt bad.json; do
  if "$cli" --file "$broken" --output failed 2>/dev/null; then
    print -u2 "Unexpected success: $broken"; exit 1
  fi
done
for bad in "https://www.bilibili.com/video/$id?p=3" "https://example.invalid/video/$id"; do
  if "$cli" --link "$bad" --offline --folder "样例 & 字幕" --output failed 2>/dev/null; then
    print -u2 "Unexpected success: $bad"; exit 1
  fi
done
# No network on a miss, even if an old prompt passes the legacy switch too.
if "$cli" --link "$link" --offline --authorized-online --output empty 2>offline.err; then exit 1; fi
grep -q '未联网' offline.err
[[ ! -e empty ]]
"$cli" --link "https://www.bilibili.com/video/$id?p=2&t=13" --output matched | grep -q '"cached" : true'
"$cli" --link "https://www.bilibili.com/video/$id?p=1" --offline --output vtt | grep -q '"cached" : true'
"$cli" --link "https://www.youtube.com/watch?v=Xy_z-A12345" --output youtube | grep -q '"cached" : true'
if "$cli" --link "$link" --offline --output vtt 2>/dev/null; then exit 1; fi
failedFiles=(failed/*(N))
(( ${#failedFiles} == 0 ))
print 'Offline transcript checks passed.'
