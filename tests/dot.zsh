#!/bin/zsh
# Regression checks for --agent and the legacy --dot alias, including paths with spaces.
set -euo pipefail
cli=${1:A}
tmp=$(mktemp -d -t video-handoff)
trap 'rm -rf -- "$tmp"' EXIT
cd "$tmp"
src="旅行 & 记录.srt"
printf '1\n00:00:01,000 --> 00:00:03,000\n原句仅留在文件里。\n' > "$src"
url='https://www.bilibili.com/video/BV1aBC23De45'
get_path() {
    "$cli" --output "$tmp/资料 库" "$@" > result 2> errors
    [[ ! -s errors && $(wc -l < result) -eq 1 ]]
    txt=$(<result)
    [[ $txt == /*/transcript.txt && -s "$txt" ]]
    grep -q '原句仅留在文件里' "$txt"
}
get_path --agent --link "$url?p=2" --file "$src"
first=$txt
[[ -s "${first:h}/transcript.srt" && -s "${first:h}/.record.json" ]]
mv "$src" hidden.srt
for mode in --agent --dot; do
    get_path "$mode" --link "$url?p=2&t=99" --model /missing --offline
    [[ "$txt" == "$first" ]]
    if "$cli" --output "$tmp/资料 库" "$mode" --link "$url?p=3" --offline > result 2> errors; then exit 1; fi
    [[ ! -s result && -s errors ]]

    # Explicitly supplied media must take precedence over a cached transcript.
    if "$cli" "$mode" --file missing.mov --link "$url?p=2" --output "$tmp/资料 库" > result 2> errors; then
        print -u2 "The cache masked a missing local input."
        exit 1
    fi
    [[ ! -s result && -s errors ]]
done
"$cli" --output "$tmp/资料 库" --link "$url?p=2" --offline > full.json
[[ $(plutil -extract cached raw -o - full.json) == true ]]
[[ $(plutil -extract txt raw -o - full.json) -ef "$first" ]]
print 'Passed path-only handoff, local import, matched cache, offline miss and JSON compatibility.'

touch empty.bin
print 'This is an HTML error page.' > invalid.bin
for model in empty.bin invalid.bin /dev/null "$tmp"; do
    if "$cli" --check --model "$model" > result 2> errors; then
        print -u2 "Invalid model accepted: $model"
        exit 1
    fi
    grep -q '模型不可用' result
done
print 'Passed explicit input precedence and model preflight.'

# The physical spelling can start with /private when the output folder is new.
out="${tmp:A}/new folder"
one=$("$cli" --dot --offline --file hidden.srt --output "$out")
two=$("$cli" --agent --offline --file hidden.srt --output "$out")
[[ "$one" == "$two" && -s "$one" ]]

# A transcript created through the default JSON interface is reusable by either caller.
"$cli" --offline --file hidden.srt --output json-library > fresh.json
[[ $(plutil -extract cached raw -o - fresh.json) == false ]]
for mode in --agent --dot; do
    "$cli" "$mode" --offline --file hidden.srt --output json-library > result 2> errors
    [[ ! -s errors && $(wc -l < result) -eq 1 ]]
    [[ $(<result) -ef $(plutil -extract txt raw -o - fresh.json) ]]
done
print 'Passed shared cache across JSON, --agent and --dot.'

# Path-only handoff must also surface transcript quality warnings on stderr,
# both when creating a document and when retrieving a cached one.
printf 'Repeated sentence.\nRepeated sentence.\nRepeated sentence.\nRepeated sentence.\n' > repetition.txt
for mode in --agent --dot; do
    "$cli" "$mode" --offline --file repetition.txt --output quality-library > result 2> errors
    [[ $(wc -l < result) -eq 1 && -s "$(cat result)" ]]
    grep -Fq '连续重复' errors
done
print 'Passed agent quality warning and cached warning.'
