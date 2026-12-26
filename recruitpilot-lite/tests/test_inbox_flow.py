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
    def test_mismatched_chat_and_unconfirmed_candidate(self):
        self.assertEqual(self.decide(fit="review")["next"],"human-review")
        self.chat=self.chat.replace("示例甲","另一人")
        with self.assertRaises(ValueError):self.decide()
if __name__=="__main__":unittest.main()
