#!/bin/sh
# Source only inside a locked read or an existing receipt-aware writer.
cli_bin="${RP216_NATIVE_UNREAD_BIN:-$DIR/../../../RecruitPilot-CLI隔离试验-20261214/prefix/node_modules/.bin}"
cli_bin=$(cd "$cli_bin" 2>/dev/null && pwd) || cli_bin=''
# 2.0.31：分享包/新机器上没有隔离 CLI 目录时，退回 PATH 里的全局 boss（同样要求 0.8.13）。
if [ -z "$cli_bin" ] || [ ! -f "$cli_bin/boss" ]; then
  _global_boss=$(command -v boss 2>/dev/null) || _global_boss=''
  if [ -n "$_global_boss" ]; then
    cli_bin=$(cd "$(dirname "$_global_boss")" 2>/dev/null && pwd) || cli_bin=''
  else
    cli_bin=''
  fi
fi
if [ -z "$cli_bin" ] || [ ! -f "$cli_bin/boss" ] ||
   [ "$(PATH="$cli_bin:$PATH" sh "$DIR/cli-support.sh" --version)" != 0.8.13 ]; then
  echo '未找到审核版 CLI 0.8.13（隔离目录或全局 boss），停止原生未读读取。' >&2
  exit 19
fi
loader="$DIR/cli-native-unread-loader.mjs"
loader=$(cygpath -am "$loader" 2>/dev/null || printf '%s' "$loader")
loader=$(node -p 'require("node:url").pathToFileURL(process.argv[1]).href' "$loader") || exit 19
PATH="$cli_bin:$PATH"
NODE_OPTIONS="${NODE_OPTIONS:-} --import=\"$loader\""
BOSS_RUN_REQUIRE_HEADED=1
BOSS_RUN_WAIT=0
BOSS_RUN_NO_RISKSCAN=0
RP216_STORE=$(cygpath -am "${INBOX_PENDING_FILE:-$DIR/../.throttle/inbox-pending.json}" 2>/dev/null ||
  printf '%s' "${INBOX_PENDING_FILE:-$DIR/../.throttle/inbox-pending.json}")
export PATH NODE_OPTIONS BOSS_RUN_REQUIRE_HEADED BOSS_RUN_WAIT BOSS_RUN_NO_RISKSCAN RP216_STORE
