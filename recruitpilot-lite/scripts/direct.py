"""Lite direct VIY command adapter, independent of greet-walk and RP216 business scripts.

The only temporary legacy dependency is the existing protected boss CLI gateway
(preflight, shared account lock, throttling, timeout/risk-stop). First real use
requires authorized exclusive cutover/pilot and verified migration of prior actions.
"""
import argparse, contextlib, json, os, re, subprocess, sys, time
from pathlib import Path
from uuid import uuid4
from profiles import get_profile, chat_job_match, route_unread, load_store
from lite import recommend, plan, stage, finish, require_sandbox, journal as read_actions
from inbox_flow import next_step
from receipt_bridge import bind, settle, ledger_alias, record_received

class ProtectedCLI:
    def __init__(self,root,work,bash="bash"):
        self.root=root.resolve();self.work=work.resolve();self.bash=bash
        require_sandbox(self.work/"receipts")
        self.owner="lite-direct-"+uuid4().hex
        self.sequence=0
        self.last_write=None
        self.env=os.environ.copy()
        for k in ("PACE_DRY","HEALTH_SCRIPT","RP_LITE_CURRENT_CHAT"):
            self.env.pop(k,None)
        self.env["BOSS_BROWSER_HEADLESS"]="false"
        self.env["RECRUIT_BROWSER_HIDDEN"]="false"
        for n in ("preflight-card.sh","throttle.sh","boss-exec.sh"):
            if not (self.root/"scripts"/n).is_file():raise ValueError("缺少已验证保护入口 "+n)
    def shell(self,script,*args):
        cmd=[self.bash,(self.root/"scripts"/script).as_posix(),*map(str,args)]
        proc=subprocess.run(cmd,cwd=self.root,check=False,stdin=subprocess.DEVNULL,env=self.env,stdout=subprocess.PIPE,stderr=subprocess.PIPE)
        if proc.returncode:
            import sys
            sys.stderr.buffer.write(proc.stdout+proc.stderr)
        return proc.returncode
    @contextlib.contextmanager
    def session(self):
        if self.shell("preflight-card.sh")!=0:raise ValueError("保护入口体检未通过")
        if self.shell("throttle.sh","lock","acquire",self.owner)!=0:raise ValueError("账号占用")
        try:
            if self.shell("throttle.sh","session","--reason-code")!=0:raise ValueError("会话/节奏未通过")
            yield self
        finally:
            if self.shell("throttle.sh","lock","release",self.owner)!=0:raise ValueError("执行锁释放未确认")
    def call(self,kind,*args):
        # Existing protected runner remains responsible for process tree, headful mode,
        # account guard and native CLI; never send a raw browser command.
        if self.shell("throttle.sh","session","--reason-code")!=0 or self.shell("throttle.sh","check",kind,"1")!=0:raise ValueError("会话/额度/平台保护停止")
        if kind!="read" and self.last_write is not None:
            time.sleep(max(0,8-(time.monotonic()-self.last_write)))  # preserve approved minimum interval
        self.sequence+=1
        f=self.work/(self.owner+"-"+str(self.sequence)+".log")
        if kind=="read" and len(args)==2 and args[0]=="recommend":
            original=self.env
            loader=Path(__file__).with_name("recommend-select-loader.mjs").resolve()
            self.env={**original,"RP_LITE_EXACT_RECOMMEND":"1","BOSS_RUN_NO_RISKSCAN":"0","BOSS_RUN_REQUIRE_HEADED":"1",
                      "NODE_OPTIONS":(original.get("NODE_OPTIONS","")+' --import="'+loader.as_uri()+'"').strip()}
            try:rc=self.shell("boss-exec.sh","90",f.as_posix(),*args)
            finally:self.env=original
        else:rc=self.shell("boss-exec.sh","90",f.as_posix(),*args)
        if kind!="read":self.last_write=time.monotonic()
        raw=f.read_text(encoding="utf8",errors="replace") if f.is_file() else ""
        return rc,raw,f

    def read_current_chat(self,name):
        original=self.env
        loader=Path(__file__).with_name("current-chat-loader.mjs").resolve()
        self.env={**original,"RP_LITE_CURRENT_CHAT":"1","BOSS_RUN_NO_RISKSCAN":"0","BOSS_RUN_REQUIRE_HEADED":"1",
                  "NODE_OPTIONS":(original.get("NODE_OPTIONS","")+' --import="'+loader.as_uri()+'"').strip()}
        try:
            rc,raw,path=self.call("read","chat",name,"--strict")
        finally:
            self.env=original
        marker="[Lite] 当前会话同页读取（未重复点击名单）"
        lines=raw.splitlines(keepends=True)
        if rc==0 and sum(l.rstrip("\r\n")==marker for l in lines)!=1:
            raise ValueError("同页读取回执缺失，停止，不换入口（日志="+str(path)+"）")
        return rc,"".join(l for l in lines if l.rstrip("\r\n")!=marker),path

    def scoped_unread(self,title,limit):
        base,sep,suffix=title.partition(" _ ")
        if not sep or " " not in suffix:raise ValueError("岗位完整标签缺少城市")
        city=suffix.rsplit(" ",1)[0]
        # Portable upgrades use their own patched read helper, while keeping the original
        # protected root (account lock, throttle, receipts and ledger) unchanged.
        bundled=Path(__file__).resolve().parents[2]/"_deliver/RP216/candidate/scripts/inbox-headed.sh"
        helper=bundled if bundled.is_file() else self.root.parent/"_deliver/RP216/candidate/scripts/inbox-headed.sh"
        if not helper.is_file():raise ValueError("缺少已验证的原生未读 CLI 助手")
        if self.shell("throttle.sh","session","--reason-code") or self.shell("throttle.sh","check","read","1"):raise ValueError("平台保护停止")
        # The real CLI may return rc=0 with select:list and no binding when
        # entering from the conversation page. This is not zero unread.
        # One fresh read-only attempt through the same guarded native path.
        for attempt in range(2):
            manifest=self.work/("scope-"+uuid4().hex+".json")
            log=manifest.with_suffix(".log")
            env={**self.env,"RP216_RESULT":manifest.as_posix(),"RP216_LIST_JOB":base,"RP216_LIST_CITY":city,"RP216_ALL":"0","INBOX_PENDING_FILE":(self.work/"scope-pending.json").as_posix()}
            cmd='DIR="$1"; . "$DIR/inbox-headed.sh" || exit 19; shift; sh "$1" 90 "$2" list --native-unread --limit "$3"'
            result=subprocess.run([self.bash,"-c",cmd,"lite",helper.parent.as_posix(),(self.root/"scripts/boss-exec.sh").as_posix(),log.as_posix(),str(limit)],cwd=self.root,env=env,stdin=subprocess.DEVNULL,capture_output=True)
            if result.returncode or not manifest.is_file():raise ValueError("受保护按岗未读失败，保留诊断，不换浏览器路线")
            data=json.loads(manifest.read_text(encoding="utf8"))
            binding=data.get("binding") or {}
            if binding.get("base")==base and binding.get("city")==city and binding.get("label")==title and binding.get("jobKey") not in (None,"","-1"):
                if not data.get("items") and (data.get("issue") or data.get("stopReason")!="完整，已证实列表尾"):
                    raise ValueError("未读空结果未证实完整（不是未读为零）；保留诊断")
                return data,manifest
            if attempt or data.get("issue")!="select:list":
                raise ValueError("未读筛选未确认（不是未读为零）；保留诊断，不继续打开会话")
            # Recheck the same account protection before the bounded retry.
            if self.shell("throttle.sh","session","--reason-code") or self.shell("throttle.sh","check","read","1"):
                raise ValueError("平台保护停止，不重试")

    def prepare_chat_scope(self,title,scope):
        # Native unread manifests are a breadcrumb for the last selected job in
        # this workspace, not proof of the live page or a candidate's identity.
        if scope and (scope.get("binding") or {}).get("label")!=title:
            raise ValueError("未读回执岗位与本次目标不符，请按目标岗读取未读")
        manifests=[p for p in self.work.glob("scope-*.json")
                   if re.fullmatch(r"scope-[0-9a-f]{32}\.json",p.name)]
        if not manifests and not scope:
            return scope
        latest=None
        if manifests:
            path=max(manifests,key=lambda p:(p.stat().st_mtime_ns,p.name))
            try:latest=json.loads(path.read_text(encoding="utf8"))
            except (OSError,ValueError):pass
        binding=(latest or {}).get("binding") or {}
        if binding.get("label")==title and binding.get("jobKey") not in (None,"","-1"):
            return scope
        # Reuse the existing guarded per-job entry once on a known change.
        # Keep the original scope for a conversation already read (red dot gone).
        fresh,_=self.scoped_unread(title,40)
        print("承接岗位已恢复："+title,file=sys.stderr)
        return scope or fresh


