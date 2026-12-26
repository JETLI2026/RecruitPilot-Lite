---
name: recruitpilot-lite
description: 招聘智能体首次安装、升级、岗位画像、寻源、主动招呼、未读承接、求简历、附件归档台账；用户说开始招聘时使用。复用受保护的 VIY CLI。
version: 0.3.8
---

# RecruitPilot Lite


## 首次使用必走启动入口（0.3.8）
**用户说“开始使用招聘智能体 / 安装 / 升级 / 开始招聘”，必须先判断是否已初始化。** 安装整个包，不能只复制内部 `recruitpilot-lite` 子目录。Windows 先执行根目录 `Start-RecruitPilot.ps1`；它检测 Python、Git Bash、Node 24 和固定的 VIY CLI 0.8.13。缺失时一次性列出，获得用户安装授权后直接执行 `Start-RecruitPilot.ps1 -InstallMissing`，自动通过 winget 和 npm 补齐缺失组件。已有不兼容版本不覆盖、不自动升级；按真实错误处理。若执行权限、网络或管理员授权阻塞，说明具体问题，不绕过。已有兼容环境直接复用。

- 新用户：确认账号从未使用旧版、无旧账及待核、已核对屏蔽名单。一旦用户确认，运行 `Start-RecruitPilot.ps1 -Mode new -ConfirmNewAccount`（缺组件且已获授权时同加 `-InstallMissing`）。它初始化独立工作区并通过原有受保护有头 CLI 打开登录页。返回 `awaiting-login` 后请 HR 完成人工登录/验证；不轮询、不替用户解决安全挑战；当 HR 回复已登录，执行 `Start-RecruitPilot.ps1 -Mode new -ConfirmNewAccount -Stage continue`，只读获取实际职位列表。若已经初始化而未完成，按 `resume-onboarding` 提示继续，绝不重复初始化。
- 旧用户：先按《首次使用与旧版升级指南》承接旧画像及正式台账、回执、唯一保护根；不重装或初始化空账。运行 `Start-RecruitPilot.ps1 -Mode existing -ProtectedRoot "<原保护根>" -Workspace "<已迁移工作区>"`。已有确认画像返回 ready，直接正常工作；没有时通过受保护入口获取职位。若明确需要重新登录，经 HR 确认用同样参数加 `-Stage login`，人工完成后加 `-Stage continue`。
- 返回 needs-profile / positions-ready：先列出实际开放岗位，主动问“今天要招哪个岗位？”读 HR 已有 JD 和确切岗位标签（职位管理标题不等于推荐页完整标签）。根据真实岗位职责及已有资料生成一份画像草稿，对尚未确认的岗位只问关键缺口；展示并请 HR 确认，再调用 recruitpilot-lite/scripts/profiles.py draft/confirm/show。优先使用 BOSS 直聘里本人已经配置好的求简历常用语（由 HR 提供/确认实际原文），不另建话术库；主动招呼使用平台按钮。无常用语可明确留空，沿用已有新人首句规则。新画像确认后先做目标岗位只读验收，然后按已授权范围工作。缺画像不能静默跳过或擅自筛选。
- 日常：已通过首次启动且目标岗位画像已确认，不再运行依赖安装、登录或画像访谈；只在实际缺项时回到对应步骤。单账号只允许一个执行者。


## 执行原则
- 仅在 HR 本轮授权范围内执行，同一账号仅允许一个执行者。复用现有有头 CLI、账号锁、风控、节流、动作回执与台账。遇平台验证、限制、付费提示或结果不明即停止相关动作，不重发，不做裸 CDP，不点“不合适”。
- 仅使用与本岗职责直接相关的客观专业能力和经历判断；不因年龄、性别等无关个人因素筛选。缺画像或关键事实提醒 HR。
- 只加载本岗画像、当前推荐池和未读；不扫已读历史，不切换已经正确选择的推荐岗位。正常输出处理数、成功数、待核数、覆盖范围、耗时。原版本不覆盖。

## 画像（新岗或变化时）
读已有画像及 JD，核对岗位经营目的、职责结果、命脉技能与证据、加分项、可培养能力、工作地点与薪酬、平台完整职位及常用语。对真实缺口提问，不重复问已确认口径。使用 recruitpilot-lite/scripts/profiles.py draft 保存草稿、confirm 经 HR 确认生效、show 读取；原画像保留，禁止用未确认草稿自动触达。

