import sys,tempfile,unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
from profiles import save_draft,confirm
from test_profiles import PROFILE
from direct import greet_screen,intake_step,actual_greet_proof,actual_intake_proof,snapshot,talent_search,chat_text
from lite import recommend,journal
from test_lite import RECOMMEND

class FakeCLI:
    def __init__(self,root,replies):self.root=root;self.replies=iter(replies);self.calls=[]
    def call(self,kind,*args):
        self.calls.append((kind,)+args);rc,raw=next(self.replies)
        path=self.root/("fake-"+str(len(self.calls))+".log");path.write_text(raw,encoding="utf-8")
        return rc,raw,path

class DirectTests(unittest.TestCase):
    def setUp(self):
        t=tempfile.TemporaryDirectory();self.addCleanup(t.cleanup);self.root=Path(t.name);(self.root/".recruitpilot-lite-sandbox").touch()
        self.profiles=self.root/"profiles.json";self.ledger=self.root/"ledger.csv";self.log=self.root/"actions.json"
        r=save_draft(self.profiles,{**PROFILE,"resume_phrase":"合成常用语"});confirm(self.profiles,"示例岗位",r["draft_revision"])
        self.pool=recommend(RECOMMEND,PROFILE["platform_job"])
        self.ds=[{"name":"示例甲","decision":"greet","basis":"合成岗位技能"}]
    def test_prepare_recommend_only_when_wrong_job(self):
        wrong=RECOMMEND.replace(PROFILE["platform_job"],"其他岗位")
        cli=FakeCLI(self.root,[(0,wrong),(0,RECOMMEND)])
        pool,_=snapshot(cli,self.profiles,"示例岗位",prepare=True)
        self.assertEqual(pool,self.pool)
        self.assertEqual(cli.calls,[("read","recommend"),("read","recommend",PROFILE["platform_job"])])
        cli=FakeCLI(self.root,[(0,RECOMMEND)])
        snapshot(cli,self.profiles,"示例岗位",prepare=True)
        self.assertEqual(cli.calls,[("read","recommend")])
        cli=FakeCLI(self.root,[(0,wrong)])
        with self.assertRaises(ValueError):snapshot(cli,self.profiles,"示例岗位")
        self.assertEqual(len(cli.calls),1)
    def test_talent_search_guarded_read_only(self):
        base=PROFILE["platform_job"].split(" _ ",1)[0]
        raw=f"常规搜索结果（关键词：专业技能；当前岗位：{base}；城市：测试市）\n共 1 人\n\n1. 示例**｜合成资料"
        cli=FakeCLI(self.root,[(0,raw)])
        result=talent_search(cli,self.profiles,"示例岗位","专业技能",city="测试市",degree="本科及以上")
        self.assertEqual(result["count"],1)
        self.assertEqual(cli.calls,[("read","search","专业技能","--city","测试市","--job",base,"--degree","本科及以上")])
        cli=FakeCLI(self.root,[(0,raw.replace(f"当前岗位：{base}","当前岗位：不限职位"))])
        self.assertEqual(talent_search(cli,self.profiles,"示例岗位","专业技能",city="测试市",all_positions=True)["platform_filter"],"不限职位")
        self.assertNotIn("--job",cli.calls[0])
        self.assertFalse(self.ledger.exists())
        cli=FakeCLI(self.root,[(0,raw.replace("测试市）","错误市）"))])
        with self.assertRaises(ValueError):talent_search(cli,self.profiles,"示例岗位","专业技能",city="测试市")
        self.assertEqual(len(cli.calls),1)
    def test_chat_index_resolves_only_current_workspace(self):
        import json
        log=self.root/"real.log";log.write_text("sample chat",encoding="utf8")
        idx=self.root/"chat.json";idx.write_text(json.dumps({"chat":str(log)}),encoding="utf8")
        self.assertEqual(chat_text(idx,self.root),"sample chat")
        self.assertEqual(chat_text(log,self.root),"sample chat")
        idx.write_text(json.dumps({"chat":str(self.root.parent/"outside.log")}),encoding="utf8")
        with self.assertRaises(ValueError):chat_text(idx,self.root)
    def test_direct_greet_cli_same_page_and_batch_review(self):
        after=RECOMMEND.replace("可打招呼","已打招呼")
        cli=FakeCLI(self.root,[(0,"已对 示例甲 点击“打招呼”。\n"+after)])
        r=greet_screen(cli,self.profiles,self.ledger,self.log,"示例岗位",self.ds,self.pool,3)
        self.assertEqual(cli.calls,[("greet","greet","示例甲")])
        self.assertEqual(r["actions"][0]["status"],"confirmed")
        self.assertEqual(journal(self.log)[0]["status"],"confirmed")
        self.assertTrue(self.ledger.exists())
    def test_greet_rating_transmitted_and_returned(self):
        from unittest.mock import patch
        from types import SimpleNamespace
        from receipt_bridge import bind
        after=RECOMMEND.replace("可打招呼","已打招呼")
        cli=FakeCLI(self.root,[(0,"已对 示例甲 点击“打招呼”。\n"+after)])
        ds=[{**self.ds[0],"rating":3}]
        result=greet_screen(cli,self.profiles,self.ledger,self.log,"示例岗位",ds,self.pool,1)
        row=result["actions"][0]
        self.assertEqual((row["rating"],row["basis"]),(3,ds[0]["basis"]))
        guarded=SimpleNamespace(root=self.root,env={})
        with patch("receipt_bridge.run",return_value="ACTION_ID=test-receipt") as mocked:
            bind(guarded,self.log,row["id"],"greet","示例甲","示例岗位",ds[0]["basis"],3)
            self.assertEqual(mocked.call_args.args[-1],"⭐⭐⭐")
            bind(guarded,self.log,row["id"],"greet","示例甲","示例岗位",ds[0]["basis"],None)
            self.assertEqual(mocked.call_args.args[-1],"")
    def test_two_current_cards_without_switching_recommendation(self):
        raw=RECOMMEND.replace("已有联系｜已打招呼","合成经历｜可打招呼")
        one=raw.replace("示例甲｜经历:虚构业务经验｜可打招呼","示例甲｜经历:虚构业务经验｜已打招呼")
        two=one.replace("示例乙｜合成经历｜可打招呼","示例乙｜合成经历｜已打招呼")
        cli=FakeCLI(self.root,[(0,"已对 示例甲 点击“打招呼”。\n"+one),(0,"已对 示例乙 点击“打招呼”。\n"+two)])
        r=greet_screen(cli,self.profiles,self.ledger,self.log,"示例岗位",self.ds+[{"name":"示例乙","decision":"greet","basis":"岗位技能"}],recommend(raw,PROFILE["platform_job"]),2)
        self.assertEqual([x["status"] for x in r["actions"]],["confirmed","confirmed"])
        self.assertEqual(cli.calls,[("greet","greet","示例甲"),("greet","greet","示例乙")])
    def test_clicked_without_card_transition_stops(self):
        cli=FakeCLI(self.root,[(0,"已对 示例甲 点击“打招呼”。\n"+RECOMMEND)])
        r=greet_screen(cli,self.profiles,self.ledger,self.log,"示例岗位",self.ds,self.pool,2)
        self.assertTrue(r["stopped"])
        self.assertEqual(journal(self.log)[0]["status"],"pending")
    def test_archive_real_file_into_existing_ledger(self):
        from receipt_bridge import archive_verified
        from lite import update_ledger, read_ledger
        from types import SimpleNamespace
        root=self.root/"sample-project"; root.mkdir(); official_dir=root/"02-sourcing";official_dir.mkdir();(official_dir/".recruitpilot-lite-sandbox").touch()
        official=official_dir/"dedup-ledger.csv";update_ledger(official,"示例甲","示例岗位","简历已收","保留备注")
        archive_dir=root/"简历";archive_dir.mkdir()
        adapter=root/"guard";(adapter/"scripts").mkdir(parents=True)
        # Simulate only the old local CSV API; no browser calls.
        (adapter/"scripts/ledger-actions.py").write_text("""from pathlib import Path
from lite import read_ledger as read, write_ledger
STAGES=('未触达','已打招呼','已回复','已要简历','简历已收','简历已入库','已推荐','已约面')
def ledger_path():return Path(__file__).parents[2]/'02-sourcing/dedup-ledger.csv'
def read_ledger(path):
 fields,rows=read(path)
 return path.read_bytes(),'utf-8-sig',fields,rows
def write_csv(path,raw,codec,fields,rows):
 assert path.read_bytes()==raw
 write_ledger(path,fields,rows)
""",encoding="utf8")
        f=self.root/"sample.pdf";f.write_bytes(b"synthetic PDF")
        result=archive_verified(SimpleNamespace(root=adapter),self.ledger,"示例甲","示例岗位",f,archive_dir)
        self.assertTrue(Path(result["path"]).is_file())
        row=read_ledger(official)[1][0]
        self.assertEqual(row["状态"],"简历已入库")
        self.assertIn("保留备注",row["备注"])
        saved=official.read_bytes()
        archive_verified(SimpleNamespace(root=adapter),self.ledger,"示例甲","示例岗位",f,archive_dir)
        self.assertEqual(official.read_bytes(),saved)
    def test_scope_retry_only_after_select_list_not_on_platform_failure(self):
        import json
        from types import SimpleNamespace
        from unittest.mock import patch
        from direct import ProtectedCLI
        cli=ProtectedCLI.__new__(ProtectedCLI);cli.root=self.root/"guard";cli.work=self.root;cli.bash="bash";cli.env={}
        helper=self.root/"_deliver/RP216/candidate/scripts";helper.mkdir(parents=True);(helper/"inbox-headed.sh").touch()
        cli.shell=lambda *args:0
        fail={"items":[],"issue":"select:list","stopReason":"部分，原生未读筛选未确认"}
        good={"items":[],"binding":{"base":"示例岗位","city":"测试市","label":"示例岗位 _ 测试市 8-10K","jobKey":"100"},"stopReason":"完整，已证实列表尾"}
        calls=[]
        def fake(cmd,**kwargs):
            calls.append(cmd)
            Path(kwargs["env"]["RP216_RESULT"]).write_text(json.dumps(fail if len(calls)==1 else good),encoding="utf8")
            return SimpleNamespace(returncode=0)
        with patch("direct.subprocess.run",side_effect=fake):
            data,_=cli.scoped_unread("示例岗位 _ 测试市 8-10K",40)
        self.assertEqual(data,good);self.assertEqual(len(calls),2)
        def partial(cmd,**kwargs):
            Path(kwargs["env"]["RP216_RESULT"]).write_text(json.dumps({**good,"issue":"read:tail-marker-missing","stopReason":"部分"}),encoding="utf8")
            return SimpleNamespace(returncode=0)
        with patch("direct.subprocess.run",side_effect=partial):
            with self.assertRaisesRegex(ValueError,"未证实完整"):
                cli.scoped_unread("示例岗位 _ 测试市 8-10K",40)
        with patch("direct.subprocess.run",return_value=SimpleNamespace(returncode=42)) as mock:
            with self.assertRaises(ValueError):cli.scoped_unread("示例岗位 _ 测试市 8-10K",40)
            self.assertEqual(mock.call_count,1)
    def test_cross_job_restore_once_then_continue_by_name(self):
        import json, os
        from uuid import uuid4
        from direct import ProtectedCLI,current_chat
        from unittest.mock import Mock
        target=PROFILE["platform_job"]
        base,_,suffix=target.partition(" _ ")
        def manifest(title,key,items):
            f=self.root/("scope-"+uuid4().hex+".json")
            data={"binding":{"label":title,"jobKey":key,"base":base,"city":suffix.rsplit(" ",1)[0]},"items":items}
            f.write_text(json.dumps(data),encoding="utf8")
            tick=100+len(list(self.root.glob("scope-*.json")))
            os.utime(f,(tick,tick))
            return data,f
        scope,_=manifest(target,"100",[{"name":"示例甲","job":base,"jobProven":True}])
        manifest("其他岗位 _ 异地 8-10K","200",[])
        cli=ProtectedCLI.__new__(ProtectedCLI);cli.work=self.root
        # Candidate may already be read; an empty fresh unread list is valid.
        cli.scoped_unread=Mock(side_effect=lambda t,n:manifest(t,"100",[]))
        chat="成功进入候选人聊天：示例甲\n沟通职位: "+target
        cli.call=Mock(return_value=(0,chat,self.root/"read.log"))
        for _ in range(3):
            self.assertEqual(current_chat(cli,"示例甲","示例岗位",self.profiles,self.ledger,scope)[0],chat)
        cli.scoped_unread.assert_called_once_with(target,40)
        self.assertEqual(cli.call.call_count,3)
        cli.call.assert_called_with("read","chat","示例甲","--strict")
    def test_restore_failure_stops_before_open_chat(self):
        import json
        from direct import ProtectedCLI,current_chat
        from unittest.mock import Mock
        target=PROFILE["platform_job"]
        scope={"binding":{"label":target,"jobKey":"100"}}
        cli=ProtectedCLI.__new__(ProtectedCLI);cli.work=self.root
        cli.scoped_unread=Mock(side_effect=ValueError("平台保护停止"))
        cli.call=Mock()
        with self.assertRaisesRegex(ValueError,"平台保护停止"):
            current_chat(cli,"示例甲","示例岗位",self.profiles,self.ledger,scope)
        cli.call.assert_not_called()
    def test_chat_diagnostic_retains_rc_and_log_no_retry(self):
        from direct import current_chat
        cli=FakeCLI(self.root,[(1,"未在聊天列表中找到候选人：示例甲")])
        with self.assertRaisesRegex(ValueError,"CLI rc=1.*fake-1.log.*未在聊天列表中找到候选人"):
            current_chat(cli,"示例甲","示例岗位",self.profiles,self.ledger)
        self.assertEqual(len(cli.calls),1)
    def test_received_without_platform_action_and_distinct_archive(self):
        import shutil
        from unittest.mock import Mock
        from direct import ProtectedCLI
        from receipt_bridge import archive_verified
        from lite import read_ledger,find_row
        project=self.root/"fixture"
        guard=project/"boss-outreach-copilot"
        (guard/"scripts").mkdir(parents=True)
        (guard/"templates").mkdir()
        package=Path(__file__).resolve().parents[2]/"boss-outreach-copilot"
        shutil.copy2(package/"scripts/ledger-actions.py",guard/"scripts/ledger-actions.py")
        shutil.copy2(package/"templates/outreach-ledger.csv",guard/"templates/outreach-ledger.csv")
        official_dir=project/"02-sourcing";official_dir.mkdir()
        official=official_dir/"dedup-ledger.csv"
        shutil.copy2(guard/"templates/outreach-ledger.csv",official)
        archive=project/"简历";archive.mkdir()
        cli=ProtectedCLI.__new__(ProtectedCLI);cli.root=guard;cli.work=self.root;cli.call=Mock()
        chat="成功进入候选人聊天：示例甲\n沟通职位: "+PROFILE["platform_job"]+"\n附件简历消息：已收到（仅当前已加载消息）"
        obs={"fit":"not-suitable","basis":"合成判断","attachment":"received"}
        job="示例岗位"
        for _ in range(2):
            result=intake_step(cli,self.profiles,self.ledger,self.log,job,"示例甲",obs,chat)
            self.assertEqual(result["next"],"archive")
            self.assertTrue(result["received_recorded"])
        self.assertEqual(len(read_ledger(official)[1]),1)
        self.assertEqual(find_row(read_ledger(official)[1],"示例甲",job)["状态"],"简历已收")
        self.assertEqual(find_row(read_ledger(self.ledger)[1],"示例甲",job)["状态"],"简历已收")
        alias="示例甲（另一事务所）"
        result=intake_step(cli,self.profiles,self.ledger,self.log,job,"示例甲",obs,chat,alias=alias)
        self.assertEqual(result["ledger_name"],alias)
        self.assertEqual(len(read_ledger(official)[1]),2)
        source=self.root/"sample.pdf";source.write_bytes(b"test file")
        first=archive_verified(cli,self.ledger,alias,job,source,archive,"示例甲")
        self.assertTrue(Path(first["path"]).is_file())
        self.assertEqual(find_row(read_ledger(official)[1],alias,job)["简历路径"],first["path"])
        self.assertEqual(find_row(read_ledger(official)[1],"示例甲",job)["简历路径"],"")
        # Simulate migrated record with valid existing path but lower state on both ledgers.
        from receipt_bridge import official_ledger
        from lite import write_ledger
        mod,path,raw,codec,fields,rows=official_ledger(cli)
        find_row(rows,alias,job)["状态"]="已要简历"
        mod.write_csv(path,raw,codec,fields,rows)
        fields,rows=read_ledger(self.ledger)
        find_row(rows,alias,job)["状态"]="已要简历"
        write_ledger(self.ledger,fields,rows)
        result=intake_step(cli,self.profiles,self.ledger,self.log,job,"示例甲",obs,chat,alias=alias)
        self.assertEqual(result["next"],"skip")
        self.assertEqual(find_row(read_ledger(official)[1],alias,job)["状态"],"简历已入库")
        self.assertEqual(find_row(read_ledger(self.ledger)[1],alias,job)["状态"],"简历已入库")
        second=archive_verified(cli,self.ledger,"漏行示例",job,source,archive)
        self.assertEqual(find_row(read_ledger(official)[1],"漏行示例",job)["简历路径"],second["path"])
        self.assertEqual(len(read_ledger(official)[1]),3)
        self.assertFalse(self.log.exists())
        cli.call.assert_not_called()
        from receipt_bridge import official_ledger,resume_row,mark_reply
        mod,path,raw,codec,fields,rows=official_ledger(cli)
        resume_row(rows,fields,"回复示例",job)
        mod.write_csv(path,raw,codec,fields,rows)
        mark_reply(cli,"回复示例",job)
        self.assertEqual(find_row(read_ledger(official)[1],"回复示例",job)["状态"],"已回复")
        mark_reply(cli,alias,job)
        self.assertEqual(find_row(read_ledger(official)[1],alias,job)["状态"],"简历已入库")
    def test_distinct_alias_never_used_to_send(self):
        from receipt_bridge import ledger_alias
        cli=FakeCLI(self.root,[])
        chat="成功进入候选人聊天：示例甲\n沟通职位: "+PROFILE["platform_job"]+"\n附件简历消息：未发现（仅当前已加载消息）"
        obs={"fit":"suitable","basis":"合成经验","attachment":"none-visible","request_state":"not-found"}
        result=intake_step(cli,self.profiles,self.ledger,self.log,"示例岗位","示例甲",obs,chat,alias="示例甲（不同公司）")
        self.assertEqual(result["next"],"human-review")
        self.assertEqual(cli.calls,[])
        with self.assertRaises(ValueError):ledger_alias("示例甲","示例甲（3年）")
    def test_platform_stop_does_not_continue_or_confirm(self):
        cli=FakeCLI(self.root,[(42,"平台已停止自动操作")])
        r=greet_screen(cli,self.profiles,self.ledger,self.log,"示例岗位",self.ds,self.pool,3)
        self.assertTrue(r["stopped"]);self.assertEqual(len(cli.calls),1)
        self.assertEqual(journal(self.log)[0]["status"],"pending")
    def test_direct_resume_native_action_and_clear_not_sent(self):
        chat="成功进入候选人聊天：示例甲\n沟通职位: 示例岗位 _ 测试市\n附件简历消息：未发现（仅当前已加载消息）"
        obs={"fit":"suitable","basis":"合成技能","attachment":"none-visible","request_state":"not-found"}
        cli=FakeCLI(self.root,[(0,chat),(1,"当前「求简历」不可用。Boss 要求双方各至少发送一条消息后才可以向对方请求附件简历")])
        r=intake_step(cli,self.profiles,self.ledger,self.log,"示例岗位","示例甲",obs,chat)
        self.assertEqual(cli.calls[-1],("resume","action","request-attachment-resume"))
        self.assertEqual(r["status"],"not-sent")
        self.assertEqual(journal(self.log)[0]["status"],"not-sent")
    def test_intake_activity_only_does_not_repeat_review(self):
        from unittest.mock import Mock,patch
        from direct import ProtectedCLI
        title=PROFILE["platform_job"]
        chat=("成功进入候选人聊天：示例甲\n附件简历消息：未发现（仅当前已加载消息）\n"
              "人才摘要：\n姓名: 示例甲\n沟通职位: "+title+"\n当前已加载聊天消息：\n"
              "[you] 09:00 合成招呼\n[candidate] 09:01 有意向")
        before=chat.replace("姓名: 示例甲\n","姓名: 示例甲\n活跃状态: 刚刚活跃\n")
        after=before+"\n[system] 09:02 简历请求已发送"
        cli=ProtectedCLI.__new__(ProtectedCLI);cli.work=self.root
        cli.read_current_chat=Mock(side_effect=[(0,before,self.root/"before.log"),
                                                (0,after,self.root/"after.log")])
        cli.call=Mock(return_value=(0,"已点击确认",self.root/"write.log"))
        obs={"fit":"suitable","basis":"合成技能","attachment":"none-visible","request_state":"not-found"}
        with patch("direct.bind") as bind,patch("direct.settle",return_value="synthetic") as settle:
            result=intake_step(cli,self.profiles,self.ledger,self.log,"示例岗位","示例甲",obs,chat)
        self.assertEqual(result["status"],"confirmed")
        self.assertEqual(cli.read_current_chat.call_count,2)
        self.assertEqual(cli.call.call_count,1)
        bind.assert_called_once();settle.assert_called_once()
        cli.call.assert_called_once_with("resume","action","request-attachment-resume")

    def test_current_read_uses_guarded_chat_and_requires_marker(self):
        from unittest.mock import Mock
        from direct import ProtectedCLI
        cli=ProtectedCLI.__new__(ProtectedCLI); cli.env={"TEST":"1"}
        raw="[Lite] 当前会话同页读取（未重复点击名单）\n合成回包"
        cli.call=Mock(return_value=(0,raw,self.root/"read.log"))
        self.assertEqual(cli.read_current_chat("示例甲")[1],"合成回包")
        cli.call.assert_called_once_with("read","chat","示例甲","--strict")
        self.assertEqual(cli.env,{"TEST":"1"})
        cli.call=Mock(return_value=(0,"无同页标记",self.root/"read.log"))
        with self.assertRaisesRegex(ValueError,"同页读取回执缺失"):
            cli.read_current_chat("示例甲")
        self.assertEqual(cli.env,{"TEST":"1"})

    def test_current_read_failure_never_writes_or_reopens(self):
        from unittest.mock import Mock,patch
        from direct import ProtectedCLI
        cli=ProtectedCLI.__new__(ProtectedCLI); cli.work=self.root
        cli.read_current_chat=Mock(return_value=(1,"当前会话不符",self.root/"read.log"))
        cli.call=Mock()
        chat="成功进入候选人聊天：示例甲\n沟通职位: "+PROFILE["platform_job"]+"\n附件简历消息：未发现（仅当前已加载消息）"
        obs={"fit":"suitable","basis":"合成技能","attachment":"none-visible","request_state":"not-found"}
        with patch("direct.bind") as bind:
            with self.assertRaisesRegex(ValueError,"当前会话无法确认"):
                intake_step(cli,self.profiles,self.ledger,self.log,"示例岗位","示例甲",obs,chat)
            bind.assert_not_called()
        cli.call.assert_not_called()
        self.assertFalse(self.log.exists())

    def test_faq_reply_reuses_same_page_proof_and_receipt(self):
        from unittest.mock import Mock,patch
        from profiles import get_profile
        from direct import ProtectedCLI
        p={**get_profile(self.profiles,"示例岗位"),"faq":{"出差":"每周约三天省内出差。"}}
        rev=save_draft(self.profiles,p);confirm(self.profiles,p["job"],rev["draft_revision"])
        question="[candidate] 09:01 要出差吗？"
        title=p["platform_job"]
        chat=("成功进入候选人聊天：示例甲\n附件简历消息：未发现（仅当前已加载消息）\n沟通职位: "+title+"\n"+question)
        after=chat+"\n[you] 09:02 每周约三天省内出差。"
        cli=ProtectedCLI.__new__(ProtectedCLI);cli.work=self.root
        cli.read_current_chat=Mock(side_effect=[(0,chat,self.root/"before.log"),(0,after,self.root/"after.log")])
        cli.call=Mock(return_value=(0,"文本已提交",self.root/"send.log"))
        obs={"fit":"suitable","basis":"合成岗位技能","attachment":"none-visible","request_state":"not-found","faq_topic":"出差","faq_question":question,"text":"不得使用此自编文字"}
        with patch("direct.bind") as bind,patch("direct.settle",return_value="synthetic") as settle:
            result=intake_step(cli,self.profiles,self.ledger,self.log,"示例岗位","示例甲",obs,chat)
        self.assertEqual(result["status"],"confirmed")
        cli.call.assert_called_once_with("reply","send","--text","每周约三天省内出差。")
        self.assertEqual(cli.read_current_chat.call_count,2)
        self.assertEqual(journal(self.log)[0]["faq_topic"],"出差")
        bind.assert_called_once();settle.assert_called_once()

    def test_prior_same_page_proof_is_valid_next_snapshot(self):
        from direct import stable_chat_snapshot
        marker="[Lite] 当前会话同页读取（未重复点击名单）"
        chat=("成功进入候选人聊天：示例甲\n附件简历消息：未发现（仅当前已加载消息）\n人才摘要：\n"
              "姓名: 示例甲\n活跃状态: 今日活跃\n沟通职位: 示例岗位\n当前已加载聊天消息：\n"
              "[candidate] 09:01 是什么岗位？\n[you] 09:02 实施交付岗")
        self.assertEqual(stable_chat_snapshot(marker+"\n"+chat),stable_chat_snapshot(chat))
        self.assertEqual(stable_chat_snapshot(marker+"\r\n"+chat),stable_chat_snapshot(chat))
        for changed in (chat+"\n[candidate] 09:03 不考虑了",chat+"\n"+marker,marker+"\n"+marker+"\n"+chat,
                        chat.replace("示例甲","示例乙"),chat.replace("未发现","已收到"),chat.replace("实施交付岗","销售岗")):
            self.assertNotEqual(stable_chat_snapshot(changed),stable_chat_snapshot(chat))
        raw="成功进入候选人聊天：示例甲\n沟通职位: 示例岗位"
        self.assertEqual(stable_chat_snapshot(marker+"\n"+raw),raw)

    def test_intake_actual_chat_change_still_stops(self):
        from direct import stable_chat_snapshot
        title=PROFILE["platform_job"]
        chat=("成功进入候选人聊天：示例甲\n附件简历消息：未发现（仅当前已加载消息）\n"
              "人才摘要：\n姓名: 示例甲\n活跃状态: 今日活跃\n沟通职位: "+title+
              "\n当前已加载聊天消息：\n[you] 09:00 合成招呼\n[candidate] 09:01 有意向")
        obs={"fit":"suitable","basis":"合成技能","attachment":"none-visible","request_state":"not-found"}
        self.assertEqual(stable_chat_snapshot(chat),stable_chat_snapshot(chat.replace("今日活跃","刚刚活跃")))
        for changed in (chat+"\n[candidate] 09:02 合成新回复",
                        chat.replace("未发现","已收到"),
                        chat+"\n[candidate] 09:02 对方想发送附件简历给您，您是否同意 · 拒绝",
                        chat.replace("有意向","拒绝"),
                        chat+"\n活跃状态: 刚刚活跃",
                        chat.replace("今日活跃","未知状态"),
                        chat.replace("姓名: 示例甲","姓名: 示例乙")):
            with self.subTest(changed=changed):
                cli=FakeCLI(self.root,[(0,changed)])
                result=intake_step(cli,self.profiles,self.ledger,self.log,"示例岗位","示例甲",obs,chat)
                self.assertEqual(result["next"],"review")
                self.assertEqual(cli.calls,[("read","chat","示例甲","--strict")])
                self.assertFalse(self.log.exists())

    def test_actual_reply_evidence_not_click_message(self):
        chat="成功进入候选人聊天：示例甲\n沟通职位: 示例岗位\n[you] 21:46 合成问候"
        self.assertTrue(actual_greet_proof(chat,"示例甲","示例岗位","21:46","合成问候"))
        self.assertFalse(actual_greet_proof(chat,"示例甲","不同岗位","21:46","合成问候"))
        self.assertFalse(actual_intake_proof(chat,chat,"request"))
        self.assertTrue(actual_intake_proof(chat,chat+"\n[system] 21:50 简历请求已发送","request"))
        self.assertTrue(actual_intake_proof(chat,chat+"\n[candidate] 21:50 示例.pdf · 点击预览附件简历","agree"))
        self.assertFalse(actual_intake_proof(chat,chat+"\n[candidate] 21:50 对方想发送附件简历给您，您是否同意 · 拒绝","agree"))

if __name__=="__main__":unittest.main()