def required_profile(profiles,job):
    return get_profile(profiles,job)["platform_job"]

def snapshot(cli,profiles,job,prepare=False):
    title=required_profile(profiles,job)
    rc,raw,path=cli.call("read","recommend")
    if rc!=0:raise ValueError(f"推荐读失败 {rc}，不重试")
    titles=re.findall(r"^当前岗位：(.+)$",raw,re.M)
    # Only the explicit sourcing entry can switch a job. Never reselect during greeting.
    if prepare and len(titles)==1 and titles[0]!=title:
        rc,raw,path=cli.call("read","recommend",title)
        if rc!=0:raise ValueError(f"目标岗位选择失败 {rc}，不重试")
    return recommend(raw,title),path

def talent_search(cli,profiles,job,keyword,city=None,degree=None,exp=None,major=None,all_positions=False):
    title=required_profile(profiles,job)
    keyword=keyword.strip()
    if not keyword or len(keyword)>20 or keyword.startswith("-"):
        raise ValueError("人才库关键词须为1–20字的岗位相关技能或经验")
    base,sep,suffix=title.partition(" _ ")
    city=city or (suffix.rsplit(" ",1)[0] if sep and " " in suffix else "")
    if not city.strip():raise ValueError("人才库搜索需要明确城市")
    # The real talent-pool selector exposes base names only (not city/salary).
    # When two confirmed roles share one base, source across the city instead.
    # This is a read-only lead list, never a platform contact binding.
    same_base=sum(1 for v in load_store(profiles).values()
                  if v.get("confirmed",{}).get("platform_job","").split(" _ ",1)[0]==base)
    all_positions=all_positions or same_base>1
    platform_filter="不限职位" if all_positions else base
    args=["search",keyword,"--city",city]
    if not all_positions:args.extend(["--job",base])
    for key,value in (("--degree",degree),("--exp",exp),("--major",major)):
        if value:args.extend([key,value])
    rc,raw,path=cli.call("read",*args)
    if rc!=0:raise ValueError(f"人才库搜索失败 {rc}，不重试；若是同名平台岗位无法唯一选择，可另行使用 --all-positions 按城市寻源")
    heads=re.findall(r"^常规搜索结果（(.+)）$",raw,re.M)
    if len(heads)!=1:raise ValueError("人才库结果标题未确认")
    fields=heads[0].split("；")
    if f"关键词：{keyword}" not in fields or f"当前岗位：{platform_filter}" not in fields or f"城市：{city}" not in fields:
        raise ValueError("人才库岗位、城市或关键词未匹配，不使用本次结果")
    counts=re.findall(r"^共 (\d+) 人$",raw,re.M)
    rows=re.findall(r"^(\d+)\. .+$",raw,re.M)
    if len(counts)!=1 or [int(i) for i in rows]!=list(range(1,int(counts[0])+1)):
        raise ValueError("人才库返回名单与数量不一致")
    # Search names are masked. Never treat them as actual ledger identities or
    # hand this list to the recommendation greet path.
    return {"source":"talent-search","job":title,"platform_filter":platform_filter,"keyword":keyword,"city":city,"count":int(counts[0]),"results":raw,"receipt":str(path)}

