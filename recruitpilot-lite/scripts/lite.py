"""RecruitPilot Lite 0.1.0: offline business utilities, no browser/network.
Use only an isolated copy of the ledger until actual integration is accepted.
"""
import argparse
import csv
import hashlib
import json
import os
import re
import shutil
import tempfile
from pathlib import Path
from datetime import datetime, timezone

HEADER = ["序号", "姓名", "应聘岗位", "现职/背景", "评级", "状态", "来源轮次", "简历路径", "备注",
          "in_moka_pool", "moka_app_id", "moka_in_at", "moka_stage", "recommend_at", "recommend_to",
          "interview_at", "reject_reason"]
ACTIONS = {"greet": "已打招呼", "reply": "已回复", "request": "已要简历", "agree": "简历已收"}
FAQ_TOPICS = ("工作时间", "出差", "工作地点", "岗位职责", "薪酬")
STAGES = ["", "未触达", "初筛通过", "已打招呼", "已回复", "已要简历", "简历已收", "已归档", "简历已入库", "已推荐", "已约面"]


def key(name, job):
    if not name.strip() or not job.strip():
        raise ValueError("姓名和明确岗位必填")
    return name.strip(), job.strip()


def recommend(raw, expected):
    titles = re.findall(r"^当前岗位：(.+)$", raw, re.M)
    if titles != [expected]:
        raise ValueError("当前岗位未精确匹配")
    cards = []
    for line in raw.splitlines():
        m = re.match(r"^\s*- \d+\. (.+?)｜(.+)$", line)
        if m:
            name, data = m.groups()
            name = re.sub(r"\s*\|\s*看过$", "", name).strip()
            fields = data.split("｜")
            if ("可打招呼" in fields) == ("已打招呼" in fields):
                raise ValueError("卡片招呼状态不明")
            cards.append({"name": name, "available": "可打招呼" in fields, "profile": data[:1200]})
        elif cards and line.strip().startswith("优势:"):
            cards[-1]["profile"] += "｜" + line.strip()[:500]
    count = re.search(r"推荐列表（按来源分组）：共 (\d+) 人", raw)
    if count and int(count.group(1)) != len(cards):
        raise ValueError("推荐人数与明细不一致")
    if not count and "推荐列表为空。" not in raw:
        raise ValueError("没有可核实的推荐列表")
    if not cards and count and int(count.group(1)):
        raise ValueError("推荐名单缺失")
    return {"job": expected, "cards": cards}


def unread(raw):
    head = re.search(r"^未读筛选(?:（[^\n]+?）)?：共 (\d+) 人[^\n]*", raw, re.M)
    if not head:
        raise ValueError("未读列表未核实")
    rows = []
    for line in raw.splitlines():
        m = re.match(r"^(\d+)\. ([^｜]+)｜([^｜]+)｜未读:(\d+)(?:｜(.*))?$", line)
        if m:
            n, name, job, count, summary = m.groups()
            if int(n) != len(rows) + 1 or int(count) < 1:
                raise ValueError("未读序号/角标异常")
            rows.append({"name": name, "job": job, "unread": int(count), "summary": (summary or "")[:600]})
    if len(rows) != int(head.group(1)):
        raise ValueError("未读人数与明细不一致")
    return {"coverage": "complete" if "已到底" in head.group(0) else "partial",
            "count": len(rows), "rows": rows}


def require_sandbox(path):
    if not (path.parent / ".recruitpilot-lite-sandbox").is_file():
        raise ValueError("本候选仅写隔离工作区；请先使用 init 建立候选工作区")


def read_ledger(path):
    if not path.exists():
        return HEADER[:], []
    with path.open(encoding="utf-8-sig", newline="") as f:
        reader = csv.DictReader(f)
        fields = reader.fieldnames or []
        if len(fields) != len(set(fields)) or not set(HEADER) <= set(fields):
            raise ValueError("台账列不符合原 17 列契约")
        rows = list(reader)
    if any(None in row or any(v is None for v in row.values()) for row in rows):
        raise ValueError("台账行字段不完整")
    return fields, rows


def find_row(rows, name, job):
    matches = [r for r in rows if key(r["姓名"], r["应聘岗位"]) == key(name, job)]
    if len(matches) > 1:
        raise ValueError("该姓名及岗位已有重复台账行，待人工合并")
    return matches[0] if matches else None


def write_ledger(path, fields, rows):
    require_sandbox(path)
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=".ledger-", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8-sig", newline="") as f:
            writer = csv.DictWriter(f, fieldnames=fields)
            writer.writeheader()
            writer.writerows(rows)
        os.replace(tmp, path)
    finally:
        if os.path.exists(tmp):
            os.unlink(tmp)


