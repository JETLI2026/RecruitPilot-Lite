#!/bin/sh
# Identify the installed boss-cli-fork without launching the CLI or touching the browser.
# Only reviewed versions may use version-specific list options.
set -u

if [ "${RECRUIT_TEST_CLI_VERSION+x}" = x ]; then
  version=${RECRUIT_TEST_CLI_VERSION:-}
else
  version=''
  pkg=''
  if command -v boss >/dev/null 2>&1; then
    boss_path=$(command -v boss)
    boss_dir=$(dirname "$boss_path")
    for root in "$boss_dir" "$boss_dir/.." "$boss_dir/lib/node_modules" "$boss_dir/../lib/node_modules"; do
      candidate="$root/node_modules/@viyzhu/boss-cli-fork/package.json"
      if [ -f "$candidate" ]; then pkg=$candidate; break; fi
      candidate="$root/@viyzhu/boss-cli-fork/package.json"
      if [ -f "$candidate" ]; then pkg=$candidate; break; fi
    done
  fi
  if [ -z "$pkg" ] && command -v npm >/dev/null 2>&1; then
    npm_root=$(npm root -g 2>/dev/null | tr -d '\r' | head -1)
    if [ -n "$npm_root" ] && command -v cygpath >/dev/null 2>&1; then
      npm_root=$(cygpath -u "$npm_root" 2>/dev/null || printf '%s' "$npm_root")
    fi
    candidate="$npm_root/@viyzhu/boss-cli-fork/package.json"
    [ -f "$candidate" ] && pkg=$candidate
  fi
  if [ -n "$pkg" ] && command -v node >/dev/null 2>&1; then
    native_pkg=$(cygpath -w "$pkg" 2>/dev/null || printf '%s' "$pkg")
    version=$(node -e "const fs=require('fs');process.stdout.write(String(JSON.parse(fs.readFileSync(process.argv[1],'utf8')).version||''))" "$native_pkg" 2>/dev/null) || version=''
  fi
fi

case "${1:---version}" in
  --version)
    [ -n "$version" ] || exit 3
    printf '%s\n' "$version"
    ;;
  --supported)
    case "$version" in 0.7.2|0.8.13) exit 0 ;; *) exit 3 ;; esac
    ;;
  --list-all-flag)
    case "$version" in
      0.7.2) exit 0 ;;
      0.8.13) printf '%s\n' '--all' ;;
      *) exit 3 ;;
    esac
    ;;
  *)
    echo '用法：cli-support.sh [--version|--supported|--list-all-flag]' >&2
    exit 2
    ;;
esac
