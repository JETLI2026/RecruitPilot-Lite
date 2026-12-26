#!/bin/sh
# boss-exec.sh —— 带「真正生效的超时」的 boss 执行器（2026-09-13 新增）
#
# ── 为什么需要它 ──
# Git Bash 自带的 `timeout` **在 Windows 上杀不掉 node 子进程树**。
#   实测：`timeout 60 boss chat 某人` 超时被判定后，node 进程仍然活着，
#   并一直持有 `~/.boss-cli/.cache/session.lock` → 之后每一条命令都报
#   "Boss session is busy" / 或等待 30s 后失败 → **整批报废**。
#   2026-09-13 两次整批失败（一次 9 条、一次 8 条）都源于此，
#   当时被误判为"某些会话会卡死"。
#
# Windows 的 $! 是 MSYS PID。仅在启动与终止时的 WINPID 一致时调用 taskkill。
# 退出码记录与输出缓冲按调用隔离，不能以 shell 退出推断 CLI 成功。
#
# 用法：
#   sh scripts/boss-exec.sh <超时秒数> <输出文件> <boss 参数...>
# 例：
#   sh scripts/boss-exec.sh 90 _inspect/chats/张三.log chat 张三
#
# 退出码：0=成功；124=超时，系统终止命令成功且外层已退出、无锁（结果未知，勿自动重试）；
#         125=无法确认进程已终止或仍有占用锁，先人工查；
#         其余=命令自身退出码。
set -u
DIR=$(cd "$(dirname "$0")" && pwd)
RUN="$DIR/boss-run.sh"

LIMIT="${1:-90}"; shift
OUT="${1:-/dev/null}"; shift
[ $# -gt 0 ] || { echo "用法: boss-exec.sh <超时秒> <输出文件> <boss 参数...>" >&2; exit 2; }
CMD="${1:-}"

# ⚠️ node 必须拿到 Windows 原生路径（`C:/...`）——Git Bash 的 `/c/...` 它读不懂，会静默失败。
to_win_path() { cygpath -w "$1" 2>/dev/null || printf '%s' "$1"; }

# 风控关键词：唯一来源在 risk-pattern.sh，这里留一份同样的兜底值
# （万一那个文件没随包拷过去，宁可保留旧行为，也不能变成"扫不到=不锁"）
# 唯一来源在 risk-pattern.sh；只从终端错误/诊断行取证。
# 规则缺失时拒绝执行；不能退回整份宽扫，否则会把候选人简历误当风控。
if [ ! -f "$DIR/risk-pattern.sh" ]; then
  echo '缺少风控证据判定规则 scripts/risk-pattern.sh，已停手。' >&2
  exit 2
fi
. "$DIR/risk-pattern.sh" || exit 2
command -v platform_error_hit >/dev/null 2>&1 || { echo '风控证据判定函数不可用，已停手。' >&2; exit 2; }

# ── 账号闸（2026-12-21，2.0.26）：写命令启动 CLI 前先查账号级风控熔断 ──
# 直连浏览器的调试脚本已有同一账号闸；boss-exec 是所有 CLI 命令的咽喉，
# 这里给写命令（send/action/greet）补一道硬闸：锁存中直接手跑 boss-exec 也拒绝启动 CLI，
# 不再碰平台页面。只读命令（list/chat/recommend 等）不拦。无豁免开关，解除只走人工 riskblock clear。
case "${1:-}" in
  send|action|greet)
    if ! sh "$DIR/throttle.sh" riskblock show >/dev/null 2>&1; then
      echo '[闸] 账号处于风控熔断锁存状态，已拒绝执行写命令（send/action/greet）。' >&2
      echo '     确认平台恢复后由人工执行：sh scripts/throttle.sh riskblock clear' >&2
      exit 42
    fi ;;
esac

