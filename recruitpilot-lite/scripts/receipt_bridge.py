"""Temporary shared-receipt integration validated against the existing guard.
No browser code, no new account locks, no change to the official guard or ledger.
"""
import re
import subprocess
import hashlib
import importlib.util
from pathlib import Path
from lite import journal, save_journal, finish, read_ledger, find_row, update_ledger

BEGIN = '''DIR="$1/scripts"; shift; . "$DIR/action-receipt.sh" || exit 11
ACTION_ROUND=lite-direct-pilot; ACTION_LEDGER_JOB="$3"
action_send_status "$1" "$2" "$3"; rc=$?; [ "$rc" = 1 ] || exit 11
action_begin "$1" "$2" "$3" "$4" "$5" || exit 11
printf 'ACTION_ID=%s\n' "$BOSS_ACTION_ID"'''
END = '''DIR="$1/scripts"; shift; . "$DIR/action-receipt.sh" || exit 11
[ "$(cut -f1 "$ACTION_PENDING")" = "$1" ] || exit 11
ACTION_LEDGER_JOB="$2"
if [ "$3" = confirmed ] && [ "$4" = request ]; then
 THROTTLE_RECORD_ID="$1" sh "$DIR/throttle.sh" record resume 1 || exit 11
fi
action_finish "$3"'''

def run(cli,script,*args):
    p=subprocess.run([cli.bash,"-c",script,"lite",cli.root.as_posix(),*args],
                     cwd=cli.root,env=cli.env,stdin=subprocess.DEVNULL,capture_output=True,text=True,encoding="utf-8",errors="replace")
    if p.returncode!=0:
        raise ValueError("原共享回执入口未通过；保留待核，不再发送")
    return p.stdout

def bind(cli,action_log,local_id,kind,name,job,basis="",rating=None):
    avoid=cli.root/".throttle/avoid-list.tsv"
    if avoid.is_file():
        blocked={l.split("\t",1)[0].strip() for l in avoid.read_text(encoding="utf-8-sig").splitlines() if l.strip() and not l.startswith("#")}
        if name in blocked: raise ValueError("该候选人处于现有内部屏蔽名单")
    out=run(cli,BEGIN,kind,name,job,basis,"⭐"*rating if kind=="greet" and rating in (1,2,3) else "")
    ids=re.findall(r"^ACTION_ID=(\S+)",out,re.M)
    if len(ids)!=1:raise ValueError("原动作编号未核实")
    rows=journal(action_log)
    row=next(r for r in rows if r["id"]==local_id)
    row["official_id"]=ids[0]
    save_journal(action_log,rows)
    cli.env["BOSS_ACTION_ID"]=ids[0]
    return ids[0]

def settle(cli, action_log, ledger, local_id, result, proof):
    rows=journal(action_log)
    r=next(x for x in rows if x["id"]==local_id)
    if result not in ("confirmed","not-sent"):raise ValueError("未知动作不结账")
    # If no official ID, refuse production reconciliation.
    oid=r.get("official_id")
    if not oid:raise ValueError("没有可核实的正式原动作号")
    run(cli,END,oid,r["job"],result,r["action"])
    if result=="confirmed":
        _, rows=read_ledger(cli.root.parent/"02-sourcing/dedup-ledger.csv")
        row=find_row(rows,r["name"],r["job"])
        if not row or oid not in row["备注"]:
            raise ValueError("平台已确认，原台账补记待核；不得重发")
    if result=="confirmed" and r["action"]=="reply":mark_reply(cli,r["name"],r["job"])
    finish(action_log,ledger,local_id,result,proof)
    return oid

def ledger_alias(name, alias):
    # Only a confirmed real collision may use a descriptive local suffix.
    if not alias:return name
    if not alias.startswith(name+"（") or not alias.endswith("）") or len(alias)>100:
        raise ValueError("同岗重名仅使用 原称呼（已核实背景）")
    suffix=alias[len(name)+1:-1].strip()
    if not suffix or re.fullmatch(r"\d+\s*年(?:经验)?",suffix) or re.search(r"[\r\n\t（）]",suffix):
        raise ValueError("后缀必须是可区分的已核实业务背景")
    return alias

def official_ledger(cli):
    spec=importlib.util.spec_from_file_location("rp_ledger_local",cli.root/"scripts/ledger-actions.py")
    mod=importlib.util.module_from_spec(spec);spec.loader.exec_module(mod)
    path=mod.ledger_path()
    return mod,path,*mod.read_ledger(path)

