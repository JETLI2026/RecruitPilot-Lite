#!/bin/sh
# BOSS 直聘触达助手 · 节流闸门（Throttle Gate）
# ────────────────────────────────────────────────────────────────
# 目的：把"自动化动作"的频次与节律压到风控阈值以下。
# 依据：references/safety-redlines.md（平台协议原文 + 实测样本）。
#
# ⚠️ 本脚本只做"减速"，不做"免责"。使用第三方工具接入 BOSS 本身
#    即落入平台协议禁止项，节流可降低命中概率、不能消除结构性风险。
#
# 用法：
#   sh scripts/throttle.sh check  <type> [n]   # 能否再执行 n 个动作（0=可以 / 1=不行）
#   sh scripts/throttle.sh record <type> [n]   # 先检查本班空闲，再记已发生的动作
#   可选环境变量 THROTTLE_RECORD_ID=<动作编号>：同一动作重试时只记一次。
#   sh scripts/throttle.sh batch --check       # 只查询，不登记开批
#   sh scripts/throttle.sh session             # 开工登记 / 校验连续运行时长达标
#   sh scripts/throttle.sh status              # 今日用量总览（含今日目标/进度/预计完成时间）
#   sh scripts/throttle.sh mode [show|balanced|conservative|off]  # 节奏档位一键切换（B6）
#
# 动作类型（按风险分级）：
#   read    读会话 / 列表 / 搜索        低危，日累计【不限】
#   greet   打招呼                      高危（消耗额度 + 对外不可逆），日累计【不限】
#   reply   发消息（纯聊天回复）        高危，日累计受限；**不含求简历、不含招呼后首条**
#   firstmsg 招呼后首条正文（2026-12-04）高危但**不限量**：它是打招呼动作的一部分
#            （地址/业务介绍/问是否在看机会），跟着招呼量走，不挤占 reply 的 200
#   followup2 隔天追一句（对方没回，2026-12-04）单列额度，**不占 reply 的 200**：
#            不回复是销售岗常态，追发量跟招呼量同阶；挤进 200 会一条都发不出去。
#            规矩：同一人同一岗位 30 天内只追一次（去重台账 .throttle/followup2-log.tsv）。
#   askresume 含"明着要简历"的首条（2026-12-04）单独计数；2026-12-23 起当天不设上限：
#            平台规范 5.9.1 盯的是"高频异常索取简历"，不是消息条数。
#            地址/介绍/问意向不算在内 —— 只有话里带"发份简历"才算。
#   resume  求简历 / 同意收简历          高危，独立计数；2026-12-23 起当天不设上限，平台额度为唯一上限
#
# 🔑 口径说明（2026-09-13 用户确认）：
#   `reply` 与 `resume` 是**两条独立台账、独立配额**。
#   求简历**不占用**、**不计入**「发消息」日累计。
#   理由：平台把"高频异常索取简历"单列为重大违规（5.9.1），
#        故必须独立收紧（15/日），不能被普通聊天的额度带松。
#
# 日累计虽对 read/greet 放开，但下列四道**节律闸**仍全程生效：
#   ① 允许时段 ② 单批上限 ③ 批次间隔 ④ 本班连续运行时长
#
# 所有阈值可用环境变量覆盖，例如：THROTTLE_LIM_RESUME=10 sh scripts/throttle.sh status

SCRIPT_DIR=$(cd "$(dirname "$0")" && pwd)
STATE_DIR="$SCRIPT_DIR/../.throttle"
# ── 账号级共享状态（2026-12-21 P0-1）──
# 主动招呼与承接回复各记各的业务账（计数/批次/待办/回执），但账号级安全护栏共用一套：
#   风控熔断 $ACCOUNT_DIR/risk-blocked ｜ 账号运行锁 $ACCOUNT_DIR/run.lock
#   只读/节奏档位 $ACCOUNT_DIR/mode.cfg ｜ 连续作业时钟 $ACCOUNT_DIR/state.tsv 的 session 行
# 成对布局（生产）：两模块统一指向主动招呼包 boss-outreach-copilot/.throttle；
# 单包/测试环境没有成对布局时回落本包 .throttle，行为与改动前一致。
# 离线测试可用 THROTTLE_ACCOUNT_DIR 显式指定。
if [ -n "${THROTTLE_ACCOUNT_DIR:-}" ]; then
  ACCOUNT_DIR="$THROTTLE_ACCOUNT_DIR"
elif [ -f "$SCRIPT_DIR/../../_deliver/RP216/candidate/scripts/throttle.sh" ]; then
  ACCOUNT_DIR="$STATE_DIR"
elif [ -f "$SCRIPT_DIR/../../../../boss-outreach-copilot/scripts/throttle.sh" ]; then
  ACCOUNT_DIR="$SCRIPT_DIR/../../../../boss-outreach-copilot/.throttle"
else
  ACCOUNT_DIR="$STATE_DIR"
fi
PEER_STATE=""
if [ -f "$SCRIPT_DIR/../../_deliver/RP216/candidate/scripts/throttle.sh" ]; then
  PEER_STATE="$SCRIPT_DIR/../../_deliver/RP216/candidate/.throttle/state.tsv"
elif [ -f "$SCRIPT_DIR/../../../../boss-outreach-copilot/scripts/throttle.sh" ]; then
  PEER_STATE="$SCRIPT_DIR/../../../../boss-outreach-copilot/.throttle/state.tsv"
fi
STATE="$STATE_DIR/state.tsv"
ACCOUNT_STATE="$ACCOUNT_DIR/state.tsv"
MODE_FILE="$ACCOUNT_DIR/mode.cfg"
GOAL_FILE="$STATE_DIR/goal.cfg"
if [ "${1:-}" != batch ] || { [ "${2:-}" != --check ] && [ "${2:-}" != --check-greet ]; }; then
  mkdir -p "$STATE_DIR" 2>/dev/null
  [ -d "$ACCOUNT_DIR" ] || mkdir -p "$ACCOUNT_DIR" 2>/dev/null
fi

# ── 节奏档位（2026-12-04 新增，B2/B6）──
# 阈值只在 scripts/mode-presets.sh 里定义一份，本脚本与 greet-batch.sh 都读它。
if [ -f "$SCRIPT_DIR/mode-presets.sh" ]; then
  . "$SCRIPT_DIR/mode-presets.sh"
