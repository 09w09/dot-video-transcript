#!/bin/zsh
# Non-interactive calls without flags retain the offline Codex install.
set -euo pipefail
cd "${0:A:h}"
umask 077

usage() {
  cat <<'HELP'
用法  zsh install.command [--target codex|claude|cli | --skills-dir 绝对路径] [--offline | --setup]
      zsh install.command --check

  --target codex    Codex 个人技能，兼容已有的 CODEX_HOME 安装（默认）
  --target claude   Claude Code 个人技能，安装到 ~/.claude/skills
  --target cli      独立命令 ~/.local/bin/read-video，不安装技能
  --skills-dir DIR  其他助手的技能父目录，自动添加 video-transcript 子目录
  --offline         仅编译和安装，可直接导入本地字幕（默认）
  --setup           用 Homebrew 补齐工具，下载并校验缺少的模型（约 465 MiB）
  --check           只检查构建环境和完整转写依赖，不安装
  -h, --help        显示帮助

在终端不加参数运行可按提示选择。指定任一选项时不再询问。
HELP
}

fail() { print -ru2 -- "$1"; exit 1; }
invalid() { print -ru2 -- "$1"; usage >&2; exit 2; }

if (( $# == 0 )) && [[ -t 0 && -t 1 ]]; then
  print 'Video Transcript · 请选择安装位置'
  print '  1  Codex（默认）    2  Claude Code    3  独立命令行'
  read -r 'choice?输入编号并回车，按 Ctrl-C 取消 > '
  case "$choice" in
    1|'') set -- --target codex ;;
    2) set -- --target claude ;;
    3) set -- --target cli ;;
    *) invalid '请输入 1、2 或 3。' ;;
  esac
  print '完整安装会用 Homebrew 补齐依赖，首次下载约 465 MiB 的模型。'
  print '离线安装仅编译工具，已有依赖仍可使用。'
  read -r 'answer?要完整安装吗？[y/N] '
  case ${answer:l} in
    y|yes) set -- "$@" --setup ;;
    n|no|'') set -- "$@" --offline ;;
    *) invalid '请输入 y 或 n。' ;;
  esac
fi

