#!/bin/sh
# BOSS 直聘主动触达助手 · boss 包装器
# 自动补齐部分 shell 缺失的浏览器路径环境变量，再执行 boss 命令。
#
# 用法（与 boss 完全一致，只是把 boss 换成 boss-run.sh）：
#   sh scripts/boss-run.sh list --unread
#   sh scripts/boss-run.sh recommend
#   sh scripts/boss-run.sh login       # 扫码登录也走这里（浏览器路径已补齐）
#
# ── 为什么需要它 ──
# boss-cli 在 Windows 上靠环境变量 LOCALAPPDATA / PROGRAMFILES / PROGRAMFILES(X86)
# 拼出候选路径来自动找浏览器（见其 findLocalChromiumExecutable）。部分 shell
# 环境（如 WorkBuddy 的 Git Bash）不继承 PROGRAMFILES 系列变量，导致：
#     未找到本机 Chrome/Edge：请设置 CHROME_PATH / PUPPETEER_EXECUTABLE_PATH
# 而浏览器其实装了、也正在跑。本脚本按同样的探测顺序补齐后再调用 boss。
#
# ── 安全约束 ──
# 本脚本只设置 CHROME_PATH（浏览器可执行文件路径），绝不触碰 BOSS_BROWSER_HEADLESS
# 或 RECRUIT_BROWSER_HIDDEN —— 保持有头模式是硬约束。
#
# 退出码：0=成功；124=超时被强杀；9=浏览器被并发占用；
#         42=【停机码】风控锁存中或本次命中风控 —— 调用方必须整批停止，
#            不得当作正常结果，不得自动重试或改用别的入口继续。

set -u

if [ "${1:-}" = greet ] && [ -e "$(dirname "$0")/../.throttle/greet-execution-paused" ]; then
  echo '招呼与续跑已暂停。' >&2
  exit 26
fi

# The vendor send command has no recipient argument and cannot verify a combined resume action.
# Reject unsafe input before accessing the browser. The dedicated action uses its pending receipt.
case "${1:-}" in
  greet)
    _greet_pending="${0%/*}/../.throttle/pending-action.tsv"
    if [ -z "${BOSS_ACTION_ID:-}" ] || [ ! -f "$_greet_pending" ] ||
      ! BOSS_PENDING_ID="$BOSS_ACTION_ID" BOSS_TARGET="${2:-}" awk -F '\t' '
        $1==ENVIRON["BOSS_PENDING_ID"] && $2=="greet" && $3==ENVIRON["BOSS_TARGET"] && $7 ~ /^(⭐|⭐⭐|⭐⭐⭐)$/ {found=1}
        END {exit !found}' "$_greet_pending"; then
      echo '请用 greet-day.sh 或 greet-batch.sh，正式招呼需要逐人初筛。' >&2
      exit 2
    fi ;;
  send)
    (
      shift
      while [ "$#" -gt 0 ]; do
        case "$1" in
          --text|-t) [ "$#" -ge 2 ] && [ -n "$2" ] || exit 2; shift 2 ;;
          --request-resume) echo '组合发送已停用。请分别回复文字和走 request-resume.sh 验证平台求简历。' >&2; exit 2 ;;
          *) echo 'send 只接受 --text 或 -t，不接受姓名或多余参数。' >&2; exit 2 ;;
        esac
      done
    ) || exit 2
    _send_pending="${0%/*}/../.throttle/pending-action.tsv"
    if [ -z "${BOSS_ACTION_ID:-}" ] || [ ! -f "$_send_pending" ] ||
      ! awk -F '\t' -v id="$BOSS_ACTION_ID" '$1==id && $2 ~ /^(reply|firstmsg|followup2)$/ {found=1} END {exit !found}' "$_send_pending"; then
      echo '请使用 reply-text.sh 或已有跟进入口，以便核对发送回执。' >&2
      exit 2
    fi ;;
  action)
    case "${2:-}" in
      request-attachment-resume|ask-attachment-resume|ask-resume)
        _request_pending="${0%/*}/../.throttle/pending-action.tsv"
        if [ -z "${BOSS_ACTION_ID:-}" ] || [ ! -f "$_request_pending" ] ||
          ! awk -F '\t' -v id="$BOSS_ACTION_ID" '$1==id && $2=="request" {found=1} END {exit !found}' "$_request_pending"; then
          echo '正式求简历请用 request-resume.sh，必须进行发送后核验。' >&2
          exit 2
        fi ;;
    esac ;;
