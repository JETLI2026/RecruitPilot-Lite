import csv, datetime, hashlib, json, sys, tempfile, unittest
from pathlib import Path
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
import lite, report

class ReportTest(unittest.TestCase):
    def test_report_same_day_dedup_and_preserve_sources(self):
        with tempfile.TemporaryDirectory() as tmp:
            work=Path(tmp)
            now=datetime.datetime.now().astimezone()
            day=now.date()
            old=(now-datetime.timedelta(days=1)).isoformat()
            actions=[dict(name="示例甲",job="示例岗",action="greet",status="confirmed",created=now.isoformat(),rating=3,basis="<example>"),
                     dict(name="示例甲",job="示例岗",action="greet",status="confirmed",created=now.isoformat(),rating=3,basis="<example>"),
                     dict(name="示例乙",job="示例岗",action="greet",status="confirmed",created=now.isoformat()),
                     dict(name="旧样本",job="示例岗",action="greet",status="confirmed",created=old,rating=2),
                     dict(name="示例丙",job="示例岗",action="request",status="pending",created=now.isoformat())]
            journal=work/"actions.json";journal.write_text(json.dumps(actions),encoding="utf8")
            ledger=work/"ledger.csv"
            sample=work/"example.pdf";sample.write_bytes(b"synthetic PDF")
            with ledger.open("w",encoding="utf-8-sig",newline="") as f:
                w=csv.DictWriter(f,fieldnames=lite.HEADER);w.writeheader()
                for name,status,path in [("示例甲","简历已收",""),("示例乙","简历已入库",str(sample))]:
                    w.writerow(dict.fromkeys(lite.HEADER,"")|{"姓名":name,"应聘岗位":"示例岗","状态":status,"简历路径":path})
            saved=(journal.read_bytes(),ledger.read_bytes())
            result=report.collect(work,day)
            self.assertEqual(result["totals"]["greet"],2)
            self.assertEqual((result["stars"][3],result["stars"][0]),(1,1))
            self.assertEqual((len(result["todo"]),len(result["paths"]),len(result["pending"])),(1,1,1))
            with patch.object(sys,"argv",["report.py","--workspace",str(work),"--closed","--note","<待核>"]):report.main()
            page=work/"reports"/f"{day.isoformat()}.html"
            self.assertIn("当日收工汇总",page.read_text("utf8"))
            self.assertIn("&lt;example&gt;",page.read_text("utf8"))
            self.assertIn("&lt;待核&gt;",page.read_text("utf8"))
            self.assertIn(sample.as_uri(),page.read_text("utf8"))
            self.assertIn("打开简历",page.read_text("utf8"))
            self.assertIn("复制链接",page.read_text("utf8"))
            self.assertIn('hidden readonly aria-label="简历链接，可手动复制" value="'+sample.as_uri()+'"',page.read_text("utf8"))
            self.assertIn('class="btn local-open" href=',page.read_text("utf8"))
            self.assertIn('当前预览不支持直接打开，请点击复制链接。',page.read_text("utf8"))
            self.assertIn("已选中链接，请按 Ctrl+C 复制",page.read_text("utf8"))
            self.assertNotIn("简历路径待核",page.read_text("utf8"))
            with patch.object(sys,"argv",["report.py","--workspace",str(work)]):report.main()
            self.assertIn("今日阶段汇总",page.read_text("utf8"))
            self.assertEqual((journal.read_bytes(),ledger.read_bytes()),saved)
            self.assertEqual(len(list((work/"reports").glob("*.html"))),1)
            journal.unlink()
            self.assertFalse(report.collect(work,day)["known"])
if __name__=="__main__": unittest.main()
