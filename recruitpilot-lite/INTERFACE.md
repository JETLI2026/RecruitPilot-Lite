# Lite 0.3.12 接口

VIY @viyzhu/boss-cli-fork 0.8.13；使用现有 preflight-card、throttle、boss-exec 和 action-receipt/ledger-actions，复用账号保护及唯一正式台账。按岗原生未读使用原已审核的 RP216 inbox-headed CLI 扩展（不是旧承接业务流程）。不直接连浏览器，不修改旧技能、CLI 或用户配置。

## 启动
- lite.py init <候选隔离目录>，复制已确认单岗画像和当下正式台账，检查原回执无待核、账号独占。
- direct.py 通用参数：--protected-root、--workspace、--profiles、--ledger、--journal、--bash、--authorized-pilot。
- direct.py recommend --job <内岗>：保存 stdout JSON。当前岗位不一致才通过受保护CLI扩展按完整标签选择，招呼入口不会再次切换。
- direct.py search --job <内岗> --keyword <岗位技能词> [--city <城市>] [--degree <必要学历>] [--exp <必要经验>] [--major <相关专业>] [--all-positions]：只读人才库，原生设置条件及匹配结果；打码身份不进入实名记账和推荐 greet。
- direct.py greet --job <内岗> --pool <推荐JSON> --decisions <判断JSON> --max <本轮授权数>：当前同一目标卡片状态变化为已打招呼才结账。
- direct.py unread --limit 100：全岗有界清点，已联系者用明确台账角色映射；部分覆盖不报清零。
- direct.py unread --job <内岗> --limit 40：调用原生按岗筛选，返回 scope JSON 路径。
- direct.py chat --job <内岗> --name <姓名> [--scope <scope JSON>]：当前岗位和会话绑定。首次来聊且多个城市同基础名时必须使用本轮真实 scope。
- direct.py intake --job <内岗> --name <姓名> --chat <日志或当前工作区chat输出JSON> --observation <判断JSON> [--scope <scope>]：同一会话内求简历、常用语、同意附件；新可预览附件行才记收件。
- direct.py archive --job <内岗> --name <姓名> --source <下载文件> --archive-dir <项目简历或简历归档目录> --has-verified-file：仅真实下载文件，校验文件、复制或复用实际文件，原台账推进到简历已入库并记路径。若已有另一份不同的真实文件，停止而不覆盖。保留旧路径备注及面试等其他字段。
- python -B -m unittest discover -s tests -q：轻量离线回归。

## 维护
常规不更换 VIY 版本；升级先核对接口、保护和真实操作。若现有保护不可用或账号受限则停止，不绕过。
0.3.1 已真机确认单人招呼及原台账。0.3.2 修复同基础名岗位、连续招呼和同意附件、正式本地归档；区分真实测试与合成结果，不把模拟通过作为同事发布凭证。
\n0.3.3 仅修复真实 select:list 且无 binding 被错误解释成0条未读；原生CLI只读再试一次，若仍未绑定明确失败，不打开错岗会话。平台非零退出/验证不重试。其他已通过逻辑不改。\n

0.3.4：识别真实空态“暂无牛人”；切岗窗口等待0/2容器的临时状态，仍未确认则部分；空结果必须有岗位绑定及完整尾部证据。本包读取器优先，原保护根仍负责锁、风控与正式记录。

人才库的岗位下拉只显示基础名称，可能存在跨城同名。唯一基础名可直接选岗；已确认画像出现同名则自动按城市、不限职位寻源，仅供该画像初筛，不把它当成平台岗位绑定；若 CLI 提示同名不唯一，可显式 --all-positions 另行按城市搜索。

0.3.6 直接使用可见下拉的完整标签，已真机证实跨城市同基础名切岗正常，保持现有保护根。

0.3.7：仅补已有画像常用语为空、候选人主动来聊且无我方消息的场景，使用BOSS默认求简历句，不修改已确认画像，不重复触达。新消息和附件优先，已收不求。其他选岗、保护及归档入口延续0.3.6。

切岗后等实际推荐卡片标识更新且列表就绪，再将结果交给AI，避免岗位标签已切、仍读到上岗候选人。选岗只执行一次，不强制刷新、不复选；未确认新名单即停止。0.3.7本机已验证切岗后实际名单更新、一次合适招呼、一次新人首句、一次同意附件均成功，无待核。未进行同事机独立验收；实际收到附件尚待下载归档。

0.3.9：按岗 unread→chat/intake→下一岗。返回先前岗位时，按最近原生未读回执通过受保护入口恢复目标岗一次，之后沿用姓名定位；已从未读变已读的目标保留原 scope。若人工切岗或定位失败，重新读取目标岗后处理，不使用历史序号或扩大扫描。CLI错误保留退出码及日志。

0.3.10：decisions 中的 rating 为整数 1–3；已确认招呼的星级与 basis 随原有回执及动作日志保存，旧名单缺 rating 留空/待评级，绝不默认2星。每轮按 SKILL.md 输出业务反馈，不新增浏览器动作。

0.3.11：python -B recruitpilot-lite/scripts/report.py --workspace <相同工作区> [--date YYYY-MM-DD] [--closed] [--note <已核实待办>]。只读 actions.json、ledger.csv、profiles.json，并原子更新 reports/YYYY-MM-DD.html。历史日期的动作按该日期筛选，简历路径存量仍是当前台账状态，非历史快照。

0.3.12：intake 发现真实附件直接本地补账；archive --has-verified-file 支持真实文件漏建行。已确认实际重名时 intake/archive 加 --ledger-name 原称呼（已核实背景），--name 保持原平台称呼，只用于本地补账/归档。

0.3.13：`resume_source.py --workspace <已初始化工作区> show` 查看；`configure --mode workbuddy-mail|local-files --directory <现有绝对目录>` 保存；`configure --mode later` 暂缓；`list` 仅读所选目录的简历文件名。不存邮箱凭据，不直接连接邮箱，不根据文件名自动猜人岗，仍使用 archive 已验证文件入库。onboard 输出 resume_source；归档两份台账使用“简历已入库”，保留高阶状态。
