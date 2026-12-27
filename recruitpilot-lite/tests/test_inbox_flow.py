import tempfile,unittest,sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
from profiles import save_draft,confirm
from test_profiles import PROFILE
from inbox_flow import next_step
from lite import stage,finish
class FlowTests(unittest.TestCase):
    def setUp(self):
        t=tempfile.TemporaryDirectory();self.addCleanup(t.cleanup)
        self.root=Path(t.name);(self.root/".recruitpilot-lite-sandbox").touch()
        self.profiles=self.root/"profiles.json";self.ledger=self.root/"ledger.csv";self.log=self.root/"actions.json"
        p={**PROFILE,"resume_phrase":"方便提供简历吗？"};r=save_draft(self.profiles,p);confirm(self.profiles,p["job"],r["draft_revision"])
        self.chat="成功进入候选人聊天：示例甲\n沟通职位: 示例岗位 _ 测试市\n附件简历消息：未发现（仅当前已加载消息）"
        self.obs={"fit":"suitable","basis":"合成专业技能证据","attachment":"none-visible","request_state":"not-found"}
    def decide(self,**obs):
        return next_step(self.profiles,self.ledger,self.log,"示例岗位","示例甲",self.chat,{**self.obs,**obs})
    def test_button_then_common_phrase_then_request(self):
        self.assertEqual(self.decide()["next"],"request")
        self.assertEqual(self.decide(button="unavailable-confirmed-not-sent")["next"],"reply")
        stage(self.log,self.ledger,"a","示例甲","示例岗位","reply")
        self.assertEqual(self.decide()["next"],"pending")
        sample=self.root/"proof.txt";sample.write_text("仅合成",encoding="utf-8")
        finish(self.log,self.ledger,"a","confirmed",sample)
        from lite import read_ledger
        self.assertEqual(read_ledger(self.ledger)[1][0]["状态"],"已回复")
        self.assertEqual(self.decide(button="unavailable-confirmed-not-sent")["next"],"human-review")
        self.assertEqual(self.decide()["next"],"request")
    def test_first_incoming_message_replies_before_request(self):
        self.chat+="\n[candidate] 昨天 14:30 您好，我想应聘"
        self.assertEqual(self.decide()["next"],"reply")
        self.assertEqual(self.decide(request_state="requested")["next"],"skip")
        self.assertEqual(self.decide(attachment="pending")["next"],"agree")
        self.chat+="\n[you] 10:00 方便提供简历吗？"
        self.assertEqual(self.decide()["next"],"request")
    def test_first_incoming_without_configured_phrase_uses_platform_default(self):
        from profiles import get_profile
        p={**get_profile(self.profiles,"示例岗位"),"resume_phrase":""}
        rev=save_draft(self.profiles,p);confirm(self.profiles,p["job"],rev["draft_revision"])
        self.chat+="\n[candidate] 10:31 您好，想要发一份简历"
        self.assertEqual(self.decide()["text"],"方便发一份你的简历过来吗？")
        self.assertEqual(self.decide(request_state="requested")["next"],"skip")
        self.chat+="\n[you] 10:32 方便发一份你的简历过来吗？"
        self.assertEqual(self.decide()["next"],"request")
    def test_existing_request_or_attachment(self):
        self.assertEqual(self.decide(request_state="requested")["next"],"skip")
        self.assertEqual(self.decide(request_state="declined")["next"],"skip")
        self.assertEqual(self.decide(attachment="pending")["next"],"agree")
        self.assertEqual(self.decide(attachment="received")["next"],"archive")
    def test_refuse_label_in_attachment_card_is_not_refusal_result(self):
        self.chat+="\n[candidate] 09:01 对方想发送附件简历给您，您是否同意 · 拒绝"
        self.assertEqual(self.decide(request_state="declined")["next"],"agree")

    def test_optional_confirmed_faq_uses_exact_answer_and_actual_last_question(self):
        from profiles import get_profile
        from lite import update_ledger,journal
        q="[candidate] 10:31 要经常跑外地吗？"
        self.chat+="\n"+q
        self.assertEqual(self.decide(faq_topic="出差",faq_question=q)["next"],"human-review")
        p={**get_profile(self.profiles,"示例岗位"),"faq":{"出差":"每周约三天省内出差。","工作时间":"九点到六点。"}}
        rev=save_draft(self.profiles,p);self.assertEqual(self.decide(faq_topic="出差",faq_question=q)["next"],"human-review")
        confirm(self.profiles,p["job"],rev["draft_revision"])
        result=self.decide(faq_topic="出差",faq_question=q,text="模型自编答案")
        self.assertEqual((result["next"],result["text"]),("reply","每周约三天省内出差。"))
        self.assertEqual(self.decide(faq_topic="出差",faq_question="[candidate] 10:00 旧问题")["next"],"human-review")
        self.assertEqual(self.decide(faq_topic="人工",faq_question=q)["next"],"human-review")
        update_ledger(self.ledger,"示例甲","示例岗位","已要简历","合成测试")
        self.assertEqual(self.decide(faq_topic="出差",faq_question=q)["next"],"reply")
        stage(self.log,self.ledger,"faq1","示例甲","示例岗位","reply",faq_topic="出差")
        sample=self.root/"proof.txt";sample.write_text("合成确认",encoding="utf8")
        finish(self.log,self.ledger,"faq1","confirmed",sample)
        self.assertEqual(journal(self.log)[0]["faq_topic"],"出差")
        self.assertEqual(self.decide(faq_topic="出差",faq_question=q)["next"],"human-review")
        from lite import read_ledger
        self.assertEqual(read_ledger(self.ledger)[1][0]["状态"],"已要简历")
        self.chat+="\n[you] 10:32 每周约三天省内出差。\n[candidate] 10:33 上班几点？"
        self.assertEqual(self.decide(faq_topic="工作时间",faq_question="[candidate] 10:33 上班几点？")["next"],"reply")
        stage(self.log,self.ledger,"faq2","示例甲","示例岗位","reply",faq_topic="工作时间")
        self.assertEqual(self.decide(faq_topic="工作时间",faq_question="[candidate] 10:33 上班几点？")["next"],"pending")
    def test_faq_with_attachment_prioritizes_original_flow(self):
        self.chat+="\n[candidate] 10:31 对方想发送附件简历给您，您是否同意 · 拒绝"
        self.assertEqual(self.decide(faq_topic="出差",faq_question="anything")["next"],"agree")
    def test_faq_profile_validation_and_old_compatibility(self):
        from profiles import get_profile,gaps
        p=get_profile(self.profiles,"示例岗位")
        self.assertEqual(gaps(p),[])
        for bad in ({"任意聊天":"任何内容"},{"出差":""},{"出差":"两行\n回答"},["出差"]):
            self.assertIn("faq",[x["field"] for x in gaps({**p,"faq":bad})])
        self.assertEqual(gaps({**p,"faq":{}}),[])
    def test_mismatched_chat_and_unconfirmed_candidate(self):
        self.assertEqual(self.decide(fit="review")["next"],"human-review")
        self.chat=self.chat.replace("示例甲","另一人")
        with self.assertRaises(ValueError):self.decide()
if __name__=="__main__":unittest.main()