platform=''
mode=''
while (( $# )); do
  case "$1" in
    --help|-h) usage; exit 0 ;;
    --check)
      [[ $# == 1 && -z $platform && -z $mode ]] || invalid '请单独使用 --check。'
      exec /bin/zsh setup.zsh --check ;;
    --setup|--offline)
      [[ -z $mode ]] || invalid '请选择一种安装方式。'
      mode=$1 ;;
    --target|--skills-dir)
      [[ -z $platform && $# -ge 2 ]] || invalid '请指定一个安装位置。'
      if [[ $1 == --skills-dir ]]; then
        [[ $2 == /* ]] || invalid '--skills-dir 需要绝对路径。'
        platform=custom
        skills=${2:a}
      else
        [[ $2 == (codex|claude|cli) ]] || invalid "未知安装目标 $2"
        platform=$2
      fi
      shift ;;
    *) invalid "未知选项 $1" ;;
  esac
  shift
done

platform=${platform:-codex}
backup=''
new_link=''
case "$platform" in
  codex)
    # Keep upgrading legacy installs in place instead of creating duplicate skills.
    base="${CODEX_HOME:-$HOME/.agents}"
    if [[ -z ${CODEX_HOME:-} && ! -e "$base/skills/video-transcript" &&
          -f "$HOME/.codex/skills/video-transcript/SKILL.md" ]]; then
      base="$HOME/.codex"
    fi
    skills="$base/skills" ;;
  claude) skills="${CLAUDE_CONFIG_DIR:-$HOME/.claude}/skills" ;;
  cli) skills="$HOME/.local/libexec" ;;
esac
[[ $skills == /* ]] || fail '安装目录必须是绝对路径，请检查 HOME、CODEX_HOME 或 CLAUDE_CONFIG_DIR。'
target="$skills/video-transcript"
[[ ! $target -ef "$PWD/video-transcript" ]] || fail '请选择助手的技能父目录，不能覆盖项目源码。'
backups="${skills:h}/skill-backups"
entry=scripts/read-video
if [[ $platform == cli ]]; then
  entry=read-video
  backups="$HOME/.local/video-transcript-backups"
  link="$HOME/.local/bin/read-video"
  if [[ -e $link || -L $link ]]; then
    [[ -L $link && $(readlink "$link") == "$target/$entry" ]] || fail "已有其他命令，保留原样。$link"
  fi
fi

if [[ -e $target || -L $target ]]; then
  [[ -d $target && ! -L $target ]] || fail "安装位置被占用。$target"
  if [[ $platform == cli ]]; then
    [[ -L $link && -f "$target/$entry" ]] || fail "已有其他内容，保留原样。$target"
  else
    [[ -f "$target/SKILL.md" && ! -L "$target/SKILL.md" ]] &&
      grep -qx 'name: video-transcript' "$target/SKILL.md" || fail "已有其他内容，保留原样。$target"
  fi
fi

print -r -- "安装位置  $target"
mkdir -p "$skills"
stage=$(mktemp -d "$skills/.video-transcript.XXXXXXXX")
trap 'rm -rf -- "$stage"' EXIT
if [[ $platform != cli ]]; then mkdir "$stage/scripts"; fi
print '正在本机编译 Swift 工具…'
/bin/zsh video-transcript/scripts/build.zsh "$stage/${entry:h}"
if [[ $mode == --setup ]]; then
  /bin/zsh setup.zsh
  "$stage/$entry" --check
fi

# Test the staged binary without touching the user's transcript archive.
demo=$("$stage/$entry" --agent --offline --file examples/demo.srt --output "$stage/demo")
[[ -s $demo ]] || fail '示例字幕导入失败，未安装。'
print '✓ 离线示例通过'
sed -n '2p' "$demo"
rm -rf -- "$stage/demo"
if [[ $platform != cli ]]; then cp video-transcript/SKILL.md "$stage/"; fi

# Keep earlier versions outside discovery. Never replace a different command.
if [[ $platform == cli && ! -L $link ]]; then
  mkdir -p "${link:h}"
  ln -s "$target/$entry" "$link"
  new_link=1
fi
if [[ -d $target ]]; then
  mkdir -p "$backups"
  backup="$backups/video-transcript-${stage:t:e}"
  [[ ! -e $backup && ! -L $backup ]] || fail "备份路径已存在。$backup"
  mv -n "$target" "$backup"
  print -r -- "上一版保留在 $backup"
fi
if ! mv -n "$stage" "$target" || [[ -d $stage ]]; then
  if [[ -n ${backup:-} && ! -e $target ]]; then mv -n "$backup" "$target"; fi
  if [[ -n ${new_link:-} ]]; then unlink "$link"; fi
  fail '安装失败，请检查目标目录权限。'
fi

cli="$target/$entry"
if [[ $platform == cli ]]; then cli=$link; fi
print -r -- "✓ 已安装 $cli"
if [[ $mode != --setup ]] && ! "$cli" --check >/dev/null 2>&1; then
  print '字幕导入可用。完整转写依赖尚未齐备，可在终端运行以下命令补齐。'
  options_for_setup=(--target "$platform")
  if [[ $platform == custom ]]; then options_for_setup=(--skills-dir "$skills"); fi
  print -r -- "  cd ${(q)PWD}"
  print -r -- '  zsh install.command' "${(@q)options_for_setup}" --setup
fi
print '试试随附字幕，第二句的时间码是 [00:04]。'
case "$platform" in
  codex) print -r -- '在 Codex 新对话中发送以下内容。'
         print -r -- '用 $video-transcript 读这份字幕，他们为什么改了出发时间？请附时间码。' "$PWD/examples/demo.srt" ;;
  claude) print '在 Claude Code 中输入以下内容。'
          print -r -- "/video-transcript 他们为什么改了出发时间？请附时间码。$PWD/examples/demo.srt" ;;
  custom) print -r -- "让助手用 video-transcript 技能读取 $PWD/examples/demo.srt" ;;
  cli) print -r -- "  ${(q)cli} --agent --file ${(q)PWD}/examples/demo.srt" ;;
esac
