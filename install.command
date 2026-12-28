#!/bin/zsh
set -euo pipefail
cd "${0:A:h}"
umask 077
if (( $# > 1 )) || [[ ${1:-} != (""|--setup) ]]; then
  print -u2 "Usage: zsh install.command [--setup]"
  exit 2
fi

base="${CODEX_HOME:-$HOME/.codex}"
[[ $base == /* ]] || { print -u2 'CODEX_HOME 应使用绝对路径。'; exit 1; }
target="$base/skills/video-transcript"
if [[ -e "$target" || -L "$target" ]]; then
  [[ -d "$target" && ! -L "$target" && -f "$target/SKILL.md" ]] &&
    grep -qx 'name: video-transcript' "$target/SKILL.md" || {
      print -u2 "目标已有其他内容，保留原样。$target"
      exit 1
    }
fi
mkdir -p "$base/skills"
stage=$(mktemp -d "$base/.video-transcript.XXXXXXXX")
trap 'if [[ -d "$stage" ]]; then rm -rf -- "$stage"; fi' EXIT
mkdir "$stage/scripts"
cp video-transcript/SKILL.md "$stage/"
print '正在本机编译 Swift 工具…'
/bin/zsh video-transcript/scripts/build.zsh "$stage/scripts"
if [[ ${1:-} == --setup ]]; then
  /bin/zsh setup.zsh
  "$stage/scripts/read-video" --check
fi

# Install only the instructions and executable. Keep earlier versions outside discovery.
if [[ -e "$target" ]]; then
  mkdir -p "$base/skill-backups"
  backup="$base/skill-backups/video-transcript-${stage:t:e}"
  [[ ! -e "$backup" ]] || exit 1
  mv -n "$target" "$backup"
  print "上一版保留在 $backup"
fi
if ! mv -n "$stage" "$target" || [[ -d "$stage" ]]; then
  if [[ -n "${backup:-}" && ! -e "$target" ]]; then mv -n "$backup" "$target"; fi
  exit 1
fi
print "已安装 $target"
if [[ ${1:-} != --setup ]]; then
  "$target/scripts/read-video" --check || print "本机字幕导入已可用。需要完整依赖可运行 zsh install.command --setup。"
fi