else
  echo "[节流] 🔴 缺少 scripts/mode-presets.sh —— 档位阈值无从确定，拒绝执行。" >&2
  echo "        恢复该文件后再来（缺它就无法保证单批上限与批间隔是拍板过的值）。" >&2
  exit 4
fi
MODE=$(mode_current "$MODE_FILE")

# ── 今日目标（B2）──
# goal.cfg 是纯文本 key=value，缺项一律回落默认值；默认值即用户 2026-12-04 口径。
mode_cfg_read "$GOAL_FILE" goal_greet 200; GOAL_GREET=$MODE_CFG_VALUE
mode_cfg_read "$GOAL_FILE" soft_warn 180; SOFT_WARN=$MODE_CFG_VALUE
mode_cfg_read "$GOAL_FILE" followup_max 60; FOLLOWUP_MAX=$MODE_CFG_VALUE
mode_cfg_read "$GOAL_FILE" est_per_person 70; EST_PER_PERSON=$MODE_CFG_VALUE
case "$GOAL_GREET" in ''|*[!0-9]*) GOAL_GREET=200 ;; esac
case "$SOFT_WARN" in ''|*[!0-9]*) SOFT_WARN=180 ;; esac
case "$FOLLOWUP_MAX" in ''|*[!0-9]*) FOLLOWUP_MAX=60 ;; esac
case "$EST_PER_PERSON" in ''|*[!0-9]*) EST_PER_PERSON=70 ;; esac

# ── 时间取值：**只调一次 date**（2026-09-14 性能优化）──
# 背景：本机（Windows Git Bash）每启动一个子进程约 700ms。原先 check 里
#   `date +%s` + `date +%Y-%m-%d` + check_hours 里的 `date +%H%M` = 3 次子进程
#   ≈ 2.1s，而批量打招呼**每人**都要过一次 check → 200 人白花 7 分钟。
# 现改为单次 `date` 输出「epoch 日期 HHMM」再拆分，降到 1 次。
_dt=$(date '+%s %Y-%m-%d %H%M')
NOW=${_dt%% *}
_dt_rest=${_dt#* }
TODAY=${_dt_rest%% *}
NOWHM=${_dt_rest#* }
case "$NOW" in ''|*[!0-9]*) NOW=0 ;; esac
case "$NOWHM" in ''|*[!0-9]*) NOWHM=0 ;; esac

# ── 阈值（2026-09-13 晚用户拍板；再调整须用户本人确认） ──
LIM_READ=${THROTTLE_LIM_READ:-unlimited}      # 读：不限（用户 2026-09-13 明确「不用设限制」）
LIM_GREET=${THROTTLE_LIM_GREET:-unlimited}    # 打招呼：不限（同上）
LIM_REPLY=${THROTTLE_LIM_REPLY:-200}          # 发消息：2026-12-23 用户定 200/天（原 100 偏紧）；**纯聊天回复，不含求简历**
LIM_FIRSTMSG=${THROTTLE_LIM_FIRSTMSG:-unlimited}  # 招呼后首条：不限（跟招呼走；它属于打招呼动作，不是对话回复）
mode_cfg_read "$GOAL_FILE" followup2_max 200; LIM_FOLLOWUP2=$MODE_CFG_VALUE
case "$LIM_FOLLOWUP2" in ''|*[!0-9]*) LIM_FOLLOWUP2=200 ;; esac
# 2026-12-23 用户定：当天打招呼、索要简历次数都不设上限（resume 与 askresume 都放开），
# 仍逐次记账留痕；平台当天额度与节律闸（时段/单批/间隔/本班）照常。
LIM_ASKRESUME=${THROTTLE_LIM_ASKRESUME:-unlimited}
LIM_RESUME=${THROTTLE_LIM_RESUME:-unlimited}
# 单批上限与批间隔由**档位**决定（scripts/mode-presets.sh 唯一来源）
# balanced=40/无批间隔 ｜ conservative=30/无批间隔 ｜ off=0（禁止批量）
# 2026-12-23 业务确认：取消批间隔（两档都为 0）。VIY 在 BOSS 上也只有动作间隔 ≥3 秒，没有批间等待。
# 环境变量 THROTTLE_BATCH_MAX / THROTTLE_BATCH_GAP 仍可覆盖，仅供测试用；
# 正式作业**不要**用环境变量偷偷放大 —— 那就是绕过拍板阈值。
BATCH_MAX=${THROTTLE_BATCH_MAX:-$(mode_batch_max "$MODE")}
BATCH_GAP=${THROTTLE_BATCH_GAP:-$(mode_batch_gap "$MODE")}
case "$BATCH_MAX" in ''|*[!0-9]*) BATCH_MAX=0 ;; esac
case "$BATCH_GAP" in ''|*[!0-9]*) BATCH_GAP=0 ;; esac
SESSION_MAX=$(recruit_session_max_seconds)
SESSION_COOLDOWN=$(recruit_session_cooldown_seconds)
# 批间隔默认 0（不拦）：BATCH_GAP=0 时下面的间隔判定自然通过，等价于"打完直接续下一批"。
# 只有显式给了 THROTTLE_BATCH_GAP（测试/应急）才回到旧口径，按该秒数判定。
#   本班连续作业复核点由共享档位脚本提供 —— 那是"干多久"，不是批间隔。
batch_gap_need() {
  if [ -n "${THROTTLE_BATCH_GAP:-}" ]; then printf '%s\n' "$BATCH_GAP"; return 0; fi
  recruit_batch_gap_seconds "$MODE" "${1:-0}"
}
HOUR_FROM=$((10#${THROTTLE_HOUR_FROM:-830}))   # 允许时段起点 08:30（用户 2026-09-13 晚拍板；格式 HHMM）
HOUR_TO=$((10#${THROTTLE_HOUR_TO:-2400}))      # 允许时段终点 24:00（同上；2400 = 当日结束）

UNLIMITED="unlimited"

# ── 风控熔断锁存位（2026-09-15 补）──
# 依据：平台规则 + 本机实测
#   ① 落到 403 / verify / security-check 后必须**持久锁死**，只能人工解除；
#   ② 被限期间**绝不自愈重启**——实测：被限后 16 秒被自愈拉回，限制一路延长。
# 锁存期间 check / batch / session 一律拒绝（RC=3）；status 只读，不受影响。
RISK_FLAG="$ACCOUNT_DIR/risk-blocked"

# ── 单写者锁（2026-12-03 新增，修并发竞态）──
# 背景：两个窗口同时跑时，各自读到"还剩 N 个"，都以为还能打 —— 配额判断失效、
#   批次重叠、同一个人可能被打两次。审查把这条列为 P1-02。
# 做法：不用 PID 判活（Windows 原生 PID 与 MSYS PID 语义不同，判不准），
#   用原子目录序列化锁文件的读改写。异常退出保留锁，交人工确认后释放。
#   释放用"清空"而不是删除（本机删除保护会 fail-closed 终止整条命令）。
LOCKF="$ACCOUNT_DIR/run.lock"

lim_of() {
  case "$1" in
    read)   echo "$LIM_READ" ;;
    greet)  echo "$LIM_GREET" ;;
    reply)  echo "$LIM_REPLY" ;;
    firstmsg) echo "$LIM_FIRSTMSG" ;;
    followup2) echo "$LIM_FOLLOWUP2" ;;
    askresume) echo "$LIM_ASKRESUME" ;;
    resume) echo "$LIM_RESUME" ;;
    *)      echo "?" ;;
  esac
}

