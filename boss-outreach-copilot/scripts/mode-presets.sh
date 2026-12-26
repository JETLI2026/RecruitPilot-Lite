#!/bin/sh
# mode-presets.sh —— 节奏档位的**唯一来源**（2026-12-04 新增，B2/B6）
# ════════════════════════════════════════════════════════════════
# 为什么单独成文件：
#   档位阈值同时被 throttle.sh（闸门）和 greet-batch.sh（单批上限）读到。
#   两处各写一份必然漂移 —— 漂移的后果是"闸门按 30 拦、编排器按 40 打"，
#   于是最后 10 个人没有闸门保护。设计原则第 4 条：改一处、全生效。
#
# 2026-12-23 业务确认：取消批间隔（两档都为 0）。VIY 在 BOSS 上也只写"动作间隔 ≥3 秒"，
#   没有"打完一批歇一会儿"这层；批间隔只是我们自己加的保险，200 个目标下帮不上忙，去掉。
#   单批上限仍保留（平衡 40 / 求稳 30），人与人的随机间隔仍由 pacing.sh 管；
#   每批之间直接续下一批。THROTTLE_BATCH_GAP 环境变量保留（测试用），设成非 0 时仍按旧口径判定。
# 本班复核与冷却独立，由下面的函数提供。
#
# 用法（被 source，不单独执行）：
#   . "$DIR/mode-presets.sh"
#   mode_batch_max balanced   → 40
#   mode_batch_gap balanced   → 0（无批间隔）

mode_batch_max() {
  case "$1" in
    balanced)     echo 40 ;;
    conservative) echo 30 ;;
    *)            echo 0 ;;
  esac
}

mode_batch_gap() {
  case "$1" in
    balanced|conservative) echo 0 ;;
    *)                     echo 0 ;;
  esac
}

# 批间隔已取消：默认返回 0（无休息）。THROTTLE_BATCH_GAP 显式指定时仍按该值（测试/应急用）。
recruit_batch_gap_seconds() {
  if [ -n "${THROTTLE_BATCH_GAP:-}" ]; then printf '%s\n' "$THROTTLE_BATCH_GAP"; return 0; fi
  printf '%s\n' 0
}

recruit_batch_gap_label() {
  echo '无批间隔（直接续下一批）'
}

mode_valid() {
  case "$1" in balanced|conservative|off) return 0 ;; *) return 1 ;; esac
}

mode_desc() {
  case "$1" in
    balanced)     echo "平衡（单批 40，打完直接续下一批）" ;;
    conservative) echo "求稳铺开（单批 30，打完直接续下一批）" ;;
    off)          echo "只读排查（禁止批量，不产生批次）" ;;
    *)            echo "未知档位" ;;
  esac
}

# Reading a key on Windows should not launch a pipeline of four processes per gate.
mode_cfg_read() {
  MODE_CFG_VALUE="$3"
  [ -f "$1" ] || return 0
  while IFS= read -r _cfg_line || [ -n "$_cfg_line" ]; do
    case "$_cfg_line" in
      "$2="*)
        _cfg_raw=${_cfg_line#*=}
        _cfg_clean=${_cfg_raw%%#*}
        if [ "$_cfg_clean" != "$_cfg_raw" ]; then
          while [ "$_cfg_clean" != "${_cfg_clean%[[:space:]]}" ]; do
            _cfg_clean=${_cfg_clean%[[:space:]]}
          done
        fi
        while [ "$_cfg_clean" != "${_cfg_clean#* }" ]; do
          _cfg_clean="${_cfg_clean%% *}${_cfg_clean#* }"
        done
        _cfg_clean=${_cfg_clean%"$(printf '\r')"}
        MODE_CFG_VALUE="${_cfg_clean:-$3}"
        break ;;
    esac
  done < "$1"
}

# 读当前档位（文件里一行 mode=xxx）；文件缺失或写坏一律回落 balanced
mode_current() {
  _f="${1:-}"
  _m=""
  [ -n "$_f" ] && [ -f "$_f" ] && _m=$(sed -n 's/^mode=//p' "$_f" 2>/dev/null | head -1 | tr -d ' \r')
  [ -n "$_m" ] || _m=balanced
  mode_valid "$_m" || _m=balanced
  printf '%s' "$_m"
}

# 2026-12-23：本班时长改为 55–65 分钟随机、休息改为 3–5 分钟随机（按班次起点/最近动作时间确定性取值，
# 同一班次内算出来始终一致；不再固定 60 分/5 分避开机械整点）。测试可用 THROTTLE_SESSION_MAX/COOLDOWN 固定。
recruit_session_max_seconds() {
  if [ -n "${THROTTLE_SESSION_MAX:-}" ]; then printf '%s\n' "$THROTTLE_SESSION_MAX"; return 0; fi
  # 2026-12-25 业务确认：时间节律统一毫秒单位；随机粒度到毫秒（值域不变：55–65 分钟 = 3,300,000–3,900,000ms），返回值仍为秒供 throttle 比较
  case "${1:-}" in
    ''|*[!0-9]*) printf '%s\n' 3600 ;;
    *) _ms=$((3300000 + ($1 % 601000))); printf '%s\n' $((_ms / 1000)) ;;
  esac
}

recruit_session_cooldown_seconds() {
  if [ -n "${THROTTLE_SESSION_COOLDOWN:-}" ]; then printf '%s\n' "$THROTTLE_SESSION_COOLDOWN"; return 0; fi
  # 冷却 3–5 分钟 = 180,000–300,000ms（毫秒级随机）
  case "${1:-}" in
    ''|*[!0-9]*) printf '%s\n' 240 ;;
    *) _ms=$((180000 + ($1 % 121000))); printf '%s\n' $((_ms / 1000)) ;;
  esac
}
