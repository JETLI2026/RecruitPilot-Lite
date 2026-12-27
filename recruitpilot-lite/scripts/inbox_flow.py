"""Determine the next business action in the verified current conversation.
No browser/network automation; observations come from the authorized executor.
"""
import argparse, json, re
from pathlib import Path
from lite import read_ledger, find_row, journal, key, FAQ_TOPICS, STAGES
from profiles import get_profile, chat_job_match

def next_step(profile_store,ledger,action_log,job,name,chat,observation,scope=None):
    profile=get_profile(profile_store,job)
    labels=re.findall(r"^沟通职位:\s*(.+)$",chat,re.M)
    if re.findall(r"^成功进入候选人聊天：(.+)$",chat,re.M)!=[name] or len(labels)!=1 or not chat_job_match(profile_store,job,labels[0],name,ledger,scope):
        raise ValueError("当前会话姓名或平台岗位与已确认画像不一致")
    if observation.get("fit") not in ("suitable","not-suitable","review"):
        raise ValueError("先基于已确认的专业画像判断")
    if observation["fit"]!="suitable":
        return {"next":"skip" if observation["fit"]=="not-suitable" else "human-review"}
    if not str(observation.get("basis","")).strip():
        raise ValueError("缺少岗位匹配依据")
    previous=[r for r in journal(action_log) if key(r["name"],r["job"])==key(name,job)]
    if any(r["status"]=="pending" for r in previous):
        return {"next":"pending","reason":"原动作结果未确认，不发其他动作"}
    confirmed={r["action"] for r in previous if r["status"]=="confirmed"}
    _,rows=read_ledger(ledger)
    old=find_row(rows,name,job)
    status=old["状态"] if old else ""
    attachment=observation.get("attachment","unknown")
    # CLI's visible attachment message may be authoritative positive evidence;
    # missing in the loaded window never means absent in all history.
    if any("点击预览附件简历" in x and x.startswith("[candidate]") for x in chat.splitlines()): attachment="received"
    elif any("对方想发送附件简历给您" in x and x.startswith("[candidate]") for x in chat.splitlines()): attachment="pending"
    elif "附件简历消息：已收到（仅当前已加载消息）" in chat: attachment="received"
    if status in ("已归档","简历已入库","已推荐","已约面"):
        return {"next":"skip","reason":"已归档"}
    if attachment=="received" or "agree" in confirmed or status=="简历已收":
        return {"next":"archive","reason":"收到附件后需核实实际文件"}
    if attachment=="pending":
        return {"next":"agree"}  # existing executor checks actual attachment card
    if attachment!="none-visible":
        return {"next":"human-review","reason":"当前附件状态未核实"}
    if "faq_topic" in observation:
        # Semantic intent comes from the current candidate's actual question, not keywords.
        # Only the HR-confirmed exact answer can be sent; never use generated free text.
        topic=observation.get("faq_topic")
        question=observation.get("faq_question")
        configured=profile.get("faq") or {}
        messages=[l for l in chat.splitlines() if l.startswith(("[candidate]","[you]"))]
        if topic not in FAQ_TOPICS or not isinstance(configured,dict) or not configured.get(topic):
            return {"next":"human-review","reason":"该问题没有明确的已确认岗位答复"}
        if not isinstance(question,str) or not question.startswith("[candidate] ") or not messages or messages[-1]!=question:
            return {"next":"human-review","reason":"当前最后一条候选人提问未核实"}
        if status not in STAGES or status in ("简历已收","已归档","简历已入库","已推荐","已约面"):
            return {"next":"human-review","reason":"该阶段问题留给HR"}
        answer=configured[topic]
        if any(r.get("action")=="reply" and r.get("faq_topic")==topic and r["status"]!="not-sent" for r in previous) or any(
                l.startswith("[you] ") and (l.endswith(" "+answer) or l=="[you] "+answer) for l in messages):
            return {"next":"human-review","reason":"相同问答已有回复，避免重复"}
        return {"next":"reply","text":answer,"faq_topic":topic,"after":"本次答疑确认后按原流程判断是否继续求简历"}
    if observation.get("request_state") in ("requested","declined") or "request" in confirmed or status=="已要简历":
        return {"next":"skip","reason":"已有索取记录或明确拒绝，不重复"}
    if observation.get("request_state")!="not-found":
        return {"next":"human-review","reason":"已有索取/拒绝状态未核实"}
    if status and status not in ("未触达","初筛通过","已打招呼","已回复"):
        return {"next":"human-review","reason":"原台账存在其他处理阶段"}
    # The platform requires both parties to have sent at least one message.
    # For an incoming-only visible conversation, open with the HR-confirmed
    # resume phrase instead of attempting a known-unavailable button first.
    incoming_only=(any(l.startswith("[candidate]") for l in chat.splitlines())
                   and not any(l.startswith("[you]") for l in chat.splitlines())
                   and status in ("","未触达","初筛通过"))
    if observation.get("button")=="unavailable-confirmed-not-sent" or incoming_only:
        if any(r["action"]=="reply" and r["status"]=="confirmed" and not r.get("faq_topic") for r in previous) or observation.get("resume_text_already_sent"):
            return {"next":"human-review","reason":"常用语已发，不重复；请核对求简历按钮"}
        phrase=profile["resume_phrase"]
        if not phrase and incoming_only:
            # Actual platform default as stated by audited VIY action.js.
            # Only for suitable candidate-initiated, no own message, no request.
            phrase="方便发一份你的简历过来吗？"
        if not phrase:
            return {"next":"human-review","reason":"本岗无已确认常用语"}
        return {"next":"reply","text":phrase,"after":"确认本次文字已发，再核对同一会话求简历按钮"}
    # Default: existing request-resume protected entry verifies button and identity.
    return {"next":"request","method":"protected-platform-button"}

if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    for k in ("profiles","ledger","journal","chat","observation"):p.add_argument("--"+k,type=Path,required=True)
    p.add_argument("--job",required=True);p.add_argument("--name",required=True);a=p.parse_args()
    try:
        print(json.dumps(next_step(a.profiles,a.ledger,a.journal,a.job,a.name,a.chat.read_text(encoding="utf-8"),json.loads(a.observation.read_text(encoding="utf-8"))),ensure_ascii=False))
    except (OSError,ValueError,KeyError) as e:p.exit(2,f"{e}\n")
