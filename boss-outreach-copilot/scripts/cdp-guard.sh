#!/bin/sh
# Wrapper liveness is diagnostic only. No PID proves page state or vendor hooks.
quiet=0
[ "${1:-}" != --quiet ] || quiet=1
count=0
for marker in "$HOME"/.boss-cli/.cache/boss-active.d/*; do
  [ -f "$marker" ] || continue
  read -r owner child native < "$marker" || continue
  case "$owner:$child" in :*|*:|*[!0-9:]*) continue ;; esac
  [ "$owner" -gt 1 ] && [ "$child" -gt 1 ] &&
    kill -0 "$owner" 2>/dev/null && kill -0 "$child" 2>/dev/null || continue
  case "$(uname -s)" in
    MINGW*|MSYS*|CYGWIN*)
      [ -n "$native" ] && [ "$(cat "/proc/$child/winpid" 2>/dev/null)" = "$native" ] || continue ;;
  esac
  count=$((count+1))
done
if [ "$count" -ne 1 ]; then
  [ "$quiet" = 1 ] || echo "[cdp-guard] 当前活跃命令 $count 条，无法核实唯一会话，停止额外探测。不要为此重启或换页。"
  exit 3
fi
[ "$quiet" = 1 ] || echo '[cdp-guard] 仅确认一条执行器和子进程存活，未证明页面保护状态。'
exit 0
