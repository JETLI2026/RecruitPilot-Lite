#!/bin/sh
# Source from a writer holding the recruitment lock. Keep an unresolved action across restarts.
ACTION_DIR="$DIR/../.throttle"
ACTION_PENDING="$ACTION_DIR/pending-action.tsv"
ACTION_HISTORY="$ACTION_DIR/action-receipts.tsv"
ACTION_TODO="$ACTION_DIR/pending-followup.tsv"

# Exit 0: already sent. Exit 1: new action or reviewed as not sent.
# Any other status, including unreadable history, keeps the action blocked.
action_send_status() {
  [ -e "$ACTION_HISTORY" ] || return 1
  [ -f "$ACTION_HISTORY" ] && [ -r "$ACTION_HISTORY" ] || return 2
  ACTION_KIND="$1" ACTION_NAME="$2" ACTION_JOB="$3" ACTION_CUTOFF="${4:-}" \
    ACTION_SCOPE="${5:-}" awk -F '\t' '
      $2 == ENVIRON["ACTION_KIND"] && $3 == ENVIRON["ACTION_NAME"] &&
      ($4 == ENVIRON["ACTION_JOB"] ||
       (ENVIRON["ACTION_JOB"] != "" && $8 == "ledger-v1" && $9 == ENVIRON["ACTION_JOB"])) {
        if (ENVIRON["ACTION_SCOPE"] != "" && $5 != ENVIRON["ACTION_SCOPE"]) next
        if (ENVIRON["ACTION_CUTOFF"] != "" && substr($1,1,15) < ENVIRON["ACTION_CUTOFF"]) next
        sub(/\r$/, "", $6)
        if ($6 == "confirmed" || $6 == "reviewed-confirmed") sent=1
        else if ($6 !~ /^(reviewed-not-done|not-sent|nofound|dupe)$/) unknown=1
      }
      END {if (unknown) exit 3; if (sent) exit 0; exit 1}' "$ACTION_HISTORY"
}

