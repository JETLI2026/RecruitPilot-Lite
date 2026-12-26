import tempfile
import unittest
from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
from profiles import save_draft, confirm, get_profile, route_unread, chat_job_match

PROFILE={
 "job":"示例岗位", "platform_job":"示例岗位 _ 测试市",
 "purpose":"合成业务目标", "responsibilities":["交付虚构项目"],
 "must_have":[{"skill":"虚构岗位技能","evidence":"曾交付合成案例"}],
 "preferred":[], "not_fit":[], "work_location":"测试市", "salary":"面议", "resume_phrase":""
}

class ProfileTests(unittest.TestCase):
    def setUp(self):
        t=tempfile.TemporaryDirectory(); self.addCleanup(t.cleanup)
        self.root=Path(t.name); (self.root/".recruitpilot-lite-sandbox").touch()
        self.path=self.root/"profiles.json"

    def test_draft_missing_facts_then_confirm(self):
        r=save_draft(self.path,{"job":"示例岗位"})
        self.assertTrue(r["missing"])
        with self.assertRaises(ValueError):confirm(self.path,"示例岗位",r["draft_revision"])
        with self.assertRaises(ValueError):get_profile(self.path,"示例岗位")
        r=save_draft(self.path,PROFILE)
        self.assertFalse(r["missing"])
        confirm(self.path,"示例岗位",r["draft_revision"])
        self.assertEqual(get_profile(self.path,"示例岗位"),PROFILE)

    def test_update_keeps_confirmed_version_until_approval(self):
        r=save_draft(self.path,PROFILE);confirm(self.path,"示例岗位",r["draft_revision"])
        p=save_draft(self.path,{"job":"示例岗位","purpose":"更新的合成目标"})
        self.assertEqual(get_profile(self.path,"示例岗位")["purpose"],PROFILE["purpose"])
        with self.assertRaises(ValueError):confirm(self.path,"示例岗位",r["draft_revision"])
        confirm(self.path,"示例岗位",p["draft_revision"])
        self.assertEqual(get_profile(self.path,"示例岗位")["purpose"],"更新的合成目标")

    def test_route_unread_and_missing_profile(self):
        r=save_draft(self.path,PROFILE);confirm(self.path,"示例岗位",r["draft_revision"])
        raw="未读筛选：共 2 人（已读取全部 5 人，已到底，按未读角标筛选）。\n候选人明细：\n1. 示例甲｜示例岗位 _ 测试市｜未读:1\n2. 示例乙｜未配置岗位｜未读:1"
        rows=route_unread(self.path,raw)["rows"]
        self.assertEqual([x["decision"] for x in rows],["review","missing-profile"])

    def test_base_title_requires_unique_role(self):
        r=save_draft(self.path,PROFILE);confirm(self.path,"示例岗位",r["draft_revision"])
        self.assertTrue(chat_job_match(self.path,"示例岗位","示例岗位"))
        other={**PROFILE,"job":"另一城市岗位","platform_job":"示例岗位 _ 另一城市"}
        r=save_draft(self.path,other);confirm(self.path,other["job"],r["draft_revision"])
        self.assertFalse(chat_job_match(self.path,"示例岗位","示例岗位"))
        self.assertTrue(chat_job_match(self.path,"示例岗位",PROFILE["platform_job"]))

    def test_same_base_actual_ledger_and_scope(self):
        from lite import update_ledger
        first={**PROFILE,"platform_job":"示例岗位 _ 测试市 8-10K"}
        other={**PROFILE,"job":"另一城市岗位","platform_job":"示例岗位 _ 另一城市 8-10K"}
        for x in (first,other):
            r=save_draft(self.path,x);confirm(self.path,x["job"],r["draft_revision"])
        ledger=self.root/"ledger.csv"
        update_ledger(ledger,"示例甲",first["job"],"已打招呼","已确认")
        self.assertTrue(chat_job_match(self.path,first["job"],"示例岗位","示例甲",ledger))
        self.assertFalse(chat_job_match(self.path,other["job"],"示例岗位","示例甲",ledger))
        scope={"binding":{"base":"示例岗位","city":"另一城市","label":other["platform_job"],"jobKey":"100"},"items":[{"name":"示例乙","job":"示例岗位","jobProven":True}]}
        self.assertTrue(chat_job_match(self.path,other["job"],"示例岗位","示例乙",ledger,scope))
        self.assertFalse(chat_job_match(self.path,first["job"],"示例岗位","示例乙",ledger,scope))
        self.assertFalse(chat_job_match(self.path,other["job"],"示例岗位","示例丙",ledger,scope))

if __name__=="__main__":unittest.main()