label_of() {
  case "$1" in
    read)   echo "读会话" ;;
    greet)  echo "打招呼" ;;
    reply)  echo "发消息" ;;
    firstmsg) echo "招呼后首条" ;;
    followup2) echo "隔天追一句" ;;
    askresume) echo "明说要简历" ;;
    resume) echo "求简历" ;;
    *)      echo "$1" ;;
  esac
}

# ── 今日某类型累计次数 ──
count_today() {
  [ -f "$STATE" ] || { echo 0; return; }
  awk -F'\t' -v d="$TODAY" -v t="$1" \
    '$1==d && $3==t { s+=$4 } END { print s+0 }' "$STATE"
}

# ── 今日某类型最后一次发生的 epoch ──
last_epoch_of() {
  [ -f "$STATE" ] || { echo 0; return; }
  awk -F'\t' -v d="$TODAY" -v t="$1" \
    '$1==d && $3==t { e=$2 } END { print e+0 }' "$STATE"
}

# ── 账号级：某文件内当日某类型最后一次 epoch（0=无）──
_file_epoch_of() {
  [ -f "$1" ] || { echo 0; return 0; }
  awk -F'\t' -v d="$TODAY" -v t="$2" '$1==d && $3==t { e=$2 } END { print e+0 }' "$1"
}

# 账号级跨模块读取：session 行/连续作业时钟按账号口径（ACCOUNT_STATE + 本模块 STATE + 另一模块 PEER_STATE）。
# ⚠️ 业务计数（count_today / last_epoch_of / batch）仍只读本模块 STATE，不跨模块。
account_last_epoch_of() {
  _best=0
  for _af in "$ACCOUNT_STATE" "$STATE" "$PEER_STATE"; do
    [ -n "$_af" ] && [ -f "$_af" ] || continue
    _ae=$(_file_epoch_of "$_af" "$1")
    case "$_ae" in ''|*[!0-9]*) _ae=0 ;; esac
    [ "$_ae" -gt "$_best" ] && _best=$_ae
  done
  echo "$_best"
}

# ── 今日最后一条"实际动作"记录的 epoch（排除 session 登记行本身）──
# 用途：session restart 的冷却判定 —— 必须真的停过一段时间，才允许重登记。
# 2026-12-21 P0-1：账号级口径（两模块取最近动作）。
last_action_epoch() {
  _best=0
  for _af in "$ACCOUNT_STATE" "$STATE" "$PEER_STATE"; do
    [ -n "$_af" ] && [ -f "$_af" ] || continue
    _ae=$(awk -F'\t' -v d="$TODAY" '$1==d && $3!="session" { e=$2 } END { print e+0 }' "$_af")
    case "$_ae" in ''|*[!0-9]*) _ae=0 ;; esac
    [ "$_ae" -gt "$_best" ] && _best=$_ae
  done
  echo "$_best"
}

# The automatic check only considers platform activity in the current session.
# 2026-12-21 P0-1：账号级口径。账号主流水（含 session 行）按原状态机；本模块/另一模块
# 业务流水只取账号当前班次起点之后的平台活动，合并取最近。
last_session_activity_epoch() {
  _best=0
  if [ -f "$ACCOUNT_STATE" ]; then
    _ae=$(awk -F '\t' -v day="$TODAY" '
      $1==day && $3=="session" {start=$2+0; latest=0; next}
      $1==day && start>0 && $2 ~ /^[0-9]+$/ && $2+0 >= start &&
      $3 ~ /^(read|greet|reply|firstmsg|followup2|askresume|resume)$/ && $2+0 > latest {
        latest=$2+0
      }
      END {print latest+0}' "$ACCOUNT_STATE")
    case "$_ae" in ''|*[!0-9]*) _ae=0 ;; esac
    [ "$_ae" -gt "$_best" ] && _best=$_ae
  fi
  _start=$(account_last_epoch_of session)
  if [ "$_start" -gt 0 ]; then
    for _af in "$STATE" "$PEER_STATE"; do
      [ -n "$_af" ] && [ "$_af" != "$ACCOUNT_STATE" ] && [ -f "$_af" ] || continue
      _ae=$(awk -F'\t' -v d="$TODAY" -v s="$_start" '$1==d && $3 ~ /^(read|greet|reply|firstmsg|followup2|askresume|resume)$/ && $2+0 >= s { if ($2+0 > e) e=$2+0 } END { print e+0 }' "$_af")
      case "$_ae" in ''|*[!0-9]*) _ae=0 ;; esac
      [ "$_ae" -gt "$_best" ] && _best=$_ae
    done
  fi
  echo "$_best"
}

# 在新活动覆盖旧时间前判断。无班次或本班无平台活动时不重开。
session_idle_check() {
  _reopen=0
  _activity=$(last_session_activity_epoch) || return 16
  if [ "$_activity" -gt 0 ]; then
    _need_cool=$(recruit_session_cooldown_seconds "$_activity")
    if [ "$((NOW - _activity))" -ge "$_need_cool" ]; then _reopen=1; fi
  fi
}

