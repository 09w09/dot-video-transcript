#!/bin/zsh
# Regression checks for file-only handoff, including paths with spaces.
set -euo pipefail
cli=${1:A}
tmp=$(mktemp -d -t video-handoff)
trap 'rm -rf -- "$tmp"' EXIT
cd "$tmp"
src="旅行 & 记录.srt"
printf '1\n00:00:01,000 --> 00:00:03,000\n原句仅留在文件里。\n' > "$src"
url='https://www.bilibili.com/video/BV1aBC23De45'
get_path() {
    "$cli" --output "$tmp/资料 库" --dot "$@" > result 2> errors
    [[ ! -s errors && $(wc -l < result) -eq 1 ]]
    txt=$(<result)
    [[ $txt == /*/transcript.txt && -s "$txt" ]]
    grep -q '原句仅留在文件里' "$txt"
}
get_path --link "$url?p=2" --file "$src"
first=$txt
[[ -s "${first:h}/transcript.srt" && -s "${first:h}/.record.json" ]]
mv "$src" hidden.srt
get_path --link "$url?p=2&t=99" --model /missing
[[ "$txt" == "$first" ]]
get_path --link "$url?p=2" --offline
[[ "$txt" == "$first" ]]
if "$cli" --output "$tmp/资料 库" --dot --link "$url?p=3" --offline > result 2> errors; then exit 1; fi
[[ ! -s result && -s errors ]]
"$cli" --output "$tmp/资料 库" --link "$url?p=2" --offline > full.json
[[ $(plutil -extract cached raw -o - full.json) == true ]]
[[ $(plutil -extract txt raw -o - full.json) -ef "$first" ]]
print 'Passed path-only handoff, local import, matched cache, offline miss and JSON compatibility.'

# Explicitly supplied media must take precedence over a cached transcript.
if "$cli" --dot --file missing.mov --link "$url?p=2" --output "$tmp/资料 库" > result 2> errors; then
    print -u2 "The cache masked a missing local input."
    exit 1
fi
[[ ! -s result && -s errors ]]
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
two=$("$cli" --dot --offline --file hidden.srt --output "$out")
[[ "$one" == "$two" && -s "$one" ]]