native_pid() {
  case "$1" in ''|*[!0-9]*|0|1) return 1 ;; esac
  _win=$(cat "/proc/$1/winpid" 2>/dev/null) || return 1
  case "$_win" in ''|*[!0-9]*|0|1) return 1 ;; esac
  printf '%s' "$_win"
}

kill_tree() {
  case "$os" in
    MINGW*|MSYS*|CYGWIN*)
      [ -n "$original" ] && [ "$(native_pid "$1")" = "$original" ] &&
        kill -0 "$1" 2>/dev/null || return 1
      MSYS_NO_PATHCONV=1 taskkill /F /T /PID "$original" >/dev/null 2>&1 ;;
    *)
      # No verified process tree on this platform. Report unknown.
      kill -TERM "$1" 2>/dev/null
      return 1 ;;
  esac
}

# MSYS 的进程父子关系与 Windows 进程树并不总一致（2026-12-20：超时后 taskkill /T 没带走的
# node 子进程又活了约 3 分钟，期间一直持有 session.lock）。按 ps 的 MSYS 父子链补杀一遍。
descendant_pids() {
  ps -ef 2>/dev/null | awk -v root="$1" '
    NR > 1 && $2 ~ /^[0-9]+$/ && $3 ~ /^[0-9]+$/ { kids[$3] = kids[$3] " " $2 }
    END {
      q[1] = root; seen[root] = 1; n = 1
      for (i = 1; i <= n; i++) {
        print q[i]
        m = split(kids[q[i]], a, " ")
        for (j = 1; j <= m; j++) if (a[j] != "" && !(a[j] in seen)) { seen[a[j]] = 1; q[++n] = a[j] }
      }
    }'
}
kill_descendants() {
  for _kd_p in $(descendant_pids "$1"); do
    [ "$_kd_p" = "$1" ] && continue
    _kd_w=$(cat "/proc/$_kd_p/winpid" 2>/dev/null) || _kd_w=''
    case "$_kd_w" in
      ''|*[!0-9]*) ;;
      *) MSYS_NO_PATHCONV=1 taskkill /F /PID "$_kd_w" >/dev/null 2>&1 ;;
    esac
    kill -9 "$_kd_p" >/dev/null 2>&1
  done
  return 0
}
# 0=文件存在且属主仍在（或无法判定，保守当占用）；1=文件不存在；2=属主已退出（失效残留）。
lock_owner_alive() {
  [ -e "$1" ] || return 1
  _lo_pid=$(sed -n 's/.*"pid"[[:space:]]*:[[:space:]]*\([0-9][0-9]*\).*/\1/p' "$1" 2>/dev/null | head -1)
  case "$_lo_pid" in ''|*[!0-9]*) return 0 ;; esac
  command -v tasklist >/dev/null 2>&1 || return 0
  tasklist /FI "PID eq $_lo_pid" /NH 2>/dev/null | awk -v p="$_lo_pid" '$2==p{f=1} END{exit !f}' && return 0
  return 2
}
_agents_busy() {
  kill -0 "$pid" 2>/dev/null && return 0
  lock_owner_alive "$userhome/.boss-cli/.cache/session.lock"
  [ "$?" = 0 ] && return 0
  lock_owner_alive "$userhome/.recruit-browser/boss.busy.json"
  [ "$?" = 0 ] && return 0
  return 1
}

mkdir -p "$(dirname "$OUT")" 2>/dev/null

