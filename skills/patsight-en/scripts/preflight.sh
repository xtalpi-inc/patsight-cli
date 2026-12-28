#!/usr/bin/env bash
# Self-check for the patsight skill: local environment only. No network, no request, and the
# key is never printed. Exit code 0 means you can start using the skill; non-zero means there is
# something to fix first.

set -uo pipefail

fail() { printf 'FAIL: %s\n' "$1" >&2; exit 1; }
ok()   { printf 'ok: %s\n' "$1"; }
warn() { printf 'warn: %s\n' "$1" >&2; }

# 1) Is the CLI there, and does it run
command -v patsight-cli >/dev/null 2>&1 \
  || fail "patsight-cli is not on PATH. Prefer downloading the release package for your platform from https://github.com/xtalpi-inc/patsight-cli/releases (patsight-cli.exe on Windows, patsight-cli on macOS/Linux), extract it, and add its folder to PATH; use pip install \"git+https://github.com/xtalpi-inc/patsight-cli.git\" only when you need the Python library or local development"

patsight-cli clients >/dev/null 2>&1 \
  || fail "patsight-cli exists but cannot run; reinstall and retry"

ok "patsight-cli runs"

# 2) Is the version right. The constraint is written in one place only, the frontmatter of
#    SKILL.md; parse its literal meaning here instead of copying a "0.2" into the script, or the
#    two will disagree sooner or later.
skill_md="$(dirname "$0")/../SKILL.md"
constraint="$(sed -n 's/.*patsight-cli:[[:space:]]*"\([^"]*\)".*/\1/p' "$skill_md" 2>/dev/null | head -1)"
lower="$(printf '%s' "$constraint" | sed -n 's/.*>=[[:space:]]*\([0-9][0-9.]*\).*/\1/p')"
upper="$(printf '%s' "$constraint" | sed -n 's/.*<[[:space:]]*\([0-9][0-9.]*\).*/\1/p')"

# Ask the CLI itself first (--version): once frozen into a single executable there is neither a
# shebang nor an interpreter to ask. Then fall back to the console script's shebang interpreter,
# and finally to the python on PATH. Failing to get a version is only a warning: not being able
# to read it is our problem and must not block the user.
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

# Compare segment by segment with awk, padding to three segments so 0.2 and 0.2.0 are not judged different.
# Not sort -V: macOS ships a BSD sort that does not know -V; its empty stdout made below() always false.
pad() { printf '%s' "$1" | awk -F. '{printf "%s.%s.%s", $1, ($2==""?0:$2), ($3==""?0:$3)}'; }
below() { [ "$(awk -v a="$(pad "$1")" -v b="$(pad "$2")" 'BEGIN { n=split(a, x, "."); m=split(b, y, "."); for (i=1; i<=n; i++) { if (x[i]+0 < y[i]+0) { print 1; exit } if (x[i]+0 > y[i]+0) { print 0; exit } } if (n < m) { for (i=n+1; i<=m; i++) if (y[i]+0 > 0) { print 1; exit } } print 0 }')" = "1" ]; }
is_numeric_version() { case "$1" in ''|.*|*.|*..*|*[!0-9.]*) return 1 ;; esac; [ "$(printf '%s' "$1" | awk -F. '{print NF}')" -le 3 ]; }

if [ -z "$constraint" ]; then
  warn "cannot read the version constraint from $skill_md, skipping the version check"
elif [ "$version" = "unknown" ]; then
  warn "cannot determine the version, so cannot confirm it satisfies $constraint; if argument errors show up later, upgrade the CLI first"
elif ! is_numeric_version "$version"; then
  warn "cannot compare version $version, skipping the version check"
elif [ -z "$lower" ] && [ -z "$upper" ]; then
  warn "cannot read version bounds from $constraint, skipping the version check"
elif { [ -n "$lower" ] && below "$version" "$lower"; } || { [ -n "$upper" ] && ! below "$version" "$upper"; }; then
  fail "version $version does not satisfy $constraint, so the skill and the CLI may disagree on parameters. Prefer the executable from the latest release; use pip install -U \"git+https://github.com/xtalpi-inc/patsight-cli.git\" only when you need the Python library"
else
  ok "version $version (requires $constraint)"
fi

# 3) Is the key present and well formed. Read it from the environment only: a key in a command
#    line ends up in shell history and is visible to ps on the same machine, while this script's
#    own instructions say never to expose the key text.
api_key="${PATSIGHT_API_KEY:-}"
if [ -z "$api_key" ]; then
  fail "PATSIGHT_API_KEY is not set. Create a key in the user center of the PatSight web page, then export PATSIGHT_API_KEY=\"xak_...\""
fi

case "$api_key" in
  xak_*) ok "key looks like xak_… (length ${#api_key})" ;;
  *) fail "PATSIGHT_API_KEY does not start with xak_, so it looks like a token from another system. Replace it with a key issued by the PatSight user center" ;;
esac

printf '\nSelf-check passed. Whether the key really works only shows on the first real call.\n'