def resume_row(rows,fields,name,job,raw_name=None):
    row=find_row(rows,name,job)
    if row:return row
    if raw_name and raw_name!=name and not find_row(rows,raw_name,job):
        raise ValueError("未发现同岗原称呼记录，勿为正常候选人加后缀")
    row=dict.fromkeys(fields,"")
    row.update({"序号":str(1+max((int(r["序号"]) for r in rows if r["序号"].isdigit()),default=0)),
                "姓名":name,"应聘岗位":job})
    rows.append(row)
    return row

def advance_row(row,stages,state,marker):
    prev=row["状态"]
    if not prev or prev in stages and stages.index(prev)<stages.index(state):
        row["状态"]=state
    if marker not in row["备注"]:
        row["备注"]=" | ".join(filter(None,(row["备注"],marker)))

def record_received(cli,ledger,name,job,chat,raw_name=None):
    # Called only after the existing exact conversation/role validation and positive
    # attachment evidence. This is a local observation, not a platform action receipt.
    marker="【已收附件】会话已核实"
    if raw_name and raw_name!=name:marker+="；平台称呼:"+raw_name
    mod,path,raw,codec,fields,rows=official_ledger(cli)
    row=resume_row(rows,fields,name,job,raw_name)
    prior=next((n.strip() for n in row["备注"].split(" | ") if n.strip().startswith(marker)),None)
    marker=prior or marker+"；证据摘要:"+hashlib.sha256(chat.encode("utf8")).hexdigest()[:12]
    existing=row["简历路径"]
    linked=bool(existing and Path(existing).is_absolute() and Path(existing).suffix.lower() in (".pdf",".doc",".docx",".rtf") and Path(existing).is_file())
    advance_row(row,mod.STAGES,"简历已入库" if linked else "简历已收",marker)
    mod.write_csv(path,raw,codec,fields,rows)
    update_ledger(ledger,name,job,row["状态"],marker,existing if linked else None)
    return linked

def mark_reply(cli,name,job):
    # Also works when an older colleague's protection root is retained.
    mod,path,raw,codec,fields,rows=official_ledger(cli)
    row=find_row(rows,name,job)
    if row and (not row["状态"] or row["状态"] in mod.STAGES and mod.STAGES.index(row["状态"])<mod.STAGES.index("已回复")):
        row["状态"]="已回复"
        mod.write_csv(path,raw,codec,fields,rows)

def archive_verified(cli,ledger,name,job,source,directory,raw_name=None):
    import shutil
    # The actual attachment has already been obtained via the authorized email or
    # local download route. No new browser download or external upload is invented.
    allowed=[(cli.root.parent/n).resolve() for n in ("简历","简历归档")]
    target=directory.resolve()
    if target not in allowed or not target.is_dir():raise ValueError("使用项目现有本地简历目录")
    source=source.resolve()
    if not source.is_file() or source.suffix.lower() not in (".pdf",".doc",".docx",".rtf") or not source.stat().st_size:raise ValueError("实际简历文件不存在")
    mod,official,raw,codec,fields,rows=official_ledger(cli)
    row=resume_row(rows,fields,name,job,raw_name)
    digest=hashlib.sha256(source.read_bytes()).hexdigest()
    if source.parent==target:dest=source
    else:
        safe=re.sub(r'[<>:"/\\|?*\x00-\x1f]',"_",name+"-"+job)[:90].rstrip(". ")
        dest=target/(safe+"-"+digest[:12]+source.suffix.lower())
        if dest.exists():
            if hashlib.sha256(dest.read_bytes()).hexdigest()!=digest:raise ValueError("归档文件冲突")
        else:shutil.copy2(source,dest)
    if hashlib.sha256(dest.read_bytes()).hexdigest()!=digest:raise ValueError("归档文件校验失败")
    old=row["简历路径"]
    if old and old!=str(dest) and Path(old).is_file() and hashlib.sha256(Path(old).read_bytes()).hexdigest()!=digest:
        raise ValueError("台账已有另一份真实简历，避免覆盖")
    if old and old!=str(dest) and old not in row["备注"]:row["备注"]=" | ".join(filter(None,(row["备注"],"原简历路径:"+old)))
    row["简历路径"]=str(dest)
    marker="实际附件归档:"+digest[:12]
    if raw_name and raw_name!=name:marker+="；平台称呼:"+raw_name
    advance_row(row,mod.STAGES,"简历已入库",marker)
    mod.write_csv(official,raw,codec,fields,rows)
    update_ledger(ledger,name,job,row["状态"],marker,str(dest))
    return {"status":"archived","path":str(dest)}