# A per-call marker is only process liveness. Do not overwrite a concurrent owner.
os=$(uname -s)
cache="$HOME/.boss-cli/.cache"
marker="$cache/boss-active.d/$$"
mkdir -p "$cache/boss-active.d" "$DIR/../.throttle" || exit 11
capture="$DIR/../.throttle/run-$$"
win_state=""
win_guard_done=0
WINDOW_GUARD_AFTER="${RP216_WINDOW_GUARD_AFTER:-30}"
case "$WINDOW_GUARD_AFTER" in ''|*[!0-9]*) WINDOW_GUARD_AFTER=30 ;; esac
restore_window_for_write() {
  [ "$win_guard_done" = 0 ] || return 0
  win_guard_done=1
  case "$CMD" in send|action|greet) ;; *) return 0 ;; esac
  [ "${RP216_WINDOW_GUARD:-}" != "0" ] || return 0
  command -v node >/dev/null 2>&1 || return 0
  sh "$DIR/cdp-guard.sh" --quiet >/dev/null 2>&1 || return 0
  win_state=$(node "$DIR/window-guard.mjs" enter 2>/dev/null) || win_state=""
}
ensure_window_normal_for_write() {
  # 2026-12-25 业务确认（VIY 做法）：写命令前把最小化的窗口还原为 normal 并保持（不最小化、不前置）。
  [ "$win_guard_done" = 0 ] || return 0
  win_guard_done=1
  case "$CMD" in send|action|greet) ;; *) return 0 ;; esac
  [ "${RP216_WINDOW_GUARD:-}" != "0" ] || return 0
  command -v node >/dev/null 2>&1 || return 0
  sh "$DIR/cdp-guard.sh" --quiet >/dev/null 2>&1 || return 0
  node "$DIR/window-guard.mjs" normal >/dev/null 2>&1 || true
}
cleanup() {
  if [ "$win_state" = "minimized" ]; then
    node "$DIR/window-guard.mjs" leave >/dev/null 2>&1
  fi
  rm -f -- "$marker" "$capture.rc" "$capture.log"
}
trap cleanup EXIT
RP_CAPTURE_OWNER=$$ "$RUN" "$@" > "$OUT" 2>&1 &
pid=$!
original=$(native_pid "$pid") || original=''
printf '%s\t%s\t%s\n' "$$" "$pid" "$original" > "$marker"

# 最小化窗口没有渲染帧：CLI 自己的注释也承认这类窗口里"永远等不到新帧"，2026-12-20 实测
# send 在最小化时 90 秒无输出超时。2026-12-21 2.0.28 改为「平时最小化，卡住才还原」：
# 写命令先保持最小化运行；超过阈值（默认 30 秒，RP216_WINDOW_GUARD_AFTER 可调）仍未结束，
# 才还原窗口让挂住的点击/等待拿到帧，cleanup 时再最小化回去。RP216_WINDOW_GUARD=0 全关；
# =1/immediate/all 恢复旧行为（开跑前就还原）。失败一律静默放行；离线测试不改窗口。
case "${RP216_WINDOW_GUARD:-}" in
  0|off|no) ;;
  1|on|yes|all|immediate) restore_window_for_write ;;
  *) ensure_window_normal_for_write ;;
esac

waited=0
while [ "$waited" -lt "$LIMIT" ]; do
  kill -0 "$pid" 2>/dev/null || break
  sleep 1
  waited=$((waited + 1))
  if [ "$waited" -ge "$WINDOW_GUARD_AFTER" ]; then
    case "${RP216_WINDOW_GUARD:-}" in 1|on|yes|all|immediate) restore_window_for_write ;; esac
  fi
done

