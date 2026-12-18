#!/usr/bin/env bash
# patsight skill 自检：只查本地环境，不联网、不发请求、不打印 Key 原文。
# 退出码 0 表示可以开始用；非 0 表示有必须先解决的问题。

set -uo pipefail

fail() { printf 'FAIL: %s\n' "$1" >&2; exit 1; }
ok()   { printf 'ok: %s\n' "$1"; }
warn() { printf 'warn: %s\n' "$1" >&2; }

# 1) CLI 在不在，能不能跑
command -v patsight-cli >/dev/null 2>&1 \
  || fail "patsight-cli 不在 PATH 上。优先从 https://github.com/xtalpi-inc/patsight-cli/releases 下载对应平台的包（Windows 的 patsight-cli.exe，macOS/Linux 的 patsight-cli），解压后把可执行文件所在目录加入 PATH；需要 Python 库或本地开发时再 pip install \"git+https://github.com/xtalpi-inc/patsight-cli.git\""

patsight-cli clients >/dev/null 2>&1 \
  || fail "patsight-cli 存在但无法运行，重装后重试"

ok "patsight-cli 可运行"

# 2) 版本对不对。版本约束只在 SKILL.md 的 frontmatter 里写一份，这里按它的字面意思
#    解析上下界，不再抄一个 "0.2" 到脚本里，否则两处迟早对不上。
skill_md="$(dirname "$0")/../SKILL.md"
constraint="$(sed -n 's/.*patsight-cli:[[:space:]]*"\([^"]*\)".*/\1/p' "$skill_md" 2>/dev/null | head -1)"
lower="$(printf '%s' "$constraint" | sed -n 's/.*>=[[:space:]]*\([0-9][0-9.]*\).*/\1/p')"
upper="$(printf '%s' "$constraint" | sed -n 's/.*<[[:space:]]*\([0-9][0-9.]*\).*/\1/p')"

# 先问 CLI 自己（--version）：冻结成单个可执行文件后既没有 shebang 也没有解释器可问。
# 问不到再退回盖子脚本的 shebang 解释器，最后退回 PATH 上的 python。
# 都问不到只是 warn：读不到版本是我们自己的问题，不该拦着用户用。
version="unknown"
first_line() { printf '%s' "$1" | tr -d '\r' | sed -n '1{s/^[[:space:]]*//;s/[[:space:]]*$//;p;}'; }
cli_path="$(command -v patsight-cli)"
raw_version="$("$cli_path" --version 2>/dev/null)" || raw_version=""
raw_version="$(first_line "$raw_version")"
if [ -n "$raw_version" ]; then
  version="${raw_version##* }"
fi
if [ "$version" = "unknown" ]; then
  interp="$(sed -n '1s/^#!//p' "$cli_path" 2>/dev/null)"
  if [ -n "$interp" ]; then
    read -r interp_cmd interp_arg <<EOF
$interp
EOF
    if [ -n "$interp_cmd" ] && [ -x "$interp_cmd" ]; then
      if [ -n "${interp_arg:-}" ]; then
        found="$("$interp_cmd" "$interp_arg" -c 'import patsight_cli; print(patsight_cli.__version__)' 2>/dev/null)"
      else
        found="$("$interp_cmd" -c 'import patsight_cli; print(patsight_cli.__version__)' 2>/dev/null)"
      fi
      found="$(first_line "$found")"
      if [ -n "$found" ]; then
        version="$found"
      fi
    fi
  fi
  if [ "$version" = "unknown" ]; then
    for candidate in python3 python; do
      found="$("$candidate" -c 'import patsight_cli; print(patsight_cli.__version__)' 2>/dev/null)"
      found="$(first_line "$found")"
      if [ -n "$found" ]; then
        version="$found"
        break
      fi
    done
  fi
fi

# awk 逐段数值比较，先补齐到三段，避免 0.2 和 0.2.0 被判成不同。
# 不用 sort -V：macOS 自带的 BSD sort 不认 -V，stdout 为空会让 below 恒为假。
pad() { printf '%s' "$1" | awk -F. '{printf "%s.%s.%s", $1, ($2==""?0:$2), ($3==""?0:$3)}'; }
below() { [ "$(awk -v a="$(pad "$1")" -v b="$(pad "$2")" 'BEGIN { n=split(a, x, "."); m=split(b, y, "."); for (i=1; i<=n; i++) { if (x[i]+0 < y[i]+0) { print 1; exit } if (x[i]+0 > y[i]+0) { print 0; exit } } if (n < m) { for (i=n+1; i<=m; i++) if (y[i]+0 > 0) { print 1; exit } } print 0 }')" = "1" ]; }
is_numeric_version() { case "$1" in ''|.*|*.|*..*|*[!0-9.]*) return 1 ;; esac; [ "$(printf '%s' "$1" | awk -F. '{print NF}')" -le 3 ]; }

if [ -z "$constraint" ]; then
  warn "读不出 $skill_md 里的版本约束，跳过版本检查"
elif [ "$version" = "unknown" ]; then
  warn "取不到版本号，无法确认是否满足 ${constraint}；后续报参数错误时先升级 CLI"
elif ! is_numeric_version "$version"; then
  warn "版本号 $version 无法比较，跳过版本检查"
elif [ -z "$lower" ] && [ -z "$upper" ]; then
  warn "读不出 $constraint 的版本上下界，跳过版本检查"
elif { [ -n "$lower" ] && below "$version" "$lower"; } || { [ -n "$upper" ] && ! below "$version" "$upper"; }; then
  fail "版本 ${version} 不满足 ${constraint}，skills 与 CLI 的参数可能对不上。升级：优先下载最新 release 的可执行文件；需要 Python 库时再 pip install -U \"git+https://github.com/xtalpi-inc/patsight-cli.git\""
else
  ok "版本 ${version}（要求 ${constraint}）"
fi

# 3) Key 在不在、形状对不对。只从环境变量读（不读 .env）：Key 出现在命令行参数里就会进
#    shell 历史，也会被同机的 ps 看到，而这个脚本的说明书里写着不要把 Key 原文露出来。
api_key="${PATSIGHT_API_KEY:-}"
if [ -z "$api_key" ]; then
  fail "没有设置 PATSIGHT_API_KEY。去 PatSight 网页的用户中心创建 Key，然后 export PATSIGHT_API_KEY=\"xak_...\""
fi

case "$api_key" in
  xak_*) ok "Key 形如 xak_…（长度 ${#api_key}）" ;;
  *) fail "PATSIGHT_API_KEY 不是 xak_ 开头，像是别的系统的 token。换成 PatSight 用户中心发的 Key" ;;
esac

printf '\n自检通过。Key 是否真的有效要等第一次真实调用才知道。\n'
