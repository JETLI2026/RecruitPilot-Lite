"""Thin READ-only adapter for existing protected RecruitPilot CLI gateway.
Never invokes raw browser/CDP or writes to a BOSS conversation.
"""
import argparse
import subprocess
from pathlib import Path
from uuid import uuid4
from lite import require_sandbox, recommend, unread

def read_once(root, bash, output, operation, job="", limit=100):
    require_sandbox(output)
    if output.exists():
        raise ValueError("诊断输出已存在，不覆盖")
    scripts = root / "scripts"
    for item in ("preflight-card.sh", "throttle.sh", "boss-exec.sh"):
        if not (scripts / item).is_file():
            raise ValueError("受保护执行组件不完整")
    # Current job is read, never auto-selected a second time by this adapter.
    if operation == "recommend":
        if not job:
            raise ValueError("提供已人工确认的准确平台岗位标题")
        args = ["recommend"]
    elif operation == "unread":
        if not 1 <= limit <= 200:
            raise ValueError("初次只读清点上限 1–200 条会话；部分覆盖不等于清零")
        args = ["list", "--unread", "--limit", str(limit)]
    else:
        raise ValueError("只允许只读推荐和未读名单")
    def run(script, *args):
        return subprocess.run([bash, (scripts/script).as_posix(), *args],
                              cwd=root, check=False).returncode
    owner = "lite-reader-"+uuid4().hex
    if run("preflight-card.sh") != 0:
        raise ValueError("现有正式保护入口体检未通过")
    if run("throttle.sh", "lock", "acquire", owner) != 0:
        raise ValueError("账号正在使用，未进入平台")
    try:
        if run("throttle.sh", "session", "--reason-code") != 0 or run("throttle.sh", "check", "read", "1") != 0:
            raise ValueError("现有节奏/会话检查未通过")
        rc = run("boss-exec.sh", "90", output.resolve().as_posix(), *args)
        if rc != 0:
            raise ValueError(f"保护入口 rc={rc}：停止，不重试；原日志保留")
    finally:
        if run("throttle.sh", "lock", "release", owner) != 0:
            raise ValueError("原执行锁释放未确认，请核对正式入口")
    raw = output.read_text(encoding="utf-8")
    return recommend(raw, job) if operation == "recommend" else unread(raw)

if __name__ == "__main__":
    import json
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--protected-root",type=Path,required=True)
    p.add_argument("--bash",default="bash")
    p.add_argument("--output",type=Path,required=True)
    p.add_argument("--authorized-read",action="store_true",help="仅 Windows 真机验收阶段，确认账号与本次读取范围后使用")
    p.add_argument("operation",choices=("recommend","unread"))
    p.add_argument("--platform-job",default="")
    p.add_argument("--limit",type=int,default=100)
    a=p.parse_args()
    if not a.authorized_read:
        p.error("确认只读范围后才启用，默认不会触达真实页面")
    try:
        print(json.dumps(read_once(a.protected_root.resolve(),a.bash,a.output,a.operation,a.platform_job,a.limit),ensure_ascii=False))
    except (ValueError,OSError) as e:
        p.exit(2,f"{e}\n")
