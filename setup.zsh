#!/bin/zsh
# Opt-in setup for the standard Homebrew locations on Apple Silicon and Intel.
set -euo pipefail
export PATH=/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin:/usr/sbin:/sbin
missing=()
for name in yt-dlp ffmpeg whisper-cli; do
  if ! command -v "$name" >/dev/null; then
    missing+=("${name/whisper-cli/whisper.cpp}")
  fi
done
if (( ${#missing} )); then
  if ! command -v brew >/dev/null; then
    print -u2 "请先安装 Homebrew (https://brew.sh) 或自行安装 ${missing[*]}，再重试。"
    exit 1
  fi
  brew install "${missing[@]}"
fi

model="$HOME/.cache/whisper/ggml-small.bin"
sha=1be3a9b2063867b937e64e2ec7483364a79917e157fa98c5d94b5c1fffea987b
verify() {
  local result
  result=$(/usr/bin/shasum -a 256 < "$1") && [[ ${result%% *} == "$sha" ]]
}
if [[ -e "$model" || -L "$model" ]]; then
  if [[ ! -f "$model" ]] || ! verify "$model"; then
    print -u2 "已有文件与预期的模型不一致，未覆盖。请检查 $model 或使用离线安装和 --model。"
    exit 1
  fi
  print '已验证现有 Whisper small 模型。'
  exit 0
fi
mkdir -p "${model:h}"
tmp=$(mktemp "$model.XXXXXXXX")
trap 'rm -f -- "$tmp"' EXIT
print '下载 Whisper small 多语言模型（约 465 MiB）…'
/usr/bin/curl -q --fail --location --proto '=https' --retry 2 --output "$tmp" \
  'https://huggingface.co/ggerganov/whisper.cpp/resolve/main/ggml-small.bin'
verify "$tmp" || { print -u2 '模型校验失败，未安装。'; exit 1; }
# Create the final name only if it is still missing.
ln "$tmp" "$model"