def greet_screen(cli,profiles,ledger,journal,job,decisions,pool,maximum):
    title=required_profile(profiles,job)
    if maximum<1:raise ValueError("须明确本轮授权的最大招呼数")
    if any(r["status"]=="pending" for r in read_actions(journal)):
        raise ValueError("原轮次仍有结果待核，先完成核对，不开新轮")
    candidates=plan(pool,decisions,ledger,job)[:maximum]
    results=[]
    stopped=False
    # One batch decision. Each next target must still be positively identifiable in
    # the actual same-page list returned by the prior VIY command.
    current=pool
    for target in candidates:
        name=target["name"]
        visible=[c for c in current["cards"] if c["name"]==name and c["available"]]
        if len(visible)!=1:
            results.append({"name":name,"status":"skipped-current-card-not-available"})
            continue
        # The underlying CLI recommendation handler uses a name contains-match.
        # Check only this current page for actual ambiguity, not historical conversations.
        if sum(name in c["name"] for c in current["cards"])!=1:
            results.append({"name":name,"status":"ambiguous-current-card"})
            continue
        aid=uuid4().hex
        stage(journal,ledger,aid,name,job,"greet",rating=target["rating"],basis=target["basis"])
        if isinstance(cli,ProtectedCLI):bind(cli,journal,aid,"greet",name,job,target["basis"],target["rating"])
        rc,raw,receipt=cli.call("greet","greet",name)  # no --job reselect
        # Never declare a click a delivered greeting. Keep explicit pending until
        # actual conversation/message evidence is verified in the batch-end review.
        clicked=f"已对 {name} 点击“打招呼”。" in raw.splitlines()
        if rc!=0 or not clicked:
            results.append({"name":name,"id":aid,"status":"pending","rc":rc,"receipt":str(receipt)})
            stopped=True
            break
        results.append({"name":name,"id":aid,"status":"click-submitted","receipt":str(receipt)})
        try:current=recommend(raw,title)
        except ValueError:
            stopped=True
            break
        # Actual VIY returned the same target card with its platform status changed
        # from available to sent; prior live trials verified this against messages.
        changed=[c for c in current["cards"] if c["name"]==name]
        if len(changed)!=1 or changed[0]["available"]:
            stopped=True
            break
        row=results[-1]
        if isinstance(cli,ProtectedCLI):
            row["official_id"]=settle(cli,journal,ledger,row["id"],"confirmed",receipt)
        else:
            finish(journal,ledger,row["id"],"confirmed",receipt)
        row["status"]="confirmed"
        row["rating"]=target["rating"]
        row["basis"]=target["basis"]
        row["proof"]=str(receipt)
    return {"actions":results,"stopped":stopped}

