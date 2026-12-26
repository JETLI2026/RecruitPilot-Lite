"""First-run dispatcher; no recruiting actions, only guarded login and positions."""
import argparse, json, os, subprocess, sys
from pathlib import Path
ROOT=Path(__file__).resolve().parent
sys.path.insert(0,str(ROOT/"recruitpilot-lite/scripts"))
from direct import ProtectedCLI
from profiles import load_store, gaps
from setup import initialize_new
from resume_source import load as resume_source_status

def profile_status(work):
    db=load_store(work/"profiles.json")
    return [{"job":j,"confirmed":bool(v.get("confirmed")),
             "missing":gaps(v.get("draft") or v.get("confirmed") or {})}
            for j,v in db.items()]

def prepare(a):
    guard=(a.protected_root or ROOT/"boss-outreach-copilot").resolve()
    work=(a.workspace or ROOT/"lite_work").resolve()
    if a.mode=="new":
        if guard!=ROOT/"boss-outreach-copilot" or work!=ROOT/"lite_work":
            raise ValueError("新账号必须使用本包初始化目录；旧账号使用 existing")
        if not a.confirm_new_account:
            raise ValueError("请先确认这是新账号且屏蔽名单已核对；已有历史账号不可按新账号初始化")
        fresh=not work.exists()
        if fresh:
            if a.stage!="start":raise ValueError("先执行 start 初始化")
            initialize_new(ROOT,True)
    else:
        if not a.protected_root or not a.workspace:
            raise ValueError("旧账号需指定原有保护根及已迁移的工作区，绝不初始化")
        fresh=False
    if not (work/".recruitpilot-lite-sandbox").is_file() or not (work/"profiles.json").is_file() or not (work/"ledger.csv").is_file():
        raise ValueError("工作区未完整初始化或迁移；不要创建空账覆盖原有数据")
    return guard,work,fresh

def start(a, cli_factory=ProtectedCLI):
    guard,work,fresh=prepare(a)
    profiles=profile_status(work)
    confirmed=[x["job"] for x in profiles if x["confirmed"]]
    if a.stage=="profile-status":
        return {"status":"ready" if confirmed else "needs-profile","profiles":profiles}
    pending=guard/".throttle/pending-action.tsv"
    if pending.is_file() and pending.stat().st_size:
        raise ValueError("存在待核动作，请由原流程处理，不启动新任务")
    if not (guard/".throttle/avoid-list.tsv").is_file():
        raise ValueError("未确认账号屏蔽名单，请检查原有配置，不自动清空")
    if a.stage=="start" and confirmed and not fresh:
        return {"status":"ready","profiles":profiles,"next":"沿用已确认画像，按 normal 入口执行用户指定任务；不重复登录或初始化"}
    if a.stage=="start" and a.mode=="new" and not fresh:
        return {"status":"resume-onboarding","profiles":profiles,"next":"此前已初始化；若已登录，运行 continue；确需登录时经 HR 确认后运行 login"}
    op="login" if (fresh or a.stage=="login") else "positions"
    cli=cli_factory(guard,work,a.bash)
    cli.env.update(BOSS_BROWSER_HEADLESS="false",RECRUIT_BROWSER_HIDDEN="false",
                   BOSS_RUN_NO_RISKSCAN="0",BOSS_RUN_REQUIRE_HEADED="1")
    with cli.session():
        rc,raw,log=cli.call("read",op)
    if rc:
        return {"status":"blocked","command":op,"exit_code":rc,"diagnostic":str(log),
                "next":"停在原入口，检查实际错误；如明确仅未登录，经HR确认使用login，不自动重试或换路线"}
    if op=="login":
        if "已在浏览器中打开 Boss 登录页" not in raw:
            return {"status":"blocked","diagnostic":str(log),"next":"未确认登录页已打开"}
        return {"status":"awaiting-login","diagnostic":str(log),"next":"请HR在有头浏览器完成登录，回复已登录后运行continue；不轮询、不自动验证"}
    if "已读取" not in raw or "个职位" not in raw or "职位明细" not in raw:
        return {"status":"blocked","diagnostic":str(log),"next":"职位列表未确认，不能把空数据当作无岗位"}
    return {"status":"needs-profile" if not confirmed else "positions-ready","profiles":profiles,
            "positions":raw,"diagnostic":str(log),
            "next":"向HR展示实际开放岗位，选定要招聘的岗位并读取已有JD；对尚无确认画像的岗位主动梳理，只问真实缺口。已有画像不重复梳理。"}
def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--mode",choices=["new","existing"],required=True)
    p.add_argument("--stage",choices=["start","continue","login","profile-status"],default="start")
    p.add_argument("--protected-root",type=Path);p.add_argument("--workspace",type=Path)
    p.add_argument("--bash",required=True);p.add_argument("--confirm-new-account",action="store_true")
    try:
        a=p.parse_args()
        result=start(a)
        work=(a.workspace or ROOT/"lite_work").resolve()
        if result["status"]!="blocked":
            try:result["resume_source"]=resume_source_status(work)
            except (OSError,ValueError,KeyError):result["resume_source"]={"mode":"unset","note":"收取配置不可读，招聘仍可继续"}
    except (OSError,ValueError,subprocess.CalledProcessError) as e:
        result={"status":"blocked","next":str(e)}
    print(json.dumps(result,ensure_ascii=False))
    return 20 if result["status"]=="blocked" else 0
if __name__=="__main__":sys.exit(main())
