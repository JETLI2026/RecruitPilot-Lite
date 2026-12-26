#!/bin/sh
# preflight-card.sh —— 一键只读体检（2.0.33，2026-12-22）
# ════════════════════════════════════════════════════════════════
# 为什么需要：开工前要依次跑 6+ 条命令才知道能不能干活（熔断位、撞车开关、
#   屏蔽名单、CLI 版本、浏览器端口、锁）。本脚本合并成一条**纯只读**命令，
#   输出一页状态卡；不写任何状态、不占配额、不启动浏览器。
#
# 用法：
#   sh scripts/preflight-card.sh            # 输出状态卡
#   sh scripts/preflight-card.sh --quiet    # 静默模式：只打印 ⛔ 硬伤行（全绿时无输出）
#
# 退出码：0=全部正常或只有提示；1=有 ⛔ 硬伤（别开工）
# 数据源（全部只读）：
#   .throttle/risk-blocked、collide.cfg、avoid-list.tsv、mode.cfg、
#   state.tsv（本班 session 行）、run.lock、greet-quota-stop
#   CLI 版本（boss version，只读命令）、53470 端口
set -u
DIR=$(cd "$(dirname "$0")" && pwd)
STATE="$DIR/../.throttle"
QUIET=0
[ "${1:-}" = "--quiet" ] && QUIET=1

hard=0
line() { [ "$QUIET" = 1 ] && return 0; printf '%s\n' "$1"; }
# 硬伤行两种模式都打印（--quiet 下只剩这一种行，配合退出码 1 给脚本用）
hardline() { hard=1; printf '%s\n' "$1"; }

line "═══ RecruitPilot 开工体检（只读）═══ $(date '+%Y-%m-%d %H:%M')"

# ① 风控熔断位
if [ -f "$STATE/risk-blocked" ]; then
  hardline "⛔ 风控熔断锁存中：$(head -2 "$STATE/risk-blocked" | tr '\r\n' '  ')"
  line "   解锁（人工确认平台恢复后）：sh scripts/throttle.sh riskblock clear"
else
  line "✓ 风控熔断：无锁存"
fi

# ② 撞车开关（collide.cfg 已停用，仅提示；同事沟通过只提示不拦截）
if [ -f "$STATE/collide.cfg" ]; then
  _c=$(cut -f3 "$STATE/collide.cfg" 2>/dev/null | head -1)
  line "✓ 撞车判定：走台账标记（旧 collide.cfg 已停用；备注：${_c:-无}）"
else
  line "✓ 撞车判定：走台账标记（无旧配置文件）"
fi

# ③ 屏蔽名单
if [ -f "$STATE/avoid-list.tsv" ]; then
  _n=$(grep -vc '^[[:space:]]*$\|^#' "$STATE/avoid-list.tsv" 2>/dev/null || echo 0)
  line "✓ 内部关系人屏蔽：${_n} 条在册"
else
  line "△ 屏蔽名单：文件不存在（sh scripts/avoid.sh list 核对）"
fi

# ④ 只读档位
_m=$(sed -n 's/^mode=//p' "$STATE/mode.cfg" 2>/dev/null | head -1 | tr -d ' \r')
case "${_m:-balanced}" in
  balanced)     line "✓ 节奏档位：平衡（单批 40 / 无批间隔，打完直接续下一批）" ;;
  conservative) line "✓ 节奏档位：保守（单批 30 / 无批间隔，打完直接续下一批）" ;;
  off)          hardline "⛔ 节奏档位：off（只读排查，禁止批量）" ;;
  *)            line "△ 节奏档位：无法识别（回落 balanced）" ;;
esac

# ⑤ 账号运行锁（空文件=锁已被释放但文件残留，不算占用）
if [ -f "$STATE/run.lock" ] && [ -s "$STATE/run.lock" ]; then
  _owner=$(head -1 "$STATE/run.lock" 2>/dev/null | tr -d '\r')
  line "△ 账号运行锁：被「$_owner」占用（同账号别并行跑两个入口）"
else
  line "✓ 账号运行锁：空闲"
fi

# ⑥ 当日额度停机位
if [ -f "$STATE/greet-quota-stop" ]; then
  _d=$(cat "$STATE/greet-quota-stop" 2>/dev/null | tr -d '\r')
  case "$_d" in
    "$(date '+%Y-%m-%d')") hardline "⛔ 今日招呼额度已用完（平台停机锁存）" ;;
    ????-??-??)            line "✓ 额度停机：上次在 $_d，今日未触发" ;;
    *)                     line "△ 额度停机记录无法核实，请人工核对" ;;
  esac
else
  line "✓ 额度停机：今日未触发"
fi

# ⑦ CLI 版本（只读命令，不碰页面）
_boss=$(command -v boss 2>/dev/null)
if [ -n "$_boss" ]; then
  _v=$(boss version 2>/dev/null | head -1)
  case "$_v" in
    *0.8.13*) line "✓ CLI 版本：$_v" ;;
    *)        hardline "⛔ CLI 版本不是 0.8.13（当前：${_v:-未识别}）。本包只放行已核对模块的 0.8.13" ;;
  esac
else
  hardline "⛔ 未找到 boss 命令：npm install -g @viyzhu/boss-cli-fork@0.8.13"
fi

# ⑧ 浏览器端口（只读探测，不拉起浏览器）
if netstat -an 2>/dev/null | grep -q ':53470.*LISTENING'; then
  line "✓ 浏览器：53470 在线"
else
  line "△ 浏览器：未在线（干活前先拉热；本脚本不代拉）"
fi

# ⑨ 待核动作
if [ -f "$STATE/pending-action.tsv" ] && [ -s "$STATE/pending-action.tsv" ]; then
  line "△ 存在待核动作（pending-action.tsv 非空），新写动作会被拒（rc=16）；先核旧动作"
fi

line "═══"
if [ "$hard" -eq 1 ]; then
  exit 1
fi
exit 0
