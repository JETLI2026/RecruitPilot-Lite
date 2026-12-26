"""Temporary shared-receipt integration validated against the existing guard.
No browser code, no new account locks, no change to the official guard or ledger.
"""
import re
import subprocess
from lite import journal, save_journal, finish, read_ledger, find_row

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
    finish(action_log,ledger,local_id,result,proof)
    return oid

def archive_verified(cli,ledger,name,job,source,directory):
    from pathlib import Path
    import hashlib, importlib.util, shutil
    from lite import archive, update_ledger
    # The actual attachment has already been obtained via the authorized email or
    # local download route. No new browser download or external upload is invented.
    allowed=[(cli.root.parent/n).resolve() for n in ("简历","简历归档")]
    target=directory.resolve()
    if target not in allowed or not target.is_dir():raise ValueError("使用项目现有本地简历目录")
    source=source.resolve()
    if not source.is_file() or source.suffix.lower() not in (".pdf",".doc",".docx",".rtf") or not source.stat().st_size:raise ValueError("实际简历文件不存在")
    spec=importlib.util.spec_from_file_location("rp_ledger_archive",cli.root/"scripts/ledger-actions.py")
    mod=importlib.util.module_from_spec(spec);spec.loader.exec_module(mod)
    official=mod.ledger_path()
    raw,codec,fields,rows=mod.read_ledger(official)
    row=find_row(rows,name,job)
    if not row:raise ValueError("正式台账无此岗位候选人，先核对原会话并收简历")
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
    stages=mod.STAGES; prev=row["状态"]
    if not prev or prev in stages and stages.index(prev)<stages.index("简历已入库"):row["状态"]="简历已入库"
    marker="实际附件归档:"+digest[:12]
    if marker not in row["备注"]:row["备注"]=" | ".join(filter(None,(row["备注"],marker)))
    mod.write_csv(official,raw,codec,fields,rows)
    update_ledger(ledger,name,job,"已归档",marker,str(dest))
    return {"status":"archived","path":str(dest)}
