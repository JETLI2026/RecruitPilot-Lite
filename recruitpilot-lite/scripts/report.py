# Read-only local dashboard: no browser automation, network, database or source writes.
import argparse
from collections import Counter, defaultdict
from datetime import date, datetime
from html import escape
import json, os, tempfile
from pathlib import Path
from lite import journal, key, read_ledger

KINDS = ("greet", "reply", "request", "agree")
LABELS = ("主动招呼", "文字回复", "求简历按钮", "同意附件")
COPY_SCRIPT = "<script>\nasync function copyResume(button) {\n  const box=button.closest('.resume-file'), field=box.querySelector('input'), status=box.querySelector('.copy-status');\n  let copied=false;\n  try { if(navigator.clipboard && navigator.clipboard.writeText) { await navigator.clipboard.writeText(field.value); copied=true; } } catch (_) {}\n  if(!copied) { field.hidden=false; field.focus(); field.select(); try { copied=document.execCommand('copy'); } catch (_) {} }\n  field.hidden=copied;\n  status.textContent=copied?'已复制，请粘贴到浏览器地址栏':'已选中链接，请按 Ctrl+C 复制';\n}\nfor(const button of document.querySelectorAll('.copy-resume')) button.addEventListener('click',()=>copyResume(button));\nfor(const link of document.querySelectorAll('.local-open')) link.addEventListener('click',event=>{\n  if(location.protocol!=='file:') {event.preventDefault();link.closest('.resume-file').querySelector('.copy-status').textContent='当前预览不支持直接打开，请点击复制链接。';}\n});\n</script>"

def collect(work, day):
    ledger_path, actions_path = work/"ledger.csv", work/"actions.json"
    if not ledger_path.is_file():
        raise ValueError("工作区缺少台账")
    _, rows = read_ledger(ledger_path)
    groups = defaultdict(Counter)
    profiles_path = work/"profiles.json"
    if profiles_path.is_file():
        for name, item in json.loads(profiles_path.read_text(encoding="utf-8-sig")).items():
            if item.get("confirmed"): groups[name]
    today, pending, invalid = {}, {}, 0
    for row in journal(actions_path):
        kind, status = row.get("action"), row.get("status")
        if kind not in KINDS: continue
        ident = (key(row["name"], row["job"]), kind)
        if status == "pending": pending[ident] = row
        if status != "confirmed": continue
        try:
            started = datetime.fromisoformat(row["created"].replace("Z","+00:00"))
            if started.tzinfo is None: raise ValueError("missing timezone")
            if started.astimezone().date() == day: today[ident] = row
        except (ValueError, KeyError, AttributeError, TypeError):
            invalid += 1
    stars, highlights = Counter(), []
    for r in today.values():
        g = groups[r["job"]]
        g[r["action"]] += 1
        if r["action"] == "greet":
            rating = r.get("rating")
            rating = rating if type(rating) is int and rating in (1,2,3) else 0
            stars[rating] += 1
            g[f"star{rating}"] += 1
            if rating == 3: highlights.append((r["name"],r["job"],r.get("basis") or "未记录理由"))
    todo, paths = [], []
    for r in rows:
        state, path = r["状态"],r["简历路径"]
        person = (r["姓名"],r["应聘岗位"])
        local=Path(path) if path and not path.startswith(("//","\\\\")) else None
        linked=bool(local and local.is_absolute() and local.suffix.lower() in (".pdf",".doc",".docx",".rtf") and local.is_file())
        if linked:
            paths.append((*person,local.as_uri()))
        elif state in ("简历已收","已归档","简历已入库") or "【已收附件】" in r["备注"] or "已同意接收附件" in r["备注"]:
            todo.append((*person,"已收，待保存并关联" if not path else "本地简历未找到，待补归档"))
    return dict(groups=groups,totals=Counter(r["action"] for r in today.values()),stars=stars,
                highlights=highlights,received=[(r["name"],r["job"],"本日已确认同意附件") for r in today.values() if r["action"]=="agree"],
                todo=todo,paths=paths,
                pending=[(r["name"],r["job"],dict(zip(KINDS,LABELS))[r["action"]]) for r in pending.values()],
                invalid=invalid,known=actions_path.is_file() and not invalid)


