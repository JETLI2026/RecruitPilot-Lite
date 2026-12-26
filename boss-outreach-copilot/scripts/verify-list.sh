#!/bin/sh
# Validate the advertised rows of a read-only list. Visible does not prove full coverage.
case "${1:-}" in
  --all-unread)
    [ "$#" -eq 2 ] || { echo '用法：verify-list.sh --all-unread 文件' >&2; exit 2; }
    awk '
      {sub(/\r$/, "")}
      /^未读筛选：共 [0-9]+ 人（已读取全部 [0-9]+ 人，已到底，按未读角标筛选）。$/ {
        if (headers || details || kind != "") bad=1
        kind="complete"
        split($0, a, "：共 "); split(a[2], b, " "); visible=b[1]+0
        split($0, c, "已读取全部 "); split(c[2], d, " "); loaded=d[1]+0
        if (visible > loaded) bad=1
        headers++; next
      }
      /^未读筛选：共 [0-9]+ 人（已读取 [0-9]+ 人，达到安全滚动上限截断（仍有更多未读入），按未读角标筛选）。$/ {
        if (headers || details || kind != "") bad=1
        kind="partial"
        split($0, a, "：共 "); split(a[2], b, " "); visible=b[1]+0
        split($0, c, "已读取 "); split(c[2], d, " "); loaded=d[1]+0
        if (visible > loaded) bad=1
        headers++; next
      }
      /^候选人明细：$/ {
        details++
        if (headers != 1 || details != 1) bad=1
        next
      }
      /^候选人明细：暂无。$/ {
        details++; empty=1
        if (headers != 1 || details != 1 || visible != 0) bad=1
        next
      }
      /^[[:space:]]*[0-9]+\. / {
        rows++
        if (headers != 1 || details != 1 || empty) bad=1
        line=$0; sub(/^[[:space:]]*/, "", line); idx=line; sub(/\..*$/, "", idx)
        if (idx+0 != rows) bad=1
        if ($0 !~ /^[[:space:]]*[0-9]+\. [^｜[:space:]]/) bad=1
        n=split($0, parts, "｜"); found=0
        for (i=2; i<=n; i++) if (parts[i] ~ /^未读:[1-9][0-9]*$/) {found=1; break}
        if (!found) bad=1
        next
      }
      /^$/ {next}
      {bad=1}
      END {
        shape=(headers==1 && details==1 && rows==visible && loaded>=0 && !bad)
        if (visible+0==0) shape=shape && empty && rows==0
        else shape=shape && !empty && rows==visible
        if (!shape) exit 1
        if (kind=="partial") exit 3
        exit 0
      }' "$2"
    exit "$?"
    ;;
  --visible|--unread)
    mode="$1"; shift
    awk -v mode="$mode" '
      {sub(/\r$/, "")}
      /^沟通列表/ {
        if (mode!="--visible" || details) bad=1
        if ($0 ~ /^沟通列表共 [0-9]+ 人，其中 [0-9]+ 人有未读消息（已读取全部 [0-9]+ 人，已到底）。$/) {
          split($0, a, "已读取全部 "); split(a[2], b, " ")
          if (b[1]+0 != $2+0) bad=1
        } else if ($0 !~ /^沟通列表共 [0-9]+ 人，其中 [0-9]+ 人有未读消息。$/) {
          bad=1
        }
        headers++; total=$2+0
        if ($4+0>total) bad=1
        next
      }
      /^未读筛选/ {
        if (mode!="--unread" ||
            $0 !~ /^未读筛选：共 [0-9]+ 人（从全量列表按未读角标筛选）。$/ ||
            details) bad=1
        headers++; total=$2+0
        next
      }
      /^候选人明细：/ {
        details++
        if (headers!=1 || $0 !~ /^候选人明细：(暂无。)?$/) bad=1
        if ($0 ~ /暂无。$/) empty=1
        next
      }
      /^[[:space:]]*[0-9]+\./ {
        rows++
        if (details!=1 || $0+0!=rows || $0 !~ /^[[:space:]]*[0-9]+\. [^｜[:space:]]/) bad=1
      }
      END {
        exit !(headers==1 && details==1 && rows==total &&
          (total>0 ? !empty : empty) && !bad)
      }' "$1"
    exit "$?"
    ;;
  --limit)
    [ "$#" -eq 3 ] || { echo '用法：verify-list.sh --limit 数量 文件' >&2; exit 2; }
    limit=$2
    case "$limit" in ''|*[!0-9]*|0) echo 'limit 必须是正整数。' >&2; exit 2 ;; esac
    file=$3
    awk -v limit="$limit" '
      {sub(/\r$/, "")}
      /^沟通列表/ {
        headers++
        total=$2+0
        if ($4+0>total) bad=1
        if ($0 ~ /^沟通列表共 [0-9]+ 人，其中 [0-9]+ 人有未读消息（已读取全部 [0-9]+ 人，已到底）。$/) {
          split($0, a, "已读取全部 "); split(a[2], b, " ")
          if (b[1]+0 != total) bad=1
        } else if ($0 ~ /^沟通列表共 [0-9]+ 人，其中 [0-9]+ 人有未读消息（已读取 [0-9]+ 人，按 --limit [0-9]+ 截断（仍有更多未读入））。$/) {
          split($0, a, "已读取 "); split(a[2], b, " ")
          split($0, c, "--limit "); split(c[2], d, " ")
          if (b[1]+0 != total || d[1]+0 != limit+0) bad=1
        } else bad=1
        next
      }
      /^未读筛选/ {bad=1}
      /^候选人明细：/ {
        details++
        if (headers!=1 || $0 !~ /^候选人明细：(暂无。)?$/) bad=1
        if ($0 ~ /暂无。$/) empty=1
        next
      }
      /^[[:space:]]*[0-9]+\./ {
        rows++
        if (details!=1 || $0+0!=rows || $0 !~ /^[[:space:]]*[0-9]+\. [^｜[:space:]]/) bad=1
      }
      END {
        exit !(headers==1 && details==1 && rows==total &&
          (total>0 ? !empty : empty) && !bad)
      }' "$file"
    exit "$?"
    ;;
esac
# Accept only an unfiltered, untruncated list with a contiguous set of records.
awk '
  {sub(/\r$/, "")}
  /^沟通列表/ {
    headers++
    if ($0 !~ /^沟通列表共 [0-9]+ 人，其中 [0-9]+ 人有未读消息（已读取全部 [0-9]+ 人，已到底）。$/ || rows) bad=1
    total=$2+0
    if ($4+0>total || $6+0!=total) bad=1
    next
  }
  /^未读筛选/ {bad=1}
  /^[[:space:]]*[0-9]+\./ {
    rows++
    if ($0+0!=rows || $0 !~ /^[[:space:]]*[0-9]+\. [^｜[:space:]]/) bad=1
  }
  END {exit !(headers==1 && total>0 && rows==total && !bad)}' "$1"