# record 已完成的动作和新班同一次追加，先写 session，再写动作。
append_idle_session() {
  printf '%s\t%s\t%s\t%s\n' "$TODAY" "$NOW" session 1 >> "$ACCOUNT_STATE" || return 16
  if [ "$#" -gt 0 ]; then
    if [ "$#" -eq 5 ] && [ -n "$5" ]; then
      printf '%s\t%s\t%s\t%s\t%s\n' "$@" >> "$STATE" || return 16
    else
      printf '%s\t%s\t%s\t%s\n' "$1" "$2" "$3" "$4" >> "$STATE" || return 16
    fi
  fi
  echo "[节流] ✓ 距本班最近一次平台操作已空闲 $(((NOW - _activity) / 60)) 分钟，已自动开新班，计时归零。"
}

# ── 时:分 显示（830 → 08:30）──
fmt_hm() { printf '%02d:%02d' $(($1 / 100)) $(($1 % 100)); }

# ── 时段校验（分钟粒度，HHMM）──
# 用脚本启动时算好的 $NOWHM（避免再次调 date）
check_hours() {
  _now=$((10#${NOWHM}))
  if [ "$_now" -lt "$HOUR_FROM" ] || [ "$_now" -ge "$HOUR_TO" ]; then
    echo "[节流] ✗ 当前 $(fmt_hm $_now)，不在允许时段（$(fmt_hm $HOUR_FROM)–$(fmt_hm $HOUR_TO)）。"
    echo "        深夜/非工作时段批量动作是高危特征（行为时序异常）。"
    return 1
  fi
  return 0
}

# ── 风控锁存位校验（所有写动作闸的第一道）──
risk_gate() {
  [ -f "$RISK_FLAG" ] || return 0
  echo "[节流] 🔴 风控熔断已锁存 —— 拒绝${1:-本动作}。"
  sed 's/^/        /' "$RISK_FLAG" 2>/dev/null
  echo "        被限期间**禁止重拉浏览器 / 自愈重启**，否则限制会延长。"
  echo "        确认风控已自然恢复后，人工执行：sh scripts/throttle.sh riskblock clear"
  return 3
}

# ── check <type> [n] ──
cmd_check() {
  risk_gate "配额校验" || return $?
  _type="${1:-read}"; _n="${2:-1}"
  # off 档只允许只读排查：任何写动作一律拒绝（防止"关掉闸门继续打"）
  if [ "$MODE" = "off" ] && [ "$_type" != "read" ]; then
    echo "[节流] 🔴 当前档位 off（只读排查），禁止「$(label_of "$_type")」。"
    echo "        要恢复作业：sh scripts/throttle.sh mode balanced"
    return 1
  fi
  _lim=$(lim_of "$_type")
  if [ "$_lim" = "?" ]; then
    echo "[节流] ✗ 未知动作类型：$_type（应为 read|greet|firstmsg|askresume|reply|resume）"
    return 1
  fi

  check_hours || return 1

  # 日累计不设上限的类型：只过时段闸，直接放行
  if [ "$_lim" = "$UNLIMITED" ]; then
    return 0
  fi

  _used=$(count_today "$_type")
  if [ $((_used + _n)) -gt "$_lim" ]; then
    echo "[节流] ✗ 今日「$(label_of "$_type")」已用 $_used / $_lim，再加 $_n 会超限。"
    echo "        配额是防封的第一道闸，别绕过它。"
    return 1
  fi

  return 0
}

# ── record <type> [n] ──
cmd_record() {
  _type="${1:-read}"; _n="${2:-1}"; _event_id="${THROTTLE_RECORD_ID:-}"
  [ "$(lim_of "$_type")" != "?" ] || { echo "未知的动作类型：$_type" >&2; return 2; }
  case "$_n" in ''|*[!0-9]*) echo '动作次数必须为正整数' >&2; return 2 ;; esac
  [ "${#_n}" -le 9 ] && [ "$_n" -gt 0 ] || { echo '动作次数无效' >&2; return 2; }
  case "$_event_id" in *"$(printf '\t')"*) echo '动作编号格式无效' >&2; return 2 ;; esac
  if [ -n "$_event_id" ] && [ -f "$STATE" ]; then
    THROTTLE_ACTION_ID="$_event_id" awk -F '\t' '
      sub(/\r$/, "", $5)
      $5 == ENVIRON["THROTTLE_ACTION_ID"] {found=1}
      END {exit !found}' "$STATE"
    _event_status=$?
    [ "$_event_status" -le 1 ] || return 16
    if [ "$_event_status" -eq 0 ]; then
      echo "[节流] 动作 ${_event_id} 已记账，重试未重复计数。"
      return 0
    fi
  fi
  session_idle_check || return 16
  # record 是事后记账。风控锁存或时段结束时仍须记实，但不得自动开班。
  if [ "$_reopen" = 1 ] && risk_gate "登记本班" >/dev/null && check_hours >/dev/null; then
    append_idle_session "$TODAY" "$NOW" "$_type" "$_n" "$_event_id" || return 16
  else
    if [ -n "$_event_id" ]; then
      printf '%s\t%s\t%s\t%s\t%s\n' "$TODAY" "$NOW" "$_type" "$_n" "$_event_id" >> "$STATE" || {
        echo "写入动作流水失败：$STATE" >&2; return 16;
      }
    else
      printf '%s\t%s\t%s\t%s\n' "$TODAY" "$NOW" "$_type" "$_n" >> "$STATE" || {
        echo "写入动作流水失败：$STATE" >&2; return 16;
      }
    fi
  fi
  echo "[节流] 已记账：$(label_of "$_type") × $_n"
}