def render(d, day, closed=False, note=""):
    e=lambda v:escape(str(v),quote=True)
    num=lambda n:str(n) if d["known"] else "—"
    def table(head, rows):
        if not rows:return '<p class="empty">暂无记录</p>'
        return '<div class="scroll"><table><thead><tr>'+''.join('<th>'+e(x)+'</th>' for x in head)+'</tr></thead><tbody>'+''.join('<tr>'+''.join('<td>'+e(x)+'</td>' for x in r)+'</tr>' for r in rows)+'</tbody></table></div>'
    metrics=[(lab,num(d["totals"][k]),"今日发起 · 已确认") for k,lab in zip(KINDS[:3],LABELS[:3])]
    metrics += [("已收简历",len(d["todo"])+len(d["paths"]),"以已入账为准"),("已归档",len(d["paths"]),"本地文件已关联"),("待归档",len(d["todo"]),"已收但未保存或关联")]
    resume_links='<div class="scroll"><table><thead><tr><th>姓名</th><th>岗位</th><th>简历</th></tr></thead><tbody>'+''.join('<tr><td>'+e(name)+'</td><td>'+e(job)+'</td><td><div class="resume-file"><div class="resume-actions"><a class="btn local-open" href="'+e(uri)+'" target="_blank" rel="noopener">打开简历</a><button type="button" class="copy-resume">复制链接</button></div><input type="text" hidden readonly aria-label="简历链接，可手动复制" value="'+e(uri)+'"><small class="copy-status" role="status"></small></div></td></tr>' for name,job,uri in d["paths"])+'</tbody></table></div>' if d["paths"] else '<p class="empty">暂无已归档简历</p>'
    cards=''.join('<article><span>'+e(l)+'</span><b>'+e(n)+'</b><small>'+e(h)+'</small></article>' for l,n,h in metrics)
    stars=''.join('<article><span>'+e("⭐"*i if i else "未评级")+'</span><b>'+num(d["stars"][i])+'</b></article>' for i in (3,2,1,0))
    roles=[]
    for role,g in sorted(d["groups"].items(),key=lambda x:(-x[1]["greet"],x[0])):
        bar=f'<div class="bar"><i style="width:{round(100*g["greet"]/max(1,d["totals"]["greet"]))}%"></i></div>' if d["known"] else ""
        roles.append('<tr><td>'+e(role)+'</td><td><strong>'+num(g["greet"])+'</strong>'+bar+'</td>'+''.join('<td>'+num(g[k])+'</td>' for k in (*KINDS[1:],"star3","star2","star1","star0"))+'</tr>')
    role_table=''.join(roles) or '<tr><td colspan="9">暂无岗位记录</td></tr>'
    warning="" if d["known"] else '<p class="alert">动作日志缺失或有无效时间，今日动作数未完整核实。</p>'
    stage="当日收工汇总" if closed else "今日阶段汇总"
    now=datetime.now().astimezone().strftime("%Y-%m-%d %H:%M")
    return f'''<!doctype html><html lang="zh-CN"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>RecruitPilot · {e(day)} 招聘看板</title><style>
:root{{--ink:#162c33;--muted:#526b72;--line:#dce7e6;--teal:#147d74;--paper:#f5f8f7}}*{{box-sizing:border-box}}body{{background:var(--paper);color:var(--ink);font:15px/1.55 "Microsoft YaHei",system-ui,sans-serif;margin:0}}main{{max-width:1180px;margin:auto;padding:28px 24px 42px}}header{{display:flex;justify-content:space-between;align-items:flex-end;gap:12px;margin-bottom:20px}}h1{{margin:4px 0;font-size:30px;letter-spacing:-1px}}.tag{{display:inline-block;background:#dcf0ec;padding:4px 10px;border-radius:20px;color:#176b64;font-weight:600}}.sub,small,.empty{{color:var(--muted)}}.btn{{color:#147d74;text-decoration:none;font-weight:600}}.resume-file [hidden]{{display:none!important}}.resume-actions{{display:flex;align-items:center;gap:8px;flex-wrap:wrap}}.resume-actions a,.resume-actions button{{white-space:nowrap}}.resume-actions a{{background:var(--teal);color:white;padding:5px 8px;border-radius:6px}}.copy-status:empty{{display:none}}.copy-status{{display:block;margin-top:4px}}.resume-file input{{display:block;width:100%;min-width:170px;font-size:12px;padding:6px;margin-top:6px;border:1px solid var(--line);border-radius:5px;color:var(--ink)}}.copy-resume{{border:1px solid var(--teal);border-radius:6px;background:#e8f1ef;color:var(--teal);padding:5px 8px;cursor:pointer;font-weight:600}}h2{{font-size:18px;margin:0 0 13px}}.metrics{{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:12px}}article,section{{background:white;border:1px solid var(--line);border-radius:14px;padding:16px 18px}}article span,article small{{display:block}}article b{{font-size:32px;line-height:1.5;color:var(--teal)}}section{{margin:16px 0}}.scroll{{overflow-x:auto}}table{{width:100%;border-collapse:collapse;text-align:left}}th,td{{padding:10px;border-bottom:1px solid var(--line);vertical-align:top}}th{{font-size:12px;color:var(--muted);background:#f4f7f7}}.bar{{height:6px;min-width:56px;border-radius:4px;background:#e8f1ef;margin:5px 0}}.bar i{{display:block;height:100%;border-radius:4px;background:var(--teal)}}.stars{{display:grid;grid-template-columns:repeat(4,1fr);gap:10px;margin-bottom:18px}}.stars article{{background:#f5f8f7;padding:12px}}.stars b{{font-size:23px}}.alert{{background:#fff2d8;padding:9px;border-radius:8px;color:#794b00}}details{{margin:12px 0}}summary{{cursor:pointer;font-weight:600}}footer{{color:var(--muted);font-size:12px;border-top:1px solid var(--line);padding-top:12px}}@media(max-width:650px){{main{{padding:16px 12px}}header{{display:block}}h1{{font-size:24px}}.metrics,.stars{{grid-template-columns:repeat(2,1fr);gap:8px}}article,section{{padding:12px}}article b{{font-size:28px}}table{{min-width:470px}}th,td{{padding:8px}}}}
</style></head><body><main><header><div><span class="tag">RecruitPilot Lite · 本地看板</span><h1>{e(day)} 招聘进展</h1><div class="sub">{e(stage)} · 截至 {e(now)}</div></div><div class="sub">每轮刷新 · 不操作平台</div></header>
{warning}<div class="metrics">{cards}</div>
<section><h2>按岗招聘进展</h2><div class="scroll"><table><thead><tr><th>岗位</th><th>招呼</th><th>文字回复</th><th>求简历</th><th>同意附件</th><th>⭐⭐⭐</th><th>⭐⭐</th><th>⭐</th><th>未评级</th></tr></thead><tbody>{role_table}</tbody></table></div></section>
<section><h2>人选质量 · 三星重点人选</h2><div class="stars">{stars}</div>{table(("姓名","岗位","专业匹配依据"),d["highlights"])}</section>
<section><h2>简历收取与归档</h2><details><summary>今日确认同意附件 · {num(d["totals"]["agree"])}</summary>{table(("姓名","岗位","证据"),d["received"])}</details><h3>已收待归档 · {len(d["todo"])}</h3>{table(("姓名","岗位","台账状态"),d["todo"])}<h3>已归档简历 · {len(d["paths"])}</h3>{resume_links}</section>
<section><h2>待处理事项</h2>{table(("姓名","岗位","待核动作"),d["pending"])}<p>{e(note) if note else "未读进展以本轮业务反馈为准，历史列表不等于当前未读数量。"}</p></section>
<footer>今日动作按本地日期发起且已确认的人岗动作去重；旧星级缺失则未评级。当前台账无可靠收取/归档日期，已收与归档存量不冒充今日新增；简历链接仅适用于存有文件的本机；复制后粘贴到浏览器地址栏。收工状态须HR或已预设收工任务明确指定。本页含业务信息，仅本机使用，不上传。</footer></main>{COPY_SCRIPT}</body></html>'''

def main():
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--workspace",required=True,type=Path)
    ap.add_argument("--date",type=date.fromisoformat,default=date.today())
    ap.add_argument("--closed",action="store_true",help="仅在HR明确收工或既定收工任务时使用")
    ap.add_argument("--note",default="",help="已核实的业务待办")
    a=ap.parse_args()
    try:
        work=a.workspace.resolve()
        data=collect(work,a.date)
        dest=work/"reports";dest.mkdir(exist_ok=True)
        output=dest/f"{a.date.isoformat()}.html"
        fd,tmp=tempfile.mkstemp(dir=dest,prefix=".report-",suffix=".html")
        try:
            with os.fdopen(fd,"w",encoding="utf8") as f:f.write(render(data,a.date,a.closed,a.note))
            os.replace(tmp,output)
        finally:
            if os.path.exists(tmp):os.unlink(tmp)
        print(output)
    except (ValueError,OSError,KeyError,TypeError) as exc:
        ap.exit(2,f"看板生成失败（不影响招聘流程）：{exc}\n")
if __name__=="__main__":main()