esac

to_unix() { cygpath -u "$1" 2>/dev/null || printf '%s' "$1"; }

# Check real vendor locks before any browser probe. Windows Node uses USERPROFILE.
if [ -n "${USERPROFILE:-}" ]; then
  BOSS_OS_HOME=$(to_unix "$USERPROFILE")
else
  BOSS_OS_HOME="$HOME"
fi
BUSY_FILE="$BOSS_OS_HOME/.recruit-browser/boss.busy.json"
SESSION_LOCK="$BOSS_OS_HOME/.boss-cli/.cache/session.lock"
check_lock() {
  [ -e "$1" ] || return 1
  # EPERM, malformed, or changed file: leave it alone and report occupied.
  node -e '
    const fs = require("node:fs");
    const file = process.argv[1];
    try {
      const before = fs.readFileSync(file, "utf8");
      const {pid} = JSON.parse(before);
      if (!Number.isSafeInteger(pid) || pid <= 0) process.exit(0);
      try { process.kill(pid, 0); process.exit(0); }
      catch (error) { if (error.code !== "ESRCH") process.exit(0); }
      if (fs.readFileSync(file, "utf8") !== before) process.exit(0);
      fs.unlinkSync(file);
      process.exit(1);
    } catch (error) { process.exit(error.code === "ENOENT" ? 1 : 0); }
  ' "$(cygpath -w "$1" 2>/dev/null || printf '%s' "$1")" >/dev/null 2>&1
  case "$?" in 1) return 1 ;; *) return 0 ;; esac
}
busy() {
  echo '[boss-run] 浏览器被占用。请先结束当前操作或长驻命令，再继续。' >&2
  exit 9
}
if check_lock "$SESSION_LOCK" || check_lock "$BUSY_FILE"; then
  # 2026-12-22（2.0.33）：原先 BOSS_WRITER_PREFLIGHT=1 或写命令（greet/send/action）会立刻退 9，
  # 使 reply-text --then-resume 设的 BOSS_RUN_WAIT 等待形同虚设（上一条 CLI 刚结束 5 秒锁未清就被拒）。
  # 改为：只有显式给了 BOSS_RUN_WAIT 才等（默认 0＝保持原来的立即退 9），等满仍占用才退 9。
  waited=0
  while [ "$waited" -lt "${BOSS_RUN_WAIT:-0}" ] 2>/dev/null; do
    sleep 3
    waited=$((waited + 3))
    if ! check_lock "$SESSION_LOCK" && ! check_lock "$BUSY_FILE"; then break; fi
  done
  if check_lock "$SESSION_LOCK" || check_lock "$BUSY_FILE"; then busy; fi
fi

# 当前端口上跑的浏览器类型（用于优先复用"正在跑的那一个"，避免换浏览器丢登录态）
running_browser() {
  curl -s --max-time 3 http://127.0.0.1:53470/json/version 2>/dev/null \
    | tr -d ' \n' | grep -o '"Browser":"[^"]*"' | head -1
}

BROWSER=""
RUNNING=$(running_browser)

if [ -n "${CHROME_PATH:-}" ] && [ -f "$(to_unix "$CHROME_PATH")" ]; then
  BROWSER="$CHROME_PATH"