# ── batch：开新批次 ──
cmd_batch() {
  case "$#:${1:-}" in
    1:--check|1:--check-greet) ;;
    1:--clock) printf '%s %s\n' "$TODAY" "$NOW"; return 0 ;;
    2:--owner|3:--attempted)
      case "$2" in greet-batch-*|followup2-*|request-resume-*) ;; *) return 2 ;; esac
      [ "$1" != --attempted ] || case "$2" in greet-batch-*) ;; *) return 2 ;; esac
      IFS= read -r _held < "$LOCKF" && [ "$_held" = "$2" ] || {
        echo '只有持有任务锁的执行脚本可以开批。' >&2; return 2;
      } ;;
    *) echo '无需手动开批。请用 throttle.sh batch --check 查询，正式入口会自行开批。' >&2; return 2 ;;
  esac
  # An attempted greeting still occupies its interval if the result latches a stop.
  if [ "$1" != --attempted ]; then
    risk_gate "开新批次" || return $?
    if [ "$MODE" = "off" ]; then
      echo "[节流] 🔴 当前档位 off（只读排查），不产生批次。"
      echo "        要恢复作业：sh scripts/throttle.sh mode balanced"
      return 1
    fi
    _last=$(last_epoch_of batch) || return 16
    _gap_reason="上一批登记"
    # Balanced greetings share one counter across lists. Only confirmed greeting
    # records count; per-round attempt markers must not start a wait.
    # 批间隔为 0（已取消）时这段不跑：没有「满 40 要歇」，累计判定也就没有意义。
    if [ "$1" = --check-greet ] && [ "$MODE" = balanced ] && [ "$BATCH_GAP" -gt 0 ] && [ -e "$STATE" ]; then
      _last=0
      _greet_end=$(awk -F '\t' -v day="$TODAY" -v gap="$BATCH_GAP" -v max="$BATCH_MAX" '
        $1==day && $3=="greet" {
          if ($2-last >= gap) count=0
          count+=$4; last=$2
        }
        END {if (count>=max) print last+0; else print 0}
      ' "$STATE") || return 16
      if [ "$_greet_end" -gt "$_last" ]; then
        _last="$_greet_end"
        _gap_reason="招呼累计满 ${BATCH_MAX} 人后的最后一次确认"
      fi
    fi
    if [ "$_last" -gt 0 ]; then
      _gap=$((NOW - _last))
      _need=$(batch_gap_need "$_last")
      if [ "$_gap" -lt "$_need" ]; then
        _rest=$((_need - _gap))
        echo "[节流] ✗ 距${_gap_reason}仅 ${_gap}s，需间隔 ${_need}s（$(recruit_batch_gap_label "$MODE")）。"
        echo "        请再等 $((_rest/60)) 分 $((_rest%60)) 秒，或今天到此为止。"
        return 1
      fi
    fi
    check_hours || return 1
    case "$1" in --check|--check-greet) echo "[节流] 当前批间隔通过；未登记开批。"; return 0 ;; esac
  else
    # Use the timestamp captured at dispatch, even when the response arrived later.
    _action_day="${3% *}"
    _action_epoch="${3##* }"
    case "$_action_day" in ????-??-??) ;; *) return 2 ;; esac
    case "$_action_epoch" in ''|*[!0-9]*) return 2 ;; esac
    [ "${#_action_epoch}" -le 10 ] && [ "$_action_epoch" -le "$NOW" ] || return 2
    TODAY="$_action_day"
    NOW="$_action_epoch"
  fi
  printf '%s\t%s\tbatch\t1\n' "$TODAY" "$NOW" >> "$STATE" || return 16
  echo "[节流] ✓ 本批已开启（$(date '+%H:%M:%S')）。单批上限 ${BATCH_MAX} 个动作。"
  echo "        注意：受限项实际可跑数 = min(${BATCH_MAX}, 该项剩余日配额)，用 check 先核；"
  echo "        日累计不限的项（read/greet）则直接以 ${BATCH_MAX} 为单批上限。"
}

# ── session：登记开工 / 校验连续运行时长 / 重登记本班 ──
# 用法：
#   sh scripts/throttle.sh session          登记开工或校验时长（本班曾操作且空闲达到冷却时自动开新班）
#   sh scripts/throttle.sh session restart  重登记本班（要求"距最近一次实际动作"≥冷却时长）
#
# ⚠️ 2026-09-15 修死结：原实现下，一旦 span > SESSION_MAX，本函数每次都返回 1，
#    并提示"冷却后重新登记开工"，但重登记走的还是本函数、仍走同一分支
#    ⇒ 当天该闸自锁，无任何合法途径重开。现补 restart 模式闭环。
cmd_session() {
  risk_gate "登记本班" || return $?
  _mode="${1:-}"
  _start=$(account_last_epoch_of session)
  _cool=0

  if [ "$_mode" = --pause-wait ]; then
    check_hours >&2 || return 1
    [ "$_start" -gt 0 ] || return 1
    _activity=$(last_session_activity_epoch) || return 16
    [ "$_activity" -gt 0 ] || return 1
    _cwait=$(recruit_session_cooldown_seconds "$_activity")
    _wait=$((_activity + _cwait - NOW))
    _batch=$(last_epoch_of batch) || return 16
    if [ "$_batch" -gt 0 ]; then
      _bneed=$(batch_gap_need "$_batch")
      if [ "$((_batch + _bneed - NOW))" -gt "$_wait" ]; then
        _wait=$((_batch + _bneed - NOW))
      fi
    fi
    [ "$_wait" -gt 0 ] || _wait=0
    printf '%s\n' "$_wait"
    return 0
  fi

  if [ "$_mode" = "restart" ]; then
    if [ "$_start" -gt 0 ]; then
      _la=$(last_action_epoch)
      [ "$_la" -gt 0 ] && _cool=$((NOW - _la))
      _need_cool=$(recruit_session_cooldown_seconds "$_la")
      if [ "$_cool" -lt "$_need_cool" ]; then
        echo "[节流] ✗ 冷却未满：距最近一次动作仅 ${_cool} 秒（本班要求 ${_need_cool} 秒，3–5 分钟随机）。"
        echo "        本班已运行 $(( (NOW-_start)/60 )) 分钟 —— 请先真正停下来（boss shutdown）再来。"
        return 1
      fi
    fi
    check_hours || return 1
    printf '%s\t%s\tsession\t1\n' "$TODAY" "$NOW" >> "$ACCOUNT_STATE" || return 16
    echo "[节流] ✓ 已重登记本班（$(date '+%H:%M:%S')），连续运行计时归零。"
    echo "        冷却时长 ${_cool} 秒（本班要求 ≥${_need_cool} 秒，3–5 分钟随机）；"
    echo "        注意：批次间隔闸仍按"上批开启时间"独立计算，不受本操作影响。"
    return 0
  fi

  if [ "$_start" -gt 0 ]; then
    session_idle_check || return 16
    if [ "$_reopen" = 1 ]; then
      check_hours || return 1
      append_idle_session
      return $?
    fi
    _span=$((NOW - _start))
    _smax=$(recruit_session_max_seconds "$_start")
    _need_cool=$(recruit_session_cooldown_seconds "$(last_session_activity_epoch)")
    if [ "$_span" -gt "$_smax" ]; then
      echo "[节流] ✗ 本班已连续运行 $((_span/60)) 分钟（上限 $((_smax/60)) 分钟，本班按 55–65 分钟随机）。"
      echo "        两种处理：① sh scripts/throttle.sh session restart（歇 ${_need_cool} 秒，3–5 分钟随机后重登记）"
      echo "                  ② 今天到此为止，boss shutdown 收工。"
      [ "$_mode" != --reason-code ] || return 14
      return 1
    fi
    echo "[节流] 本班已运行 $((_span/60)) 分钟（上限 $((_smax/60)) 分钟，55–65 分钟随机）。"
  else
    printf '%s\t%s\tsession\t1\n' "$TODAY" "$NOW" >> "$ACCOUNT_STATE" || return 16
    _smax=$(recruit_session_max_seconds "$NOW")
    echo "[节流] ✓ 已登记开工（$(date '+%H:%M:%S')）。本班连续运行上限 $((_smax/60)) 分钟（55–65 分钟随机），到点歇 3–5 分钟。"
  fi
}

