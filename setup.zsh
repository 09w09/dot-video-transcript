#!/bin/zsh
# Check and provision the same locations used by the standalone Swift program.
set -euo pipefail
export PATH=/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin:/usr/sbin:/sbin
if (( $# > 1 )) || [[ ${1:-} != (""|--check) ]]; then
  print -u2 '用法  zsh setup.zsh [--check]'
  exit 2
fi
model="$HOME/.cache/whisper/ggml-small.bin"
sha=1be3a9b2063867b937e64e2ec7483364a79917e157fa98c5d94b5c1fffea987b
verify() {
  local result
  result=$(/usr/bin/shasum -a 256 < "$1") && [[ ${result%% *} == "$sha" ]]
}
missing=()
for name in yt-dlp ffmpeg whisper-cli; do
  if ! command -v "$name" >/dev/null; then
    missing+=("${name/whisper-cli/whisper.cpp}")
  fi
done

# Verify before changing any dependencies. Never replace a mismatched model.
has_model=0
if [[ -e $model || -L $model ]]; then
  if [[ ! -f $model ]] || ! verify "$model"; then
    print -ru2 -- "模型校验失败，未覆盖。请检查 $model 或离线安装后用 --model 指定其他模型。"
    exit 1
  fi
  has_model=1
  print '✓ Whisper small 模型校验通过。'
fi

if [[ ${1:-} == --check ]]; then
  if [[ $OSTYPE != darwin* ]] || ! /usr/bin/xcrun --find swiftc >/dev/null 2>&1; then
    print -u2 '需要 Mac 和 Swift。请运行 xcode-select --install 并等安装完成。'
    exit 1
  fi
  print '✓ Swift 可用，可离线安装并导入字幕。'
  if (( ${#missing} )); then
    print "缺少工具  ${missing[*]}"
    command -v brew >/dev/null || print '如需自动补装工具，请先安装 Homebrew（https://brew.sh/）。'
  else
    print '✓ 已找到 yt-dlp、FFmpeg 和 whisper-cli。'
  fi
  if (( ! has_model )); then print '缺少 Whisper small 多语言模型（约 465 MiB）。'; fi
  if (( ${#missing} || ! has_model )); then
    print '运行 zsh install.command 可选择完整安装或离线安装。'
    exit 1
  fi
  exit 0
fi

if (( ${#missing} )); then
  if ! command -v brew >/dev/null; then
    print -u2 "请先安装 Homebrew (https://brew.sh) 或自行安装 ${missing[*]}，再重试。"
    print -u2 '只需导入字幕时，可以将 --setup 换为 --offline。'
    exit 1
  fi
  print "正在通过 Homebrew 安装  ${missing[*]}"
  brew install "${missing[@]}"
fi

if (( has_model )); then exit 0; fi
mkdir -p "${model:h}"
tmp=$(mktemp "$model.XXXXXXXX")
trap 'rm -f -- "$tmp"' EXIT
print '下载 Whisper small 多语言模型（约 465 MiB）…'
/usr/bin/curl -q --fail --location --proto '=https' --retry 2 --output "$tmp" \
  'https://huggingface.co/ggerganov/whisper.cpp/resolve/main/ggml-small.bin' || {
  print -u2 '模型下载失败。请检查网络后重试，或用 --offline 安装后通过 --model 指定本地模型。'
  exit 1
}
verify "$tmp" || { print -u2 '模型校验失败，未安装。'; exit 1; }
# Create the final name only if it is still missing.
ln "$tmp" "$model"