def plan(pool, decisions, ledger_path, job):
    _, rows = read_ledger(ledger_path)
    choices = {}
    for d in decisions:
        n = d["name"].strip()
        if n in choices:
            raise ValueError("本屏重复决定")
        choices[n] = d
    out = []
    for card in pool["cards"]:
        d = choices.get(card["name"], {})
        if d.get("decision") != "greet" or not card["available"]:
            continue
        if not str(d.get("basis", "")).strip():
            raise ValueError("缺少岗位匹配依据")
        if sum(c["name"] == card["name"] for c in pool["cards"]) != 1:
            continue  # 只在实际可见屏内存在歧义才留人工，不全历史扫描
        old = find_row(rows, card["name"], job)
        if old and old["状态"] not in ("", "未触达", "初筛通过"):
            continue
        rating=d.get("rating")
        if rating is not None and (type(rating) is not int or rating not in (1,2,3)):
            raise ValueError("星级须为整数 1、2、3；未知留空，禁止猜测")
        out.append({"name": card["name"], "job": job, "basis": d["basis"], "rating": rating})
    return out


def update_ledger(path, name, job, state, note, resume=None, rating=None):
    fields, rows = read_ledger(path)
    row = find_row(rows, name, job)
    if not row:
        row = dict.fromkeys(fields, "")
        row.update({"序号": str(max([int(r["序号"]) for r in rows if r["序号"].isdigit()] or [0])+1),
                    "姓名": name, "应聘岗位": job})
        rows.append(row)
    # Unknown or human-maintained stage is never overwritten.
    old = row["状态"]
    if old in STAGES and state in STAGES and STAGES.index(state) >= STAGES.index(old):
        row["状态"] = state
    if note and note not in row["备注"].split("\n"):
        row["备注"] = "\n".join(filter(None, (row["备注"], note)))
    if rating in (1,2,3) and not row["评级"]:
        row["评级"] = "⭐"*rating
    if resume:
        row["简历路径"] = resume
    write_ledger(path, fields, rows)
    return row


def journal(path):
    if not path.exists():
        return []
    return json.loads(path.read_text(encoding="utf-8"))


def save_journal(path, records):
    require_sandbox(path)
    fd, temp = tempfile.mkstemp(dir=path.parent, prefix=".actions-")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(records, f, ensure_ascii=False, indent=2)
        os.replace(temp, path)
    finally:
        if os.path.exists(temp):
            os.unlink(temp)


def stage(path, ledger_path, action_id, name, job, action, rating=None, basis=None, faq_topic=None):
    require_sandbox(path)
    require_sandbox(ledger_path)
    records = journal(path)
    _, rows = read_ledger(ledger_path)
    row = find_row(rows, name, job)
    # Do not create redundant external action plans for known completed steps.
    old = row["状态"] if row else ""
    if action == "greet" and old not in ("", "未触达", "初筛通过"):
        raise ValueError("台账已有联系或更后阶段")
    if faq_topic is not None and (action != "reply" or faq_topic not in FAQ_TOPICS):
        raise ValueError("仅允许明确的岗位常见问答类别")
    if faq_topic is not None and (old not in STAGES or old in ("简历已收", "已归档", "简历已入库", "已推荐", "已约面")):
        raise ValueError("附件收取或后续阶段由原流程或人工处理")
    if action in ("request", "reply") and faq_topic is None and (old in ("已要简历", "简历已收", "已归档", "简历已入库", "已推荐", "已约面") or old not in STAGES):
        raise ValueError("已索取/收到或已有其他处理阶段")
    if action == "agree" and (old in ("简历已收", "已归档", "简历已入库", "已推荐", "已约面") or old not in STAGES):
        raise ValueError("已收或已有其他处理阶段")
    if any(key(r["name"], r["job"]) == key(name, job) and r["status"] == "pending" for r in records):
        raise ValueError("该人原动作待核，先核实，不发送其他动作")
    if any(r["id"] == action_id for r in records):
        raise ValueError("动作编号已存在")
    if any(key(r["name"], r["job"]) == key(name, job) and r["action"] == action
           and (action != "reply" or r.get("faq_topic") == faq_topic)
           and r["status"] != "not-sent" for r in records):
        raise ValueError("该同类动作已确认或待核，不可重发")
    records.append({"id": action_id, "name": name, "job": job, "action": action, "status": "pending",
                    "created": datetime.now(timezone.utc).isoformat()})
    if action == "greet":
        records[-1].update(rating=rating, basis=basis)
    if faq_topic is not None:
        records[-1]["faq_topic"]=faq_topic
    save_journal(path, records)
    return records[-1]