## 执行步骤
1. 承接：优先从未读开始；direct.py unread 读取有界名单并映射已联系人的明确内岗。多个城市共用基础岗位名、台账不能确认时，执行 unread --job <内部岗位>，复用原来已审核的按岗原生 CLI，返回 scope 文件。用 chat --job <内岗> --name <姓名> [--scope <本轮scope>] 打开实际未读会话，不猜岗位。缺画像交 HR。未证实到底不报清零。返回 select:list 且未绑定岗位时，同一受保护只读入口仅重试一次；仍未确认即停止该岗，不把0当清零。风控/验证/非零返回码不重试。
2. 依据当前会话和本岗专业画像决定是否继续。合适且未要简历的，候选人主动来聊且现有会话无我方消息、原台账无此前联系时，先使用已确认常用语；为空时仅该场景使用已核实的BOSS默认句“方便发一份你的简历过来吗？”。确认发出，再读同一会话；已有简历或待同意附件优先处理，不再求简历。其他情况优先点求简历。intake --job <内岗> --name <姓名> --chat <真实日志或本轮chat输出JSON> --observation <判断JSON> [--scope <本轮scope>] 优先点求简历；只有明确按钮不可用且未发送才用已确认常用语，随后再核对按钮。明确已要、已收到、已拒绝不重复。候选人主动发附件则同意，原会话新增可预览附件证据后才记已收。已有附件直接转归档。
3. 主动寻源：recommend --job <内岗> 获取当前实际推荐页；当前岗位正确时不切换；不匹配时使用受保护 CLI 的精确选岗扩展，展开已有岗位列表并选择唯一完整标签（含城市），不搜索岗位词、不复选。保留 HR 已设置的推荐筛选，不主动重置；切岗后若平台改变筛选，请 HR 确认，不猜。只根据画像与客观专业经历判断当前卡片，decisions JSON 每人包含 name、decision、basis（建议招呼用 greet）。greet --job <内岗> --pool <上述JSON> --decisions <判断JSON> --max <授权数>，连续逐人执行。每人以当前同一目标卡片由可打招呼变为已打招呼的真实回包结账，再继续下一人；不逐个跳沟通页、不反复切岗。若未取得状态转变，不继续；核实原动作后再续。
4. 人才库寻源（按需）：search --job <内岗> --keyword <岗位技能词> [--city <城市>] [--degree <岗位必要学历>] [--exp <岗位必要经验>] [--major <相关专业>] [--all-positions]。复用 VIY 原生搜索和本轮条件，不重复搜索、不影响推荐招呼规则。按输出序号和岗位专业证据形成供 HR 参考的初筛名单；不按年龄、性别等无关属性筛选。人才库姓名打码、触达可能消耗权益，因此本版只做寻源初筛；HR 在平台确认真实身份和权益后联系，禁止把搜索名单传给推荐 greet 或把打码姓名写入实名台账。
5. 收到实际简历后，由已授权的邮箱或本地下载方式取得文件。校验真实姓名、岗位及来源，archive --job <内岗> --name <姓名> --source <本地文件> --archive-dir <项目现有简历目录> --has-verified-file，复用原台账原子写入，记录真实文件路径和已入库。腾讯上传仅在已有授权配置时复用原适配器，不把它作为同事必需项。不自动约面，不接 Moka。

## 工具
所有 direct.py 命令的通用参数：--protected-root <现有保护技能根> --workspace <已核对隔离工作区> --profiles <画像JSON> --ledger <隔离台账CSV> --journal <隔离动作JSON> --bash <Git Bash> --authorized-pilot。工作区先 lite.py init 创建，复制当前真实台账和确认画像，不修改原技能；本次真实动作经共享回执同步至原台账。使用 recruitpilot-lite/scripts/direct.py --help 查看具体命令。
observation JSON 仅记录本次实际判断：fit（suitable/not-suitable/review）、basis、attachment（received/pending/none-visible/unknown）、request_state（requested/declined/not-found/unknown）、button（unavailable-confirmed-not-sent 或现状）、resume_text_already_sent。未核实不得编造。
本版仍依赖既有底层保护和原生未读 CLI 扩展，不调用旧招呼/承接业务脚本；同事机安装及连续流程未完成全部真机验收前，不作为正式替换版。

人才库的岗位下拉只显示基础名称，可能存在跨城同名。唯一基础名可直接选岗；已确认画像出现同名则自动按城市、不限职位寻源，仅供该画像初筛，不把它当成平台岗位绑定；若 CLI 提示同名不唯一，可显式 --all-positions 另行按城市搜索。

推荐入口只修改经SHA校验的VIY 0.8.13选岗函数，运行在原CLI进程内；所有账号锁、回执、风险检查保持原入口。
