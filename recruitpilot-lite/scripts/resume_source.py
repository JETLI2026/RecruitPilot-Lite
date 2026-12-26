# Local receipt preferences only; no mailbox credentials, platform calls or file parsing.
import argparse, json, os, tempfile
from pathlib import Path
from lite import require_sandbox

MODES=("workbuddy-mail","local-files","later")
EXTENSIONS=(".pdf",".doc",".docx",".rtf")

def load(work):
    p=work/"resume-source.json"
    require_sandbox(p)
    if not p.is_file():return {"mode":"unset"}
    data=json.loads(p.read_text(encoding="utf-8"))
    if data.get("mode") not in MODES:raise ValueError("简历收取方式不明，请询问HR")
    return data

def configure(work,mode,directory=None):
    p=work/"resume-source.json";require_sandbox(p)
    if mode not in MODES:raise ValueError("无效收取方式")
    data={"mode":mode}
    if mode!="later":
        if directory is None or not directory.is_absolute() or str(directory).startswith(("//","\\\\")) or not directory.is_dir():
            raise ValueError("请指定HR确认的现有本机简历收取目录")
        data["directory"]=str(directory.resolve())
    fd,tmp=tempfile.mkstemp(dir=work,prefix=".resume-source-",suffix=".tmp")
    try:
        with os.fdopen(fd,"w",encoding="utf-8") as f:json.dump(data,f,ensure_ascii=False)
        os.replace(tmp,p)
    finally:
        if os.path.exists(tmp):os.unlink(tmp)
    return data

def local_files(work):
    data=load(work)
    if data["mode"] in ("unset","later"):return {**data,"files":[]}
    directory=Path(data["directory"])
    if not directory.is_dir():raise ValueError("已选简历目录不可用，请确认位置")
    # Read filenames only from the approved folder, never recurse or open attachments.
    files=[str(f) for f in sorted(directory.iterdir()) if not f.is_symlink() and f.suffix.lower() in EXTENSIONS and f.is_file() and f.stat().st_size]
    return {**data,"files":files}

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument("--workspace",required=True,type=Path)
    s=p.add_subparsers(dest="cmd",required=True);s.add_parser("show");s.add_parser("list")
    q=s.add_parser("configure");q.add_argument("--mode",choices=MODES,required=True);q.add_argument("--directory",type=Path)
    a=p.parse_args()
    try:
        r=configure(a.workspace,a.mode,a.directory) if a.cmd=="configure" else local_files(a.workspace) if a.cmd=="list" else load(a.workspace)
        print(json.dumps(r,ensure_ascii=False))
    except (OSError,ValueError,KeyError) as e:p.exit(2,f"{e}\n")
if __name__=="__main__":main()