def finish(path, ledger_path, action_id, result, evidence_file):
    require_sandbox(path)
    require_sandbox(ledger_path)
    evidence = evidence_file.read_text(encoding="utf-8").strip()
    if not evidence:
        raise ValueError("缺少证据")
    records = journal(path)
    matched = [r for r in records if r["id"] == action_id]
    if len(matched) != 1:
        raise ValueError("原动作不存在")
    row = matched[0]
    if row["status"] != "pending" and row["status"] != result:
        raise ValueError("已确认动作不能覆盖为其他结果")
    # Evidence content is reviewed by operator; a non-empty file alone is not proof.
    row.update(status=result, evidence_sha256=hashlib.sha256(evidence.encode()).hexdigest())
    save_journal(path, records)
    if result == "confirmed":
        update_ledger(ledger_path, row["name"], row["job"], ACTIONS[row["action"]],
                      f'【Lite:{action_id}】{row["action"]} 已核实', rating=row.get("rating"))
    return row


def archive(ledger_path, name, job, source, directory):
    require_sandbox(ledger_path)
    if not directory.resolve().is_relative_to(ledger_path.parent.resolve()):
        raise ValueError("候选归档目录必须在隔离工作区内")
    if not source.is_file() or source.suffix.lower() not in (".pdf", ".doc", ".docx", ".rtf"):
        raise ValueError("实际简历文件不存在或格式不支持")
    directory.mkdir(parents=True, exist_ok=True)
    digest = hashlib.sha256(source.read_bytes()).hexdigest()[:12]
    safe = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", name+"-"+job)[:100].rstrip(". ")
    dest = directory / (safe+"-"+digest+source.suffix.lower())
    if dest.exists():
        if hashlib.sha256(dest.read_bytes()).hexdigest() != hashlib.sha256(source.read_bytes()).hexdigest():
            raise ValueError("归档冲突，未覆盖")
    else:
        shutil.copy2(source, dest)
    update_ledger(ledger_path, name, job, "已归档", f"实际文件归档:{digest}", str(dest.resolve()))
    return str(dest)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    s = p.add_subparsers(dest="cmd", required=True)
    q = s.add_parser("init")
    q.add_argument("directory", type=Path)
    for command in ("recommend", "unread", "plan"):
        q = s.add_parser(command)
        q.add_argument("raw", type=Path)
        if command != "unread":
            q.add_argument("--platform-job", required=True)
        if command == "plan":
            q.add_argument("--job", required=True)
            q.add_argument("--decisions", type=Path, required=True)
            q.add_argument("--profiles", type=Path, required=True)
            q.add_argument("--ledger", type=Path, required=True)
    for command in ("stage", "finish"):
        q = s.add_parser(command)
        q.add_argument("--journal", type=Path, required=True)
        q.add_argument("--ledger", type=Path, required=True)
        q.add_argument("--id", required=True)
        if command == "stage":
            q.add_argument("--name", required=True)
            q.add_argument("--job", required=True)
            q.add_argument("--action", choices=ACTIONS, required=True)
            q.add_argument("--profiles", type=Path, required=True)
        else:
            q.add_argument("--result", choices=("confirmed", "not-sent", "pending"), required=True)
            q.add_argument("--evidence", type=Path, required=True)
            q.add_argument("--reviewed", action="store_true", help="人工或受授权执行者已比对真实回证，不以此参数代替证据")
    q = s.add_parser("archive")
    q.add_argument("--ledger", type=Path, required=True)
    q.add_argument("--name", required=True)
    q.add_argument("--job", required=True)
    q.add_argument("--source", type=Path, required=True)
    q.add_argument("--directory", type=Path, required=True)
    a = p.parse_args()
    try:
        if a.cmd == "init":
            a.directory.mkdir(parents=True, exist_ok=False)
            (a.directory / ".recruitpilot-lite-sandbox").write_text("candidate only\n")
            write_ledger(a.directory / "ledger.csv", HEADER, [])
            result = str(a.directory)
        elif a.cmd == "recommend": result = recommend(a.raw.read_text(encoding="utf-8"), a.platform_job)
        elif a.cmd == "unread": result = unread(a.raw.read_text(encoding="utf-8"))
        elif a.cmd == "plan":
            from profiles import get_profile
            profile = get_profile(a.profiles, a.job)
            if profile["platform_job"] != a.platform_job:
                raise ValueError("当前平台岗位与已确认画像不一致")
            result = plan(recommend(a.raw.read_text(encoding="utf-8"), a.platform_job),
                          json.loads(a.decisions.read_text(encoding="utf-8")), a.ledger, a.job)
        elif a.cmd == "stage":
            from profiles import get_profile
            get_profile(a.profiles, a.job)
            result = stage(a.journal, a.ledger, a.id, a.name, a.job, a.action)
        elif a.cmd == "finish":
            if a.result != "pending" and not a.reviewed:
                raise ValueError("必须核对原始平台回证，明确 --reviewed；否则保留 pending")
            result = finish(a.journal, a.ledger, a.id, a.result, a.evidence)
        else: result = archive(a.ledger, a.name, a.job, a.source, a.directory)
        print(json.dumps(result, ensure_ascii=False))
    except (ValueError, OSError, KeyError) as e:
        p.exit(2, f"{e}\n")

if __name__ == "__main__":
    main()
