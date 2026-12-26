import argparse, contextlib, json, tempfile, shutil, unittest, sys
from pathlib import Path
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[2]))
import onboard
class Fake:
    calls=[]
    login_raw="已在浏览器中打开 Boss 登录页：https://www.zhipin.com/"
    positions_raw="已读取 1 个职位。\n职位明细：\n1. 测试职位｜状态:开放中"
    def __init__(self,root,work,bash):self.env={};self.work=work
    @contextlib.contextmanager
    def session(self):yield self
    def call(self,kind,command):
        assert self.env["BOSS_RUN_REQUIRE_HEADED"]=="1"
        assert self.env["BOSS_RUN_NO_RISKSCAN"]=="0"
        assert kind=="read"
        self.calls.append(command)
        return 0,self.login_raw if command=="login" else self.positions_raw,self.work/"test.log"
class FirstRun(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.root=Path(self.tmp.name)
        self.guard=self.root/"boss-outreach-copilot"
        self.work=self.root/"lite_work"
        (self.guard/"templates").mkdir(parents=True)
        (self.guard/"templates/outreach-ledger.csv").write_text("姓名,应聘岗位\n",encoding="utf8")
        shutil.copy(Path(onboard.__file__).with_name("setup.py"),self.root/"setup.py")
        self.root_patch=patch.object(onboard,"ROOT",self.root);self.root_patch.start()
        Fake.calls.clear()
    def tearDown(self):self.root_patch.stop();self.tmp.cleanup()
    def args(self,mode='new',stage='start',confirm=True,**kw):
        return argparse.Namespace(mode=mode,stage=stage,confirm_new_account=confirm,bash="bash",
                                  protected_root=kw.get("root"),workspace=kw.get("work"))
    def test_fresh_then_resume(self):
        r=onboard.start(self.args(),Fake);self.assertEqual(r["status"],"awaiting-login")
        self.assertEqual(Fake.calls,["login"])
        self.assertEqual(onboard.start(self.args(),Fake)["status"],"resume-onboarding")
        self.assertEqual(onboard.start(self.args(stage="continue"),Fake)["status"],"needs-profile")
        self.assertEqual(Fake.calls,["login","positions"])
        self.assertEqual((self.work/"profiles.json").read_text(),"{}")
    def test_no_consent(self):
        with self.assertRaises(ValueError):onboard.start(self.args(confirm=False),Fake)
        self.assertFalse(self.work.exists());self.assertEqual(Fake.calls,[])
    def test_upgrade_ready_without_reset(self):
        onboard.start(self.args(),Fake)
        original={"岗位":{"confirmed":{"job":"岗位","platform_job":"岗位 _ 城市 1-2K"}}}
        (self.work/"profiles.json").write_text(json.dumps(original),encoding="utf8")
        old=(self.work/"ledger.csv").read_bytes()
        r=onboard.start(self.args(mode="existing",root=self.guard,work=self.work),Fake)
        self.assertEqual(r["status"],"ready")
        self.assertEqual(Fake.calls,["login"]);self.assertEqual(old,(self.work/"ledger.csv").read_bytes())
    def test_pending_stops_login(self):
        onboard.start(self.args(),Fake)
        (self.guard/".throttle/pending-action.tsv").write_text("pending")
        with self.assertRaises(ValueError):onboard.start(self.args(stage="login"),Fake)
        self.assertEqual(Fake.calls,["login"])
    def test_invalid_positions_not_ready(self):
        onboard.start(self.args(),Fake)
        with patch.object(Fake,"positions_raw",""):
            self.assertEqual(onboard.start(self.args(stage="continue"),Fake)["status"],"blocked")
    def test_existing_without_root_does_not_initialize(self):
        with self.assertRaises(ValueError):onboard.start(self.args(mode="existing"),Fake)
        self.assertFalse(self.work.exists())
if __name__=="__main__":unittest.main()