else
  # 按优先级构造候选列表；若端口已有实例，把匹配该实例类型的浏览器排前面
  if [ -n "$RUNNING" ]; then
    case "$RUNNING" in
      *Edg*)
        ORDER="edge chrome"
        ;;
      *)
        ORDER="chrome edge"
        ;;
    esac
  else
    ORDER="chrome edge"
  fi

  for kind in $ORDER; do
    [ -n "$BROWSER" ] && break
    for p in \
      "${LOCALAPPDATA:-}/Google/Chrome/Application/chrome.exe" \
      "${PROGRAMFILES:-}/Google/Chrome/Application/chrome.exe" \
      "${PROGRAMFILES:-}/Microsoft/Edge/Application/msedge.exe" \
      "${PROGRAMFILES_X86:-}/Google/Chrome/Application/chrome.exe" \
      "${PROGRAMFILES_X86:-}/Microsoft/Edge/Application/msedge.exe" \
      "C:/Program Files/Google/Chrome/Application/chrome.exe" \
      "C:/Program Files (x86)/Google/Chrome/Application/chrome.exe" \
      "C:/Program Files/Microsoft/Edge/Application/msedge.exe" \
      "C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe" \
      "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome" \
      "/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge" \
      "/usr/bin/google-chrome" \
      "/usr/bin/microsoft-edge"
    do
      case "$p" in
        *[Ee]dge*)   [ "$kind" = "edge" ]   || continue ;;
        *[Cc]hrome*) [ "$kind" = "chrome" ] || continue ;;
      esac
      if [ -f "$(to_unix "$p")" ]; then
        BROWSER="$p"
        break
      fi
    done
  done
fi

if [ -z "$BROWSER" ]; then
  echo "未能在常见位置找到 Chrome / Edge。" >&2
  echo "请手动指定，例如：" >&2
  echo "  export CHROME_PATH='C:\\Program Files (x86)\\Microsoft\\Edge\\Application\\msedge.exe'" >&2
  exit 1
fi

CHROME_PATH="$BROWSER"
export CHROME_PATH

if [ "${BOSS_RUN_VERBOSE:-0}" = "1" ]; then
  echo "[boss-run] 使用浏览器：$CHROME_PATH" >&2
  [ -n "$RUNNING" ] && echo "[boss-run] 端口实例：$RUNNING" >&2
fi

# ── 节流台账记账（2026-09-13 接管）──
# 本脚本是【所有 boss CLI 命令的唯一咽喉】（boss-exec.sh 也经由这里），
# 故在此登记动作痕迹，落 `.throttle/state.tsv`，供风控申诉时留存备查。
#
# ⚠️ 只记账、不做配额拦截：本包装器的职责是浏览器路径与锁，
#    不应因配额去阻断只读命令（如 list）。真正的"拦"在调用方：
#      · reply  → reply-text.sh（含回执）
#      · resume → request-resume.sh（含回执）
#    read / greet 的日累计已不限，无需拦截，仅留痕。
#
# ⚠️ `action` 子命令**不在此记账**——它由 request-resume.sh 统一记 resume，避免重复计数。
#
# ⚠️ 2026-12-03 修（原来会虚耗配额的 bug）：
#    旧写法是在 `exec boss` **之前**无条件记账 —— 命令失败、超时被杀、浏览器没起来，
#    配额都已经扣掉了。2026-09-19 实测：3 条 greet 只有 1 条真成功，账上却记 3 条，
#    于是"今天还能打几个"全是假的。
#    现改为：先执行、拿到退出码，**写操作只有真成功才记账**。
#    只读命令（list/chat/recommend/inbox）日累计不限，仍按结果留痕：
#    124 只记录平台读取活动，不证明读取完整或可继续写入。
_SUB="${1:-}"
_dir=$(dirname "$0")

# ── 入口闸 · 风控锁存位（2026-12-03 修 P0-02）────────────────────────
# 报告 P0-02：锁存检查此前只在 greet-batch 的开闸处，list/chat/recommend/action
# 等入口不经该闸 → 已知被限、锁存已开的情况下仍可能继续访问平台。
# boss-run.sh 是所有 boss 命令的唯一咽喉，锁存检查必须在这一层统一执行：
# 只要锁存位开着，任何 boss 子命令都不发，直接返回停机码 42。
# 例外：riskblock show/set/clear 自身不经过本脚本（走 throttle.sh），故不会自锁。
if ! sh "$_dir/throttle.sh" riskblock show >/dev/null 2>&1; then
  echo "[boss-run] 🔴 风控锁存中，拒绝执行 boss $_SUB —— 被限期间不要访问平台。" >&2
  echo "           人工确认恢复后：sh scripts/throttle.sh riskblock clear" >&2
  exit 42
