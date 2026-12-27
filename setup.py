"""Create a new, local-only workspace; never reset an existing account."""
from pathlib import Path
import argparse,csv,json,subprocess,shutil,sys
ROOT=Path(__file__).resolve().parent
GUARD=ROOT/"boss-outreach-copilot"
WORK=ROOT/"lite_work"
def main():
    p=argparse.ArgumentParser(description=__doc__)
    group=p.add_mutually_exclusive_group(required=True);group.add_argument("--check",action="store_true");group.add_argument("--new-account",action="store_true")
    p.add_argument("--confirm-avoid-list",action="store_true");p.add_argument("--bash",default="bash")
    a=p.parse_args()
    if a.check:
        for f in sorted(list((GUARD/"scripts").rglob("*.sh"))+list((ROOT/"_deliver/RP216/candidate/scripts").rglob("*.sh"))):
            subprocess.run([a.bash,"-n",f.as_posix()],check=True)
        ver=subprocess.run([a.bash,"-c","boss version"],capture_output=True,text=True,encoding="utf8",errors="replace",check=True).stdout
        if "@viyzhu/boss-cli-fork 0.8.13" not in ver:raise SystemExit("CLI版本不是0.8.13，请核对，不自动升级")
        for f in sorted(list((GUARD/"scripts").rglob("*.mjs"))+list((ROOT/"_deliver/RP216/candidate/scripts").rglob("*.mjs"))+[ROOT/"recruitpilot-lite/scripts/recommend-select-loader.mjs",ROOT/"recruitpilot-lite/scripts/current-chat-loader.mjs"]):
            subprocess.run([a.bash,"-c",'node --check "$1"',"lite",f.as_posix()],check=True)
        print("脚本语法、实际CLI版本检查通过；未打开浏览器。")
        return
    try: initialize_new(ROOT,a.confirm_avoid_list)
    except ValueError as e: raise SystemExit(str(e))

def initialize_new(root,confirmed):
    if not confirmed:raise ValueError("请HR明确确认新账号且核对屏蔽名单；已有账号不得初始化")
    guard=root/"boss-outreach-copilot";work=root/"lite_work";official=root/"02-sourcing/dedup-ledger.csv";state=guard/".throttle"
    if official.exists() or work.exists() or state.exists():raise ValueError("已有本地状态或台账，不覆盖")
    state.mkdir(); official.parent.mkdir(exist_ok=True);work.mkdir();(work/".recruitpilot-lite-sandbox").touch()
    (state/"avoid-list.tsv").write_text("# HR已确认新账号屏蔽名单初始为空；后续按内部规则维护\\n",encoding="utf8")
    shutil.copy2(guard/"templates/outreach-ledger.csv",official);shutil.copy2(official,work/"ledger.csv")
    (work/"profiles.json").write_text("{}",encoding="utf8")
    for name in ("简历","简历归档"):(root/name).mkdir(exist_ok=True)
    print("新账号本地工作区已创建，未触达平台。请先确认岗位画像。")
if __name__=="__main__":main()