# ── status ／ status --human ──
cmd_status() {
  # 2026-09-25（执行单 P1-2）：--human 输出一行人可读汇总；不带参数保持原机读表格
  if [ "${1:-}" = "--human" ]; then
    _hu=""
    _hr=""
    for _t in greet reply resume; do
      _u=$(count_today "$_t"); _l=$(lim_of "$_t")
      if [ "$_l" = "$UNLIMITED" ]; then
        _hu="$_hu${_t}=${_u}(不限) "
      else
        _left=$((_l - _u)); [ "$_left" -lt 0 ] && _left=0
        _hu="$_hu${_t}=${_u}/${_l}(余${_left}) "
      fi
    done
    # 下次冷却：取最近一次 batch 后需等满本次实际休息（底线之上随机）；若无 batch 则显示下次可开批=现在
    _lb=$(last_epoch_of batch)
    if [ "$_lb" -gt 0 ]; then
      _next=$((_lb + $(batch_gap_need "$_lb")))
      if [ "$_next" -gt "$NOW" ]; then
        _m=$(( (_next - NOW) / 60 )); _s=$(( (_next - NOW) % 60 ))
        _hr="下次开批: ${_m}分${_s}秒后"
      else
        _hr="下次开批: 现在可开"
      fi
    else
      _hr="下次开批: 今日未开批,随时可开"
    fi
    # 风控状态
    if [ -f "$RISK_FLAG" ]; then _rf="🔴 风控: 锁存中"; else _rf="风控: 正常"; fi
    # 时段
    _hh=$(fmt_hm $HOUR_FROM)-$(fmt_hm $HOUR_TO)
    _gu=$(count_today greet)
    echo "今日已用: $_hu| $_hr | $_rf | 时段 ${_hh} | 招呼进度 ${_gu}/${GOAL_GREET} 档位=${MODE}"
    return 0
  fi
  echo "════════ BOSS 节流闸门 · 今日用量（$TODAY）════════"
  # 列宽说明：上限值一律用 ASCII（不限 → --），保证字节宽 = 显示宽，表格不错行
  printf '  %-8s %-10s %s\n' "类型" "已用/上限" "说明"
  for _t in read greet firstmsg followup2 askresume reply resume; do
    _u=$(count_today "$_t"); _l=$(lim_of "$_t")
    _mark=""; _note=""
    if [ "$_l" = "$UNLIMITED" ]; then
      _l="--"; _note="（不限）"
    else
      [ "$_u" -ge "$_l" ] && _mark="  ← 已用尽"
    fi
    printf '  %-8s %-10s %s%s%s\n' "$_t" "$_u / $_l" "$(label_of "$_t")" "$_note" "$_mark"
  done
  # ── 今日目标与进度（2026-12-04 新增，B2）──
  # 口径：目标只对"打招呼"设（平台额度约 200）；只做**软提醒**，不做硬封顶。
  #      "预计完成时间"是估算，假设写在括号里，别当成承诺。
  _gu=$(count_today greet)
  _left=$((GOAL_GREET - _gu)); [ "$_left" -lt 0 ] && _left=0
  if [ "$GOAL_GREET" -gt 0 ]; then
    _pct=$(( _gu * 100 / GOAL_GREET )); [ "$_pct" -gt 100 ] && _pct=100
  else
    _pct=0
  fi
  if [ "$_gu" -ge "$SOFT_WARN" ]; then
    _sw="🔴 已到软提醒线 ${SOFT_WARN}，建议今天收尾"
  else
    _sw="软提醒线 ${SOFT_WARN}（还差 $((SOFT_WARN - _gu)) 个）"
  fi
  echo "  ── 今日目标（B2）──"
  printf '  打招呼  %s / %s  [%s%%]  %s\n' "$_gu" "$GOAL_GREET" "$_pct" "$_sw"
  echo "  招呼后首条 今日 $(count_today firstmsg) 条（上限 ${FOLLOWUP_MAX}，不占「发消息」的 200）"
  if [ "$GOAL_GREET" -gt 0 ] && [ "$_left" -gt 0 ] && [ "$BATCH_MAX" -gt 0 ]; then
    _b=$(( (_left + BATCH_MAX - 1) / BATCH_MAX ))
    _work=$(( _left * EST_PER_PERSON ))
    _chunks=$(( (_work + SESSION_MAX - 1) / SESSION_MAX )); [ "$_chunks" -lt 1 ] && _chunks=1
    # 批间隔已取消（2026-12-23）：算 ETA 不再加批间休息，只加本班到点后的 3–5 分钟冷却。
    _gapx=$BATCH_GAP; [ "$SESSION_COOLDOWN" -gt "$_gapx" ] && _gapx=$SESSION_COOLDOWN
    _over=$(( (_chunks - 1) * _gapx ))
    _need=$(( _work + _over ))
    _eta=$(( NOW + _need ))
    _eta_s=$(date -d "@$_eta" '+%H:%M' 2>/dev/null || echo "约 ${_need} 秒后")
    printf '  剩余 %s 人 ｜ 当前档位 %s（单批 %s，无批间隔）→ 约 %s 批\n' \
      "$_left" "$MODE" "$BATCH_MAX" "$_b"
    printf '  预计完成 %s（还需 %s 小时 %s 分；按 %s 秒/人 + 每班 55–65 分钟后歇 3–5 分钟估）\n' \
      "$_eta_s" "$((_need / 3600))" "$(( (_need % 3600) / 60 ))" "$EST_PER_PERSON"
  elif [ "$_left" -eq 0 ] && [ "$GOAL_GREET" -gt 0 ]; then
    echo "  ✓ 今日已到目标 ${GOAL_GREET} 个（参考线，不是上限）；还能继续，以平台当天权益额度为准。"
  fi
  echo "  ── 口径：招呼 / 求简历 / 索要简历当天不限（平台额度封顶）；纯聊天回复 200/天，求简历不计入发消息 ──"
  echo "──────────────────────────────────────────────"
  _lb=$(last_epoch_of batch)
  if [ "$_lb" -gt 0 ]; then
    if [ "$BATCH_GAP" -gt 0 ]; then _gaptxt="间隔要求 ${BATCH_GAP}s"; else _gaptxt="无批间隔，可随时续下一批"; fi
    echo "  上批开启：$(date -d "@$_lb" '+%H:%M:%S' 2>/dev/null || echo "epoch=$_lb")（$_gaptxt）"
  else
    echo "  本日尚未开批。"
  fi
  _la=$(last_action_epoch)
  if [ "$_la" -gt 0 ]; then
    _cooln=$(recruit_session_cooldown_seconds "$_la")
    echo "  最近动作：$(date -d "@$_la" '+%H:%M:%S' 2>/dev/null || echo "epoch=$_la")（距今 $(( (NOW-_la)/60 )) 分钟 ｜ 本班重登记需歇 ${_cooln} 秒，3–5 分钟随机）"
  fi
  _ls=$(account_last_epoch_of session)
  if [ "$_ls" -gt 0 ]; then
    _smaxn=$(recruit_session_max_seconds "$_ls")
    echo "  本班开工：$(date -d "@$_ls" '+%H:%M:%S' 2>/dev/null || echo "epoch=$_ls")（已 $(( (NOW-_ls)/60 )) 分钟 / 上限 $((_smaxn/60)) 分钟，55–65 分钟随机）"
  fi
  echo "  单批上限：${BATCH_MAX} 个动作 ｜ 时段：$(fmt_hm $HOUR_FROM)–$(fmt_hm $HOUR_TO)"
  echo "  拦截入口：reply ← reply-text.sh ｜ resume ← request-resume.sh"
  echo "            read / greet / resume / askresume 当天不限，仅留痕；CLI 命令由 boss-run.sh 记账"
  echo "══════════════════════════════════════════════"
}

