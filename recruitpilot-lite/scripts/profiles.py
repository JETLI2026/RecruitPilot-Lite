"""Small, single-source-of-truth store for HR-reviewed job profiles."""
import argparse
import hashlib
import json
from pathlib import Path
from lite import require_sandbox, save_journal, unread, read_ledger, FAQ_TOPICS

FIELDS = {
    "job":"内部岗位准确名称",
    "platform_job":"BOSS 实际完整职位标签（含城市/可辨岗位）",
    "purpose":"岗位解决什么经营问题、核心结果是什么？",
    "responsibilities":"最重要的职责或交付物（1–5项）",
    "must_have":"硬性专业能力及对应可观察证据（每项 skill 和 evidence）",
    "preferred":"专业加分项（可明确没有）",
    "not_fit":"与职责直接相关的不匹配信号（可明确没有）",
    "work_location":"工作地点、出差或坐班要求",
    "salary":"已确认的薪酬范围或 HR 面议口径",
    "resume_phrase":"已配置的求简历常用语原文（可明确为空、只用平台按钮）",
    "faq":"可选：HR 确认的岗位常见问答原文（不配置则不自动答疑）",
}
LISTS={"responsibilities","must_have","preferred","not_fit"}

def digest(profile):
    return hashlib.sha256(json.dumps(profile,sort_keys=True,ensure_ascii=False,separators=(",",":")).encode()).hexdigest()[:12]

def gaps(profile):
    missing=[]
    for k,q in FIELDS.items():
        v=profile.get(k)
        if k=="faq":
            if "faq" in profile and (not isinstance(v,dict) or any(
                topic not in FAQ_TOPICS or not isinstance(answer,str) or not answer.strip()
                or answer!=answer.strip() or len(answer)>300 or "\n" in answer or "\r" in answer or "\t" in answer
                for topic,answer in v.items())):
                missing.append(k)
            continue
        if k in LISTS:
            if not isinstance(v,list) or (k in ("responsibilities","must_have") and not v):
                missing.append(k)
                continue
            if k=="must_have" and any(not isinstance(x,dict) or any(not str(x.get(y,"")).strip() for y in ("skill","evidence")) for x in v):
                missing.append(k)
            elif k!="must_have" and any(not isinstance(x,str) or not x.strip() for x in v):
                missing.append(k)
        elif not isinstance(v,str) or (k!="resume_phrase" and not v.strip()):
            missing.append(k)
    return [{"field":k,"question":FIELDS[k]} for k in missing]

def load_store(path):
    if not path.exists():
        return {}
    data=json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data,dict):
        raise ValueError("画像库格式错误")
    return data

def save_draft(path, profile):
    require_sandbox(path)
    if not isinstance(profile.get("job"),str) or not profile["job"].strip():
        raise ValueError("先确定内部岗位名称")
    if set(profile)-set(FIELDS):
        raise ValueError("未知字段；仅记录业务相关必要画像，不追加个人属性规则")
    db=load_store(path)
    job=profile["job"].strip()
    slot=db.setdefault(job,{})
    source=slot.get("draft") or slot.get("confirmed") or {}
    draft={**source,**profile,"job":job}
    slot["draft"]=draft
    save_journal(path,db)
    return {"job":job,"draft_revision":digest(draft),"missing":gaps(draft),"draft":draft}

def confirm(path,job,revision):
    require_sandbox(path)
    db=load_store(path)
    slot=db.get(job,{})
    draft=slot.get("draft")
    if not draft or digest(draft)!=revision:
        raise ValueError("找不到指定待确认版本；先展示最新画像")
    if gaps(draft):
        raise ValueError("画像仍有关键缺口，不可启用")
    for other,rec in db.items():
        if other!=job and rec.get("confirmed",{}).get("platform_job")==draft["platform_job"]:
            raise ValueError("实际平台岗位已对应其他内部岗位")
    slot["confirmed"]=draft
    del slot["draft"]
    save_journal(path,db)
    return {"job":job,"confirmed_revision":revision}

def get_profile(path,job):
    rec=load_store(path).get(job,{})
    if not rec.get("confirmed"):
        raise ValueError("该岗位尚未确认画像，不安排主动触达或索简历")
    # Draft remains inactive until HR explicitly confirms it.
    return rec["confirmed"]

def chat_job_match(path,job,label,name=None,ledger=None,scope=None):
    title=get_profile(path,job)["platform_job"]
    if title==label:return True
    base,_,suffix=title.partition(" _ ")
    if label!=base:return False
    owners=[k for k,v in load_store(path).items() if v.get("confirmed") and v["confirmed"]["platform_job"].split(" _ ",1)[0]==label]
    if owners==[job]:return True
    if job not in owners or not name:return False
    # Original native CLI scope: only platform-proven items within the explicit city/job.
    if scope:
        binding=scope.get("binding") or {}
        city=suffix.rsplit(" ",1)[0]
        items=[x for x in scope.get("items",[]) if x.get("name")==name and x.get("job") in (base,title) and x.get("jobProven") is True]
        if binding.get("base")==base and binding.get("city")==city and binding.get("label")==title and binding.get("jobKey") not in (None,"","-1") and len(items)==1:
            return True
    # For existing contacted candidates the exact internal role in the original ledger
    # is already known; do not ask HR to disambiguate every regular reply.
    if ledger is not None:
        _, rows=read_ledger(ledger)
        roles={r["应聘岗位"] for r in rows if r["姓名"].strip()==name and r["应聘岗位"] in owners and r["状态"] not in ("","初筛通过","未触达")}
        return roles=={job}
    return False

def route_unread(path, raw, ledger=None):
    known={k:v["confirmed"] for k,v in load_store(path).items() if v.get("confirmed")}
    data=unread(raw)
    for item in data["rows"]:
        matches=[k for k in known if chat_job_match(path,k,item["job"],item["name"],ledger)]
        item["internal_job"]=matches[0] if len(matches)==1 else None
        base_matches=[k for k,v in known.items() if v["platform_job"].split(" _ ",1)[0]==item["job"]]
        item["decision"]="review" if item["internal_job"] else ("ambiguous-job" if len(base_matches)>1 else "missing-profile")
    return data

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--store",type=Path,required=True)
    sub=p.add_subparsers(dest="cmd",required=True)
    q=sub.add_parser("draft");q.add_argument("json",type=Path)
    q=sub.add_parser("confirm");q.add_argument("job");q.add_argument("--revision",required=True);q.add_argument("--hr-confirmed",action="store_true")
    q=sub.add_parser("show");q.add_argument("job")
    q=sub.add_parser("unread");q.add_argument("raw",type=Path)
    sub.add_parser("list")
    a=p.parse_args()
    try:
        if a.cmd=="draft": result=save_draft(a.store,json.loads(a.json.read_text(encoding="utf-8")))
        elif a.cmd=="confirm":
            if not a.hr_confirmed: raise ValueError("请先取得 HR 对此版画像的明确确认")
            result=confirm(a.store,a.job,a.revision)
        elif a.cmd=="show": result=get_profile(a.store,a.job)
        elif a.cmd=="unread": result=route_unread(a.store,a.raw.read_text(encoding="utf-8"))
        else: result=[{"job":k,"confirmed":bool(v.get("confirmed")),"pending_update":bool(v.get("draft"))} for k,v in load_store(a.store).items()]
        print(json.dumps(result,ensure_ascii=False))
    except (ValueError,OSError,KeyError) as e: p.exit(2,f"{e}\n")

if __name__=="__main__": main()
