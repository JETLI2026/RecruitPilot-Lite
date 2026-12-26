import tempfile
import unittest
from pathlib import Path
import sys
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import lite

RECOMMEND = """当前岗位：示例岗位 _ 测试市
推荐列表（按来源分组）：共 2 人。
常规推荐（2）
  - 1. 示例甲｜经历:虚构业务经验｜可打招呼
    优势: 虚构项目经验
  - 2. 示例乙｜已有联系｜已打招呼
    优势: 虚构资料
打招呼产生的推荐（0）
  - 暂无
"""

class LiteTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        (self.root / ".recruitpilot-lite-sandbox").write_text("candidate")
        self.ledger = self.root / "ledger.csv"
        self.journal = self.root / "actions.json"
        self.evidence = self.root / "fake.txt"
        self.evidence.write_text("合成测试——不是真实平台回证",encoding="utf-8")

    def test_recommend_exact_job_and_plan(self):
        pool = lite.recommend(RECOMMEND, "示例岗位 _ 测试市")
        ds = [{"name":"示例甲","decision":"greet","basis":"合成经历"}, {"name":"示例乙","decision":"greet","basis":"合成"}]
        self.assertEqual([x["name"] for x in lite.plan(pool, ds, self.ledger, "示例岗位")], ["示例甲"])
        with self.assertRaises(ValueError): lite.recommend(RECOMMEND, "别的岗位")

    def test_rating_recorded_without_default_or_regrading(self):
        pool=lite.recommend(RECOMMEND, "示例岗位 _ 测试市")
        base={"name":"示例甲","decision":"greet","basis":"岗位证据"}
        self.assertIsNone(lite.plan(pool,[base],self.ledger,"示例岗")[0]["rating"])
        self.assertEqual(lite.plan(pool,[{**base,"rating":3}],self.ledger,"示例岗")[0]["rating"],3)
        for invalid in (0,4,True,"3"):
            with self.assertRaises(ValueError):lite.plan(pool,[{**base,"rating":invalid}],self.ledger,"示例岗")
        lite.stage(self.journal,self.ledger,"a","示例甲","示例岗","greet",rating=3,basis=base["basis"])
        lite.finish(self.journal,self.ledger,"a","confirmed",self.evidence)
        self.assertEqual(lite.journal(self.journal)[0]["rating"],3)
        self.assertEqual(lite.journal(self.journal)[0]["basis"],base["basis"])
        self.assertEqual(lite.read_ledger(self.ledger)[1][0]["评级"],"⭐⭐⭐")
        lite.update_ledger(self.ledger,"示例甲","示例岗","已打招呼","其他记录",rating=1)
        self.assertEqual(lite.read_ledger(self.ledger)[1][0]["评级"],"⭐⭐⭐")
        lite.stage(self.journal,self.ledger,"b","其他甲","示例岗","greet")
        lite.finish(self.journal,self.ledger,"b","confirmed",self.evidence)
        self.assertEqual(lite.read_ledger(self.ledger)[1][1]["评级"],"")
    def test_unread_complete_and_partial(self):
        raw = "未读筛选：共 1 人（已读取全部 5 人，已到底，按未读角标筛选）。\n候选人明细：\n1. 示例甲｜示例岗｜未读:2｜消息:合成"
        self.assertEqual(lite.unread(raw)["coverage"], "complete")
        self.assertEqual(lite.unread(raw.replace("已读取全部 5 人，已到底","已读取 5 人，达到安全滚动上限截断"))["coverage"], "partial")
        with self.assertRaises(ValueError): lite.unread(raw.replace("共 1 人","共 2 人"))

    def test_unknown_outcome_never_resends(self):
        lite.stage(self.journal, self.ledger, "a", "示例甲", "示例岗", "greet")
        with self.assertRaises(ValueError): lite.stage(self.journal, self.ledger, "b", "示例甲", "示例岗", "greet")
        self.assertFalse(self.ledger.exists())

    def test_confirm_and_repeat_idempotent(self):
        lite.stage(self.journal, self.ledger, "a", "示例甲", "示例岗", "greet")
        lite.finish(self.journal, self.ledger, "a", "confirmed", self.evidence)
        once = self.ledger.read_bytes()
        lite.finish(self.journal, self.ledger, "a", "confirmed", self.evidence)
        self.assertEqual(self.ledger.read_bytes(), once)
        self.assertEqual(lite.read_ledger(self.ledger)[1][0]["状态"], "已打招呼")

    def test_resume_and_local_archive(self):
        lite.stage(self.journal, self.ledger, "a", "示例甲", "示例岗", "request")
        lite.finish(self.journal, self.ledger, "a", "confirmed", self.evidence)
        with self.assertRaises(ValueError): lite.stage(self.journal, self.ledger, "b", "示例甲", "示例岗", "request")
        f=self.root/"fake.pdf"; f.write_bytes(b"synthetic")
        dst=lite.archive(self.ledger,"示例甲","示例岗",f,self.root/"archive")
        self.assertTrue(Path(dst).is_file())
        self.assertEqual(lite.archive(self.ledger,"示例甲","示例岗",f,self.root/"archive"),dst)
        self.assertEqual(len(lite.read_ledger(self.ledger)[1]),1)

    def test_production_write_refused(self):
        outside=self.root/"untagged"/"ledger.csv"
        with self.assertRaises(ValueError): lite.update_ledger(outside,"测试","测试","已打招呼","合成")

if __name__ == "__main__":
    unittest.main()