# ── riskblock：风控熔断锁存位（set / clear / show）──
cmd_riskblock() {
  _sub="${1:-show}"
  case "$_sub" in
    set)
      shift
      _why="${*:-（未注明原因）}"
      {
        echo "锁存时间: $(date '+%Y-%m-%d %H:%M:%S')"
        echo "原因: $_why"
      } > "$RISK_FLAG"
      echo "[节流] 🔴 风控熔断已锁存。此后 check / batch / session 一律拒绝。"
      echo "        被限期间不要重拉浏览器、不要自愈重启。"
      echo "        确认恢复后人工执行：sh scripts/throttle.sh riskblock clear"
      ;;
    clear)
      if [ ! -f "$RISK_FLAG" ]; then
        echo "[节流] 当前无锁存位，无需清除。"
        return 0
      fi
      echo "── 待清除的锁存内容 ──"
      sed 's/^/  /' "$RISK_FLAG" 2>/dev/null
      printf '%s\t%s\triskblock-clear\t1\n' "$TODAY" "$NOW" >> "$ACCOUNT_STATE"
      # ⚠️ 不删文件（本机删除保护会终止整条命令）→ 归档改名
      mv "$RISK_FLAG" "$RISK_FLAG.cleared-$(date '+%Y%m%d-%H%M%S')" || { echo "[节流] ✗ 归档失败"; return 1; }
      echo "[节流] ✓ 风控熔断已人工解除（已记账留痕，锁存文件归档未删除）。"
      ;;
    show|*)
      if [ -f "$RISK_FLAG" ]; then
        echo "[节流] 🔴 当前处于风控锁存状态："
        sed 's/^/  /' "$RISK_FLAG" 2>/dev/null
        return 3
      else
        echo "[节流] ✓ 无风控锁存位，动作闸正常。"
        return 0
      fi
      ;;
  esac
}