# The receipt stores the greeting timestamp before projecting into the legacy three-column queue.
# Leave pending in place until the queue row is durable. Its exact contents survive a retry.
action_complete_followup_pending() {
  _greet_id=$(cut -f 1 "$ACTION_PENDING") && [ -n "$_greet_id" ] || return 2
  [ -f "$ACTION_HISTORY" ] || return 1
  _followup_row=$(ACTION_ID="$_greet_id" awk -F '\t' '
    $1 == ENVIRON["ACTION_ID"] && $2 == "greet" && $6 ~ /^(confirmed|reviewed-confirmed)$/ && $7 ~ /^[0-9]+$/ {
      print $7 "\t" $3 "\t" $4; found=1
    }
    END {if (!found) exit 1}' "$ACTION_HISTORY") || return "$?"
  if [ -e "$ACTION_TODO" ]; then
    [ -f "$ACTION_TODO" ] && [ -r "$ACTION_TODO" ] || return 2
    FOLLOWUP_ROW="$_followup_row" awk '
      {line=$0; sub(/\r$/, "", line); if (line == ENVIRON["FOLLOWUP_ROW"]) found=1; print}
      END {if (!found) print ENVIRON["FOLLOWUP_ROW"]}' "$ACTION_TODO" > "$ACTION_TODO.tmp" || return 2
  else
    printf '%s\n' "$_followup_row" > "$ACTION_TODO.tmp" || return 2
  fi
  mv -fT -- "$ACTION_TODO.tmp" "$ACTION_TODO" &&
    mv -fT -- "$ACTION_PENDING" "$ACTION_DIR/last-resolved-action.tsv"
}

action_ready() {
  if [ -e "$ACTION_PENDING" ]; then
    if [ "${1:-}" = --recover-followup ] && action_complete_followup_pending; then
      return 0
    fi
    echo '存在待核动作，先用 action-review.sh show 查看编号，再用 action-review.sh verify <编号> 查看核对方法。无法确认时保持待核，不重发。' >&2
    return 1
  fi
}

action_begin() {
  action_ready || return 1
  [ "$#" -ge 3 ] && [ "$#" -le 5 ] || return 1
  _receipt_tab=$(printf '\t')
  case "$1$2$3${4:-}${5:-}" in *"$_receipt_tab"*|*'
'*) echo '动作字段包含制表符或换行' >&2; return 1 ;; esac
  _action_id="$(date '+%Y%m%d-%H%M%S')-$$-${ACTION_SEQUENCE:-0}"
  ACTION_SEQUENCE=$((${ACTION_SEQUENCE:-0} + 1))
  (set -C; printf '%s\t%s\t%s\t%s\t%s\t%s\t%s\n' "$_action_id" "$1" "$2" "$3" "${ACTION_ROUND:--}" "${4:-}" "${5:-}" > "$ACTION_PENDING") || {
    echo '无法保存动作待核记录，未执行平台动作。' >&2
    return 1
  }
  BOSS_ACTION_ID="$_action_id"
  export BOSS_ACTION_ID
}

run_recruitpilot_python() (
  cd "$DIR/.." || exit 2
  _ledger_python="${PYTHON_BIN:-}"
  if [ -z "$_ledger_python" ]; then
    _ledger_python=$(ls -d "$HOME"/.workbuddy/binaries/python/versions/*/python.exe 2>/dev/null | sort | tail -1)
  fi
  [ -n "$_ledger_python" ] || _ledger_python=python3
  "$_ledger_python" -B "$@"
)

run_ledger_actions() {
  run_recruitpilot_python scripts/ledger-actions.py "$@"
}

action_finish() {
  _receipt=$(cut -f 1-5 "$ACTION_PENDING") && [ -n "$_receipt" ] || return 1
  _background=$(cut -f 6 -s "$ACTION_PENDING") || return 1
  _screen_rating=$(cut -f 7 -s "$ACTION_PENDING") || return 1
  _receipt_tab=$(printf '\t')
  _stored_status=""
  if [ -e "$ACTION_HISTORY" ]; then
    _stored_status=$(ACTION_ID="${_receipt%%"$_receipt_tab"*}" awk -F '\t' '
      $1 == ENVIRON["ACTION_ID"] && $2 != "tencent" {status=$6} END {if (status != "") print status}' "$ACTION_HISTORY") || return 1
  fi
  case "$_stored_status:$1" in
    :*|confirmed:reviewed-confirmed|reviewed-confirmed:confirmed) ;;
    *) [ "$_stored_status" = "$1" ] || return 1 ;;
  esac
  _pending_kind=$(printf '%s\n' "$_receipt" | cut -f 2)
  _ledger_event=0
  case "$_pending_kind:$1" in
    greet:confirmed|request:confirmed|firstmsg:confirmed|followup2:confirmed|agree:confirmed|reply:confirmed|\
    greet:reviewed-confirmed|request:reviewed-confirmed|firstmsg:reviewed-confirmed|followup2:reviewed-confirmed|agree:reviewed-confirmed|reply:reviewed-confirmed)
      _ledger_event=1 ;;
  esac
  if [ -z "$_stored_status" ]; then
    if [ "$_ledger_event" = 1 ]; then
      _event_epoch=$(date '+%s') || return 1
      printf '%s\t%s\t%s\tledger-v1\t%s\t%s\t%s\n' "$_receipt" "$1" "$_event_epoch" "${ACTION_LEDGER_JOB:-}" "$_background" "$_screen_rating" >> "$ACTION_HISTORY" || return 1
    else
      printf '%s\t%s\n' "$_receipt" "$1" >> "$ACTION_HISTORY" || return 1
    fi
  fi
  case "$_pending_kind:$1" in
    greet:confirmed|greet:reviewed-confirmed)
      # A timed-out CLI did not reach boss-run normal-return accounting.
      # A human-confirmed greeting is counted once when this receipt resolves.
      if [ "$1" = "reviewed-confirmed" ]; then
        _reviewed_id=${_receipt%%"$_receipt_tab"*}
        THROTTLE_RECORD_ID="$_reviewed_id" sh "$DIR/throttle.sh" record greet 1 >/dev/null || return 16
      fi
      action_complete_followup_pending || return 1 ;;
    *) mv -fT -- "$ACTION_PENDING" "$ACTION_DIR/last-resolved-action.tsv" || return 1 ;;
  esac
  if [ "$_ledger_event" = 1 ]; then
    _ledger_id=${_receipt%%"$_receipt_tab"*}
    run_ledger_actions apply "$_ledger_id" || echo "动作有确认回执，台账待补记：$_ledger_id。使用 ledger-actions.sh apply 只补账。" >&2
  fi
}