rc=0
if kill -0 "$pid" 2>/dev/null; then
  # ── 超时：先杀，再**确认真的停了**，最后补做包装器没做完的事 ──
  # 🔴 2026-12-03 修 P1-11（前半）：原来发完 taskkill 就直接 rc=124，
  #    "发了 kill"被当成"已经停了"。taskkill 可能失败、进程可能还在收尾，
  #    此时上层会把 124 当成"已终止、可以重试"——而真实动作可能已经发出去了。
  killed=0
  kill_tree "$pid" && killed=1
  kill_descendants "$pid"

  # 有界等待并回收子进程：看门狗兜底，避免这里无限等下去
  GRACE="${KILL_GRACE:-8}"
  ( sleep "$GRACE"; kill -9 "$pid" 2>/dev/null ) >/dev/null 2>&1 &
  wd=$!
  wait "$pid" 2>/dev/null
  kill -9 "$wd" 2>/dev/null
  wait "$wd" 2>/dev/null

  _ts=$(date '+%H:%M:%S')
  userhome=$(cygpath -u "${USERPROFILE:-$HOME}" 2>/dev/null || printf '%s' "$HOME")
  # 已接受终止请求时，给进程树/两把锁一点收尾时间（node 可能晚几秒才退）；期间隔几秒补杀直系子进程。
  if [ "$killed" = 1 ]; then
    _settle="${KILL_SETTLE:-15}"
    _settled=0
    while [ "$_settled" -lt "$_settle" ] && _agents_busy; do
      sleep 1; _settled=$((_settled + 1))
      case "$_settled" in 2|6|10) kill_descendants "$pid" ;; esac
    done
  fi
  _busy=0
  _agents_busy && _busy=1
  if [ "$killed" != 1 ] || [ "$_busy" = 1 ]; then
    rc=125
    printf '\n[%s] ⛔ 超时 %ss，无法确认进程树退出或锁释放（pid=%s）。\n' "$_ts" "$LIMIT" "$pid" >> "$OUT"
    printf '[%s]    不要重试、不要换别的入口再跑 —— 先人工确认 node 与浏览器进程状态。\n' "$_ts" >> "$OUT"
    _note="无法确认终止"
  else
    rc=124
    printf '\n[%s] ⏱ 超时 %ss，系统已接受进程树终止，包装进程已退出，未见占用锁（pid=%s）。\n' "$_ts" "$LIMIT" "$pid" >> "$OUT"
    printf '[%s]    注意：终止成功 ≠ 动作没发生。这条命令真实结果未知，不要自动重试。\n' "$_ts" >> "$OUT"
    _note="超时-结果未知"
  fi

  # 🔴 2026-12-03 修 P1-11（后半）：包装器被强杀时，它的风控扫描与记账都没机会跑。
  #    残留缓冲里如果有风控特征，这里补锁存——否则"锁了又没锁"，上层以为一切正常。
  LEFTOVER="$capture.log"
  if [ -s "$LEFTOVER" ] || [ -s "$OUT" ]; then
    if platform_error_hit "$LEFTOVER" "$RISK_DETECT_RE" || platform_error_hit "$OUT" "$RISK_DETECT_RE"; then
      if ! sh "$DIR/throttle.sh" riskblock set "自动（执行器补扫）：$LIMIT 秒超时强杀后，残留输出命中风控特征" >/dev/null 2>&1; then
        printf '[%s] ⚠️ 补锁存失败！请人工执行：sh scripts/throttle.sh riskblock set "超时补扫"\n' "$_ts" >> "$OUT"
      else
        printf '[%s] 🔴 残留输出命中风控特征，已补做锁存（包装器没来得及扫）。\n' "$_ts" >> "$OUT"
      fi
    fi
    : > "$LEFTOVER" 2>/dev/null
  fi

  # 未知结果单独落一条流水，供人工对账；不改 state.tsv 的配额口径
  # （改口径会让"今天还剩几个"变成猜的，比不记更糟）
  printf '%s\t%s\t%s\t%s\n' "$(date '+%Y-%m-%d')" "$(date '+%H:%M:%S')" "$1" "$_note" \
    >> "$DIR/../.throttle/unknown.tsv" 2>/dev/null
else
  wait "$pid" 2>/dev/null
  rc=$?
fi

# The CLI's default list header describes only its first window. A partial
# result is diagnostic output, never authority to send, retry or infer absence.
if [ "$rc" -eq 0 ] && [ "$#" -eq 2 ] && [ "$1" = list ] && [ "$2" = --all ]; then
  sh "$DIR/verify-list.sh" "$OUT" || { echo '会话列表未完整读到末尾，禁止用于核实或发送。' >&2; exit 11; }
fi
# boss-run checks both vendor locks before the next command.
exit "$rc"