fi

# ── 风控识别（2026-12-03 新增 · 档一）────────────────────────────────
# 为什么必须放在这一层：boss-run.sh 是**所有 boss 命令的唯一入口**，只有在入口
#   才能覆盖全部子命令。此前只有 greet-batch 的健康闸会在 rc=2 时锁存，别的路径
#   （list / chat / recommend / action）撞上验证页或账号异常时**不锁存** ——
#   下一条命令照样在验证态空跑，而平台把「已知被限仍继续访问」算加重情节。
# 每次调用单独留临时缓冲，跑完扫关键词；命中即自动锁存。
# 关掉：BOSS_RUN_NO_RISKSCAN=1（只在确认是误报时用）。
# ⚠️ rc 必须经文件回传：走管道后 `$?` 拿到的是 tee 的状态，不是 boss 的。
_PKG=$(cd "$_dir/.." && pwd)
mkdir -p "$_PKG/.throttle" || exit 11
owner="${RP_CAPTURE_OWNER:-$$}"
case "$owner" in ''|*[!0-9]*) exit 11 ;; esac
_OUT="$_PKG/.throttle/run-$owner.log"
_RCF="$_PKG/.throttle/run-$owner.rc"
trap 'rm -f -- "$_RCF" "$_OUT"' EXIT
: > "$_RCF" || exit 11
case "$_SUB" in
  greet|send|action)
    if [ -e "$_PKG/.throttle/pending-action.tsv" ]; then
      _pending_id=$(cut -f 1 "$_PKG/.throttle/pending-action.tsv") || exit 16
      if [ -z "$_pending_id" ] || [ "${BOSS_ACTION_ID:-}" != "$_pending_id" ]; then
        echo '存在待核动作，已停止新的对外写入。' >&2
        exit 16
      fi
    fi ;;
esac


# 唯一来源在 risk-pattern.sh；只从终端错误/诊断行取证。
# 规则缺失时拒绝运行，不能用“整份输出宽扫”兜底，否则会把候选人简历误当风控。
if [ ! -f "$_dir/risk-pattern.sh" ]; then
  echo '缺少风控证据判定规则 scripts/risk-pattern.sh，已停手。' >&2
  exit 2
fi
. "$_dir/risk-pattern.sh" || exit 2
command -v platform_error_hit >/dev/null 2>&1 || { echo '风控证据判定函数不可用，已停手。' >&2; exit 2; }

run_boss() (
  if [ "$_SUB" = recommend ] || [ "$_SUB" = list ]; then
    helper=$(cygpath -am "$_dir/diag/recommend-lifecycle.mjs" 2>/dev/null || printf '%s' "$_dir/diag/recommend-lifecycle.mjs")
    helper=$(node -p 'require("node:url").pathToFileURL(process.argv[1]).href' "$helper") || exit 11
    NODE_OPTIONS="${NODE_OPTIONS:-} --import=\"$helper\""
    export NODE_OPTIONS
  fi
  boss "$@"
)

if [ "${BOSS_RUN_NO_RISKSCAN:-0}" = "1" ]; then
  run_boss "$@"
  _rc=$?
else
  { run_boss "$@"; echo "$?" > "$_RCF"; } 2>&1 | tee "$_OUT"
  _rc=$(cat "$_RCF" 2>/dev/null)
  case "$_rc" in ''|*[!0-9]*) _rc=1 ;; esac
fi

