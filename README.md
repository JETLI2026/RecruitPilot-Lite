# RecruitPilot Lite 0.3.8

招聘前端轻量智能体：岗位画像、推荐寻源、主动招呼、未读承接、索取及接收简历、归档台账。人才库只读初筛；不含约面、Moka 对接。须遵守招聘平台规则并在本人授权账号范围使用。

**首次使用：下载完整目录或 ZIP，解压后告诉 AI「开始使用招聘智能体」。让 AI 读取根目录 SKILL.md。** 不要只下载内部子目录。

Windows：Start-RecruitPilot.ps1 检测依赖；缺组件获得授权后加 -InstallMissing；新用户确认无旧账后加 -Mode new -ConfirmNewAccount，自动通过受保护有头入口打开登录页。完成登录后加 -Stage continue，读取开放岗位、梳理画像。已有用户按《首次使用与旧版升级指南.md》无损接续，不重置旧账。

依赖：Python 3.10+、Git Bash、Node.js 24、@viyzhu/boss-cli-fork 0.8.13。CLI 是第三方工具，并非 BOSS 官方 API。遇验证、异常、权益提示停止；不得并行操作同一账号。新用户和旧用户初始化方式不同，已有数据必须保留。

0.3.8 仅完善首次安装和启动；正常招呼、承接、选岗、归档逻辑保持 0.3.7。测试范围见验收记录。依赖升级不可自动替换不兼容的既有版本。首次完整独立 Windows 环境待实际使用者验收。

来源与协议见 THIRD_PARTY_NOTICES.md、LICENSE。