def recent_minute(label,started,ended):
    if started is None or ended<started or ended-started>300:return False
    return label in {time.strftime("%H:%M",time.localtime(n*60)) for n in range(int(started//60),int(ended//60)+1)}

def actual_greet_proof(chat,name,base,tm,msg):
    return (re.findall(r"^成功进入候选人聊天：(.+)$",chat,re.M)==[name]
            and re.findall(r"^沟通职位:\s*(.+)$",chat,re.M)==[base]
            and bool(re.fullmatch(r"\d{2}:\d{2}",tm))
            and ("[you] "+tm+" "+msg) in chat.splitlines())

def unread_list(cli,limit=100):
    from lite import unread
    if not 1<=limit<=200:raise ValueError("初次清点上限为 1–200 条")
    rc,raw,path=cli.call("read","list","--unread","--limit",str(limit))
    if rc!=0:raise ValueError(f"未读清点失败 {rc}，不报告清零")
    return unread(raw),path

def current_chat(cli,name,job,profiles,ledger=None,scope=None,current_only=False):
    title=required_profile(profiles,job)
    if isinstance(cli,ProtectedCLI):
        scope=cli.prepare_chat_scope(title,scope)
    if current_only and isinstance(cli,ProtectedCLI):
        rc,raw,path=cli.read_current_chat(name)
    else:
        rc,raw,path=cli.call("read","chat",name,"--strict")
    labels=re.findall(r"^沟通职位:\s*(.+)$",raw,re.M)
    if rc!=0:
        missing=next((line.strip() for line in raw.splitlines() if "未在聊天列表中找到候选人：" in line),"")
        detail=("；"+missing+"；请确认当前目标岗位筛选") if missing else ""
        raise ValueError(f"当前会话无法确认，停止写动作（CLI rc={rc}；日志={path}{detail}）")
    if re.findall(r"^成功进入候选人聊天：(.+)$",raw,re.M)!=[name] or len(labels)!=1 or not chat_job_match(profiles,job,labels[0],name,ledger,scope):
        raise ValueError(f"当前会话或岗位无法确认，停止写动作（日志={path}）")
    return raw,path

def stable_chat_snapshot(raw):
    """Ignore only the verified volatile activity field in the summary header."""
    lines=raw.splitlines(keepends=True)
    # A returned same-page proof log is itself a valid next-action snapshot.
    # Ignore only our exact first-line diagnostic immediately before the CLI chat header.
    if (len(lines)>1 and lines[0].rstrip("\r\n")=="[Lite] 当前会话同页读取（未重复点击名单）"
            and lines[1].startswith("成功进入候选人聊天：")):
        lines=lines[1:]
        raw="".join(lines)
    header=[i for i,l in enumerate(lines) if l.rstrip("\r\n")=="人才摘要："]
    messages=[i for i,l in enumerate(lines) if l.rstrip("\r\n")=="当前已加载聊天消息："]
    if len(header)==len(messages)==1 and header[0]<messages[0]:
        hits=[i for i in range(header[0]+1,messages[0])
              if re.fullmatch(r"活跃状态: (刚刚活跃|今日活跃)",lines[i].rstrip("\r\n"))]
        # Preserve unexpected fields, duplicate metadata, and all message/body evidence.
        if len(hits)==1:
            return "".join(l for i,l in enumerate(lines) if i!=hits[0])
    return raw


def intake_step(cli,profiles,ledger,journal,job,name,obs,chat,scope=None,alias=None):
    step=next_step(profiles,ledger,journal,job,name,chat,obs,scope)
    local_name=ledger_alias(name,alias)
    # Positive UI attachment evidence is independent of candidate fit or our own click.
    received=("附件简历消息：已收到（仅当前已加载消息）" in chat.splitlines()
              or any(l.startswith("[candidate]") and "点击预览附件简历" in l and
                     re.search(r"\.(?:pdf|docx?|rtf)\s*·",l,re.I) for l in chat.splitlines()))
    if received:
        if isinstance(cli,ProtectedCLI):
            linked=record_received(cli,ledger,local_name,job,chat,name)
        else:
            from lite import update_ledger
            update_ledger(ledger,local_name,job,"简历已收","【已收附件】会话已核实")
            linked=False
        if step["next"]=="pending":return {**step,"received_recorded":True,"ledger_name":local_name}
        return {"next":"skip" if linked else "archive","received_recorded":True,"ledger_name":local_name,
                "reason":"已有本地简历关联" if linked else "已登记收到附件，请下载并归档"}
    if alias:
        return {"next":"human-review","reason":"已确认同岗重名：后缀仅用于本地归档，不通过姓名自动对外发送"}
    act=step["next"]
    if act not in ("request","reply","agree"):return step
    # Only process the explicitly bound current conversation. No unrelated-candidate scan.
    before,path=current_chat(cli,name,job,profiles,ledger,scope,current_only=True)
    if stable_chat_snapshot(before)!=stable_chat_snapshot(chat):
        return {"next":"review","reason":"同一会话实际消息已变，请重新判断"}
    aid=uuid4().hex
    stage(journal,ledger,aid,name,job,act,faq_topic=step.get("faq_topic"))
    if isinstance(cli,ProtectedCLI):bind(cli,journal,aid,act,name,job)
    if act=="request":rc,raw,receipt=cli.call("resume","action","request-attachment-resume")
    elif act=="agree":rc,raw,receipt=cli.call("resume","action","agree-resume")
    else:rc,raw,receipt=cli.call("reply","send","--text",step["text"])
    # Only a clear platform pre-click rejection permits a different action later.
    not_sent=(act=="request" and rc!=0 and "当前「求简历」不可用。Boss 要求双方各至少发送一条消息" in raw)
    if not_sent:
        if isinstance(cli,ProtectedCLI):settle(cli,journal,ledger,aid,"not-sent",receipt)
        else:finish(journal,ledger,aid,"not-sent",receipt)
        return {"next":"review","status":"not-sent","id":aid,"receipt":str(receipt)}
    if isinstance(cli,ProtectedCLI) and rc==0:
        after,proof=current_chat(cli,name,job,profiles,ledger,scope,current_only=True)
        if actual_intake_proof(before,after,act,step.get("text","")):
            oid=settle(cli,journal,ledger,aid,"confirmed",proof)
            return {"next":"done","status":"confirmed","id":aid,"official_id":oid,"proof":str(proof)}
    return {"next":"verify","status":"pending","id":aid,"rc":rc,"receipt":str(receipt),"action":act}

def actual_intake_proof(before,after,act,text=""):
    new=set(after.splitlines())-set(before.splitlines())
    if act=="request":
        return any(re.match(r"^\[system\] \d{2}:\d{2} 简历请求已发送$",l) for l in new)
    if act=="reply" and text:
        return any(re.match(r"^\[you\] \d{2}:\d{2} "+re.escape(text)+r"$",l) for l in new)
    if act=="agree":return any(l.startswith("[candidate]") and "点击预览附件简历" in l for l in new)
    return False

def chat_text(path,workspace):
    if not path.resolve().is_relative_to(workspace.resolve()):raise ValueError("会话记录须位于当前工作区")
    raw=path.read_text(encoding="utf-8-sig")
    if path.suffix.lower()==".json":
        obj=json.loads(raw)
        if not isinstance(obj,dict) or not isinstance(obj.get("chat"),str):raise ValueError("会话JSON应为 chat 命令输出，包含真实日志路径")
        nested=Path(obj["chat"])
        if not nested.is_absolute():nested=path.parent/nested
        if not nested.resolve().is_relative_to(workspace.resolve()) or nested.suffix.lower()!=".log":
            raise ValueError("会话JSON中的日志不在当前工作区")
        raw=nested.read_text(encoding="utf-8-sig")
    return raw

def main():
    p=argparse.ArgumentParser(description=__doc__)
    for k in ("protected-root","workspace","profiles","ledger","journal"):p.add_argument("--"+k,type=Path,required=True)
    p.add_argument("--bash",default="bash")
    p.add_argument("--authorized-pilot",action="store_true",help="当前 HR 已授权且独占接管账号、对账迁移经核实才可使用")
    s=p.add_subparsers(dest="cmd",required=True)
    q=s.add_parser("recommend");q.add_argument("--job",required=True)
    q=s.add_parser("search");q.add_argument("--job",required=True);q.add_argument("--keyword",required=True);q.add_argument("--city");q.add_argument("--degree");q.add_argument("--exp");q.add_argument("--major");q.add_argument("--all-positions",action="store_true")
    q=s.add_parser("greet");q.add_argument("--job",required=True);q.add_argument("--pool",type=Path,required=True);q.add_argument("--decisions",type=Path,required=True);q.add_argument("--max",type=int,required=True)
    q=s.add_parser("unread");q.add_argument("--limit",type=int,default=100);q.add_argument("--job")
    q=s.add_parser("chat");q.add_argument("--job",required=True);q.add_argument("--name",required=True);q.add_argument("--scope",type=Path)
    q=s.add_parser("intake");q.add_argument("--ledger-name",help="仅实际同岗重名且已确认时使用本地背景后缀");q.add_argument("--job",required=True);q.add_argument("--name",required=True);q.add_argument("--chat",type=Path,required=True);q.add_argument("--observation",type=Path,required=True);q.add_argument("--scope",type=Path)
    q=s.add_parser("archive");q.add_argument("--ledger-name",help="仅实际同岗重名且已确认时使用本地背景后缀");q.add_argument("--job",required=True);q.add_argument("--name",required=True);q.add_argument("--source",type=Path,required=True);q.add_argument("--archive-dir",type=Path,required=True);q.add_argument("--has-verified-file",action="store_true")
    a=p.parse_args()
    if not a.authorized_pilot:p.error("默认不执行真实平台；仅经确认的独占试点才可启动")
    # For this candidate, actual data stays in an isolated workspace until final migration.
    # CLI can operate only after verified existing state was reconciled and old task is stopped.
    require_sandbox(a.ledger);require_sandbox(a.journal)
    if a.ledger.parent.resolve()!=a.workspace.resolve() or a.journal.parent.resolve()!=a.workspace.resolve():p.error("使用同一已经核对的隔离工作区")
    try:
        cli=ProtectedCLI(a.protected_root,a.workspace,a.bash)
        scope_path=getattr(a,"scope",None)
        if scope_path and not scope_path.resolve().is_relative_to(a.workspace.resolve()):raise ValueError("使用本轮工作区原生未读回执")
        scope=json.loads(scope_path.read_text(encoding="utf8")) if scope_path else None
        with cli.session():
            if a.cmd=="recommend":data,path=snapshot(cli,a.profiles,a.job,prepare=True);r={"pool":data,"receipt":str(path)}
            elif a.cmd=="search":r=talent_search(cli,a.profiles,a.job,a.keyword,a.city,a.degree,a.exp,a.major,a.all_positions)
            elif a.cmd=="unread":
                if a.job:
                    data,path=cli.scoped_unread(required_profile(a.profiles,a.job),a.limit);r={**data,"scope":str(path)}
                else:
                    data,path=unread_list(cli,a.limit);r={**route_unread(a.profiles,path.read_text(encoding="utf8"),a.ledger),"receipt":str(path)}
            elif a.cmd=="chat":data,path=current_chat(cli,a.name,a.job,a.profiles,a.ledger,scope);r={"chat":str(path)}
            elif a.cmd=="greet":
                # First read the actual current page once; a stored earlier snapshot alone is not enough.
                before,_=snapshot(cli,a.profiles,a.job)
                stored=json.loads(a.pool.read_text(encoding="utf8"))
                if stored.get("pool",stored)!=before:raise ValueError("当前推荐页变化，请对当前屏重新判断")
                r=greet_screen(cli,a.profiles,a.ledger,a.journal,a.job,json.loads(a.decisions.read_text(encoding="utf8")),before,a.max)
            elif a.cmd=="archive":
                if not a.has_verified_file:raise ValueError("仅归档已核对姓名、岗位和真实下载来源的附件文件")
                required_profile(a.profiles,a.job)
                from receipt_bridge import archive_verified
                r=archive_verified(cli,a.ledger,ledger_alias(a.name,a.ledger_name),a.job,a.source,a.archive_dir,a.name)
            else:r=intake_step(cli,a.profiles,a.ledger,a.journal,a.job,a.name,json.loads(a.observation.read_text(encoding="utf8")),chat_text(a.chat,a.workspace),scope,a.ledger_name)
        print(json.dumps(r,ensure_ascii=False))
    except (OSError,ValueError,KeyError) as e:p.exit(2,f"{e}\n")

if __name__=="__main__":main()