# ── lock：单写者锁（acquire / release / status）──
# 用法：
#   sh scripts/throttle.sh lock acquire "greet-batch-$$"   # 0=拿到；2=已有任务在跑
#   sh scripts/throttle.sh lock release "greet-batch-$$"   # 只释放自己的
#   sh scripts/throttle.sh lock release --force            # 人工接管（确认没人在跑）
#   sh scripts/throttle.sh lock status                     # 0=空闲；3=占用中
cmd_lock() {
  _sub="${1:-status}"
  case "$_sub" in
    acquire|release)
      mkdir "$LOCKF.guard" 2>/dev/null || { echo '[锁] 正在获取或释放，请稍后重试。' >&2; return 2; }
      trap 'rmdir "$LOCKF.guard" 2>/dev/null' EXIT
      trap 'exit 11' HUP INT TERM ;;
  esac
  case "$_sub" in
    acquire)
      _who="${2:-unknown-$$}"
      if [ -s "$LOCKF" ]; then
        _held=$(sed -n '1p' "$LOCKF" 2>/dev/null)
        echo "[锁] 已占用：${_held:-未知}。上轮异常退出时，确认已停止后再人工清理。" >&2
        return 2
      fi
      printf '%s\n%s\n%s\n' "$_who" "$NOW" "$TODAY $NOWHM" > "$LOCKF" || {
        echo "[锁] ✗ 写不进锁文件：$LOCKF —— 无法保证单写者，拒绝继续。" >&2
        return 4
      }
      echo "[锁] ✓ 已获取（$_who）"
      ;;
    release)
      if [ "${2:-}" = "--force" ]; then
        : > "$LOCKF" 2>/dev/null
        echo "[锁] ✓ 已强制释放"
        return 0
      fi
      _who="${2:-}"
      [ -f "$LOCKF" ] || return 0
      _held=$(sed -n '1p' "$LOCKF" 2>/dev/null)
      if [ -n "$_who" ] && [ "$_held" != "$_who" ]; then
        echo "[锁] 持有者是「$_held」，不是「$_who」——不释放（防止误放别人的锁）。"
        return 1
      fi
      : > "$LOCKF" || return 4
      echo "[锁] ✓ 已释放"
      ;;
    status|*)
      if [ -s "$LOCKF" ] 2>/dev/null; then
        _held=$(sed -n '1p' "$LOCKF" 2>/dev/null)
        _ep=$(sed -n '2p' "$LOCKF" 2>/dev/null)
        case "$_ep" in ''|*[!0-9]*) _ep=0 ;; esac
        _age=$((NOW - _ep)); [ "$_age" -lt 0 ] && _age=0
        echo "[锁] 占用中：${_held:-未知}（$((_age/60)) 分 $((_age%60)) 秒前获取）"
        return 3
      fi
      echo "[锁] 空闲"
      return 0 ;;
  esac
}

# ── mode：节奏档位一键切换（2026-12-04 新增，B6）──
# 为什么要有它：阈值散在几个环境变量里时，所谓"切保守档"靠人记参数，
#   记错一个就是"以为保守、其实没保守"。档位把整套阈值收成一个词。
# ⚠️ 换档只写 mode.cfg + mode.log（不写 state.tsv）：state 是动作流水，
#    掺进换档记录会把"距最近一次动作多久"算错，进而卡住 session restart。
cmd_mode() {
  _sub="${1:-show}"
  case "$_sub" in
    show|"--show"|"")
      echo "[档位] 当前：$MODE —— $(mode_desc "$MODE")"
      if [ "$BATCH_GAP" -gt 0 ]; then _gapshow="批间隔 ${BATCH_GAP}s 起（$(recruit_batch_gap_label "$MODE")）"; else _gapshow="批间隔 无（打完直接续下一批）"; fi
      if [ -n "${THROTTLE_SESSION_MAX:-}${THROTTLE_SESSION_COOLDOWN:-}" ]; then
        echo "       单批上限 ${BATCH_MAX} 个动作 ｜ ${_gapshow} ｜ 本班 ${SESSION_MAX}s ｜ 冷却 ${SESSION_COOLDOWN}s"
      else
        echo "       单批上限 ${BATCH_MAX} 个动作 ｜ ${_gapshow} ｜ 本班 55–65 分钟（随机）｜ 冷却 3–5 分钟（随机）"
      fi
      echo "       今日目标 ${GOAL_GREET}（软提醒 ${SOFT_WARN}）｜ 个性化首条上限 ${FOLLOWUP_MAX}"
      echo "       切换：sh scripts/throttle.sh mode balanced|conservative|off"
      ;;
    balanced|conservative|off)
      printf 'mode=%s\n' "$_sub" > "$MODE_FILE" || { echo "[档位] ✗ 写不进 $MODE_FILE" >&2; return 1; }
      printf '%s\t%s\t%s\n' "$TODAY" "$(date '+%H:%M:%S')" "$_sub" >> "$ACCOUNT_DIR/mode.log" 2>/dev/null
      echo "[档位] ✓ 已切到 $_sub —— $(mode_desc "$_sub")"
      if [ "$_sub" = "off" ]; then
        echo "       注意：off 档禁止批量 —— check 的非读动作、batch、session 全部拒绝。"
        echo "       只用于只读排查；要打人先切回 balanced 或 conservative。"
      else
        echo "       即时生效：单批上限 $(mode_batch_max "$_sub") ｜ 批间隔：无（打完直接续下一批）"
        echo "       ⚠️ 已开批次不受影响；下一次 batch 按新档位判定。"
      fi
      ;;
    *)
      echo "用法：sh scripts/throttle.sh mode balanced|conservative|off ｜ mode show" >&2
      return 2 ;;
  esac
}

case "${1:-status}" in
  riskblock) shift; cmd_riskblock "$@" ;;
  mode)   shift; cmd_mode "$@" ;;
  lock)    shift; cmd_lock "$@" ;;
  check)   shift; cmd_check "$@" ;;
  record)  shift; cmd_record "$@" ;;
  batch)   shift; cmd_batch "$@" ;;
  session) shift; cmd_session "$@" ;;
  status)  shift; cmd_status "$@" ;;
  *)
    echo "用法："
    echo "  sh scripts/throttle.sh check  <read|greet|reply|resume> [n]"
    echo "  sh scripts/throttle.sh record <read|greet|reply|resume> [n]"
    echo "  sh scripts/throttle.sh batch --check  # 只查询，不登记开批"
    echo "  sh scripts/throttle.sh session          # 登记开工 / 校验连续运行时长达标"
    echo "  sh scripts/throttle.sh session restart  # 重登记本班（需冷却 ≥$((SESSION_COOLDOWN / 60)) 分钟）"
    echo "  sh scripts/throttle.sh status     # 今日用量（含目标/进度/预计完成时间）"
    echo "  sh scripts/throttle.sh mode balanced|conservative|off  # 节奏档位一键切（B6）"
    echo "  sh scripts/throttle.sh status --human  # 一行人工可读汇总（2026-09-25 P1-2）"
    echo "  sh scripts/throttle.sh riskblock set <原因>  # 🔴 风控熔断锁存（触发后所有动作闸拒绝）"
    echo "  sh scripts/throttle.sh riskblock clear      # 人工解除（确认风控已自然恢复后）"
    echo "  sh scripts/throttle.sh lock acquire \"谁-\$\$\"  # 单写者锁（并发第二个被拒，返回 2）"
    echo "  sh scripts/throttle.sh lock status           # 看锁在谁手上（3=占用中）"
    echo "  sh scripts/throttle.sh lock release --force  # 人工强制释放（确认没人在跑）"
    exit 2 ;;
esac