# ── 命中即锁存（不判断"是不是真风控"，宁可多锁一次人工确认）──
# 🔴 2026-12-03 修 P0-02：命中后必须让调用方"看见停机"。
#    原来只打印锁存提示、最后仍 exit "$_rc"，而底层命令撞验证页常返回 0，
#    调用方据此判定"正常"继续下一条 —— 等于锁了又没锁。现改：命中即置 _RISK_HIT，
#    结尾统一返回停机码 42，不再把底层 rc 冒充成功。
_RISK_HIT=0
if [ "${BOSS_RUN_NO_RISKSCAN:-0}" != "1" ] && [ -f "$_OUT" ]; then
  if platform_error_hit "$_OUT" "$RISK_DETECT_RE"; then
    _RISK_HIT=1
    {
      echo ""
      echo "[boss-run] 🔴 终端错误/诊断行出现风控/验证证据 —— 已锁定熔断位。"
      platform_error_lines "$_OUT" "$RISK_DETECT_RE" 2>/dev/null | sed -n '1,5{s/^/[boss-run]        证据：/;p;}'
    } >&2
    sh "$_dir/throttle.sh" riskblock set \
      "自动：boss $_SUB 输出命中风控关键词（$(date '+%Y-%m-%d %H:%M:%S')）" >&2
    echo "[boss-run]         → 立即停手，人工过验证；被限期间不要重拉浏览器、不要重启。" >&2
  fi
  # 🔒 扫描完立刻清空（2026-12-03）：这份缓冲里有 **候选人对话原文与姓名**，
  #    留在包里等于把候选人隐私落进可外发的目录。需要复查时看 boss-exec.sh 的日志，
  #    或重跑命令；这里只做一次性的扫描用缓冲，不承担留证职责。
  if [ "$_SUB" = positions ] && { [ "$_rc" -ne 0 ] || ! grep -qE '^已读取 [1-9][0-9]* 个职位' "$_OUT"; }; then
    echo '[boss-run] 职位列表未能核实。请在当前账号打开「职位管理」。若页面有职位但命令读不到，需检查职位页的读取规则。' >&2
    [ "$_rc" -ne 0 ] || _rc=1
  fi
  : > "$_OUT" 2>/dev/null
fi


case "$_SUB" in
  greet|send)
    if [ "$_rc" -eq 0 ]; then
      case "$_SUB" in
        greet) sh "$_dir/throttle.sh" record greet 1 >/dev/null || _rc=16 ;;
        send)
          # 2026-12-04：`send` 有两种用途，配额口径不同 ——
          #   ① 招呼后紧接着发的那一句（地址/介绍/要简历）＝ 打招呼动作的一部分，
          #      记 `firstmsg`，跟招呼量走，不吃「发消息」的 100；
          #   ② 候选人回了、我们回他 ＝ 真正的对话回复，记 `reply`，仍受 100 约束；
          #   ③ 隔天追一句（对方没回）＝ `followup2`，单列额度（默认 200/天）。
          # 调用方用 BOSS_SEND_KIND=firstmsg 声明用途；不声明一律按 ② 记，宁可严不放松。
          # ③ 隔天"追一句"（对方没回）→ followup2，单列额度。
          case "${BOSS_SEND_KIND:-}" in
            firstmsg)  sh "$_dir/throttle.sh" record firstmsg 1 >/dev/null || _rc=16 ;;
            followup2) sh "$_dir/throttle.sh" record followup2 1 >/dev/null || _rc=16 ;;
            *)         sh "$_dir/throttle.sh" record reply 1 >/dev/null || _rc=16 ;;
          esac
          ;;
      esac
    else
      echo "[boss-run] ⚠️ $_SUB 未成功（rc=$_rc），本次不计入配额。" >&2
    fi
    ;;
  list|chat|recommend|inbox|chatlist)
    case "$_rc" in
      0|124)
        if [ "$_SUB" != recommend ] || [ "${BOSS_READ_NO_RECORD:-0}" != 1 ]; then
          sh "$_dir/throttle.sh" record read 1 >/dev/null || _rc=16
        fi ;;
    esac
    ;;
esac

# 🔴 2026-12-03 修 P0-02：命中风控 → 返回停机码 42，绝不用底层 rc 冒充成功。
#    记账仍按真实结果记（上面已完成）；这里只覆盖"返回给调用方的信号"。
if [ "$_RISK_HIT" = "1" ]; then
  echo "[boss-run] ⛔ 本次命中风控，返回停机码 42；上层应整批停止并人工复核。" >&2
  exit 42
fi

[ "$_rc" -ne 16 ] || echo "[boss-run] 业务命令已执行，但流水未写入；请核实结果，避免重试。" >&2
exit "$_rc"
