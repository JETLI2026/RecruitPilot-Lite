// Extend the audited CLI only for native unread or an explicitly bound task.
import { createHash } from 'node:crypto';
import { readFileSync } from 'node:fs';
import { registerHooks } from 'node:module';
import { pathToFileURL } from 'node:url';

function replaceOnce(source, before, after) {
  if (source.split(before).length !== 2) {
    throw new Error('隔离 CLI 原生未读入口与审核版本不符，停止。');
  }
  return source.replace(before, () => after);
}

const entry = process.argv[1];
const nativeList = process.argv[2] === 'list' && process.argv.slice(3).includes('--native-unread');
const bound = process.env.RP216_TASK && ['chat', 'action', 'send'].includes(process.argv[2]);
if (nativeList || bound) {
  if (process.env.BOSS_RUN_REQUIRE_HEADED !== '1' || process.env.BOSS_RUN_NO_RISKSCAN !== '0') {
    throw new Error('承接仅支持有头、风控检查开启的 CLI。');
  }
  if (!entry || !/[\\/]boss-cli-fork[\\/]dist[\\/]cli[\\/]index\.js$/.test(entry)) {
    throw new Error('原生未读须使用审核过的隔离 CLI，停止。');
  }
  const cli = pathToFileURL(entry);
  const modules = new Map();

  function extend(relative, digest, modify) {
    const url = new URL(relative, cli);
    const raw = readFileSync(url);
    if (createHash('sha256').update(raw).digest('hex') !== digest) {
      throw new Error('隔离 CLI 原生未读模块校验失败，停止。');
    }
    modules.set(url.href, modify(raw.toString('utf8').replaceAll('\r\n', '\n')));
  }

  extend('./cliRouter.js', '94e31775508b3f655a6b1701a95930ed620dd1546f33c4010f2ee5ee849648ba', source => {
    let updated = replaceOnce(source,
      "new Set(['unread', 'all'])", "new Set(['unread', 'all', 'native-unread'])");
    updated = replaceOnce(updated, "        if (flags.has('unread')) {\n            return implListUnreadCandidates(listOpts);",
      "        if (flags.has('native-unread')) {\n" +
      "            if (!hasLimit || hasAll || flags.has('unread') || Object.hasOwn(opts, 'tab')) {\n" +
      "                die('❌ 原生未读仅支持 list --native-unread --limit N。');\n" +
      "            }\n" +
      "            return implListUnreadCandidates({ ...listOpts, nativeUnread: true });\n" +
      "        }\n" +
      "        if (flags.has('unread')) {\n            return implListUnreadCandidates(listOpts);");
    return updated;
  });

  extend('../toolset/list.js', '4fab5d74dc708b5832492afba417bfb1555a5947c63d15657192847e1becaa8e', source => {
    const implementation = JSON.stringify(new URL('./cli-native-unread.mjs', import.meta.url).href);
    let updated = replaceOnce(source, '    if (mode.kind === \'window\' && !opts.tab) {',
      '    if (opts.nativeUnread) {\n' +
      '        header = "原生未读：共 " + visible.length + " 人（" + collected.stopReason + "）。";\n' +
      '    } else if (mode.kind === \'window\' && !opts.tab) {');
    updated = replaceOnce(updated, '            it.message ? `消息:${it.message}` : \'\',',
      '            opts.nativeUnread && it.jobProven ? \'岗位证据:已核\' : \'\',\n' +
      '            it.message ? `消息:${it.message}` : \'\',');
    updated = replaceOnce(updated, 'export async function runGetCandidateList(opts = {}) {\n    const mode = opts.mode ?? { kind: \'window\' };',
      'export async function runGetCandidateList(opts = {}) {\n' +
      '    const mode = opts.mode ?? { kind: \'window\' };\n' +
      '    if (opts.nativeUnread) {\n' +
      '        return withBossSessionPage(async page => {\n' +
      '            assertNoPageRisk(page);\n' +
      '            await ensurePage(page, { name: \'沟通列表页\', targetUrl: BOSS_CHAT_INDEX_URL, matches: isBossChatIndexUrl });\n' +
      '            const target = { base: process.env.RP216_LIST_JOB, city: process.env.RP216_LIST_CITY, batches: !!process.env.RP216_RESULT, all: process.env.RP216_ALL === "1" };\n' +
      '            const collected = await collectNativeUnread(page, mode.limit, assertNoPageRisk, sleepRandom, target);\n' +
      '            return formatIntake(collected, opts, formatCandidateListOutput);\n' +
      '        }, { retryOnContextDestroyed: false });\n' +
      '    }');
    return 'import { collectNativeUnread, formatIntake } from ' + implementation + ';\n' + updated;
  });

  if (bound) {
    const helper = JSON.stringify(new URL('./cli-inbox-thread.mjs', import.meta.url).href);
    const imports = 'import { readBoundChat, checkCurrent, guardSource } from ' + helper + ';\n' +
      "import { assertNoPageRisk } from '../common/boss_session_page.js';\n";
    if (process.argv[2] === 'chat' && (process.argv.length !== 5 || process.argv[4] !== '--strict')) {
      throw new Error('承接会话禁止按序号打开。');
    }
    extend('../toolset/chat.js', '0c82e08cf1af25312c2c0d69e52753d76a9cbac2b3d669865ff43199f29da32a', source =>
      "import { ensurePage as ensureIntakePage } from '../common/ensure_page.js';\n" +
      imports + replaceOnce(source, 'export async function runOpenCandidateChat(page, candidateName, exact = true) {',
        'export async function runOpenCandidateChat(page, candidateName, exact = true) {\n' +
        '    if (!isBossChatIndexUrl(page.url()) && process.env.RP216_CURRENT_ONLY !== "1") {\n' +
        '        assertNoPageRisk(page);\n' +
        '        await ensureIntakePage(page, {name: "沟通列表页", targetUrl: "https://www.zhipin.com/web/chat/index", matches: isBossChatIndexUrl});\n' +
        '    }\n' +
        '    return readBoundChat(page, candidateName, exact, renderOpenedCandidateChat, assertNoPageRisk, sleepRandom, async (current, name, job) => {\n' +
        '        const { messages, hasFriendResumeAttachment } = await scrapeCurrentChatMessages(current);\n' +
        '        return [`成功进入候选人聊天：${name}`, `姓名: ${name}`, `沟通职位: ${job}`,\n' +
        '            `附件简历消息：${hasFriendResumeAttachment ? "已收到" : "未发现"}（仅当前已加载消息）`, "当前已加载聊天消息：",\n' +
        '            ...messages.map(m => `${chatRoleTag(m.from)} ${m.time ? m.time + " " : ""}${m.text}`.trimEnd())].join("\\n");\n' +
        '    });\n' +
        '}\nasync function originalNameSearch(page, candidateName, exact) {'));
    extend('../toolset/index.js', '513e765c90074d1a4d5ced88f00221131416b953969e34d01882aae0f720bb04', source =>
      source.replace('runOpenCandidateChat(page, candidateName, exact));',
        'runOpenCandidateChat(page, candidateName, exact), { retryOnContextDestroyed: false });')
        .replace('runChatActionOnCurrentConversation(page, params));',
          'runChatActionOnCurrentConversation(page, params), { retryOnContextDestroyed: false });'));
    extend('../toolset/send.js', '88a59086ce08c62d23321440004d962c2b821c0f6a64ee8efe5b86e184be7391', source => {
      let updated = replaceOnce(source, '        });\n    }\n    catch (e)', '        }, { retryOnContextDestroyed: false });\n    }\n    catch (e)');
      for (const marker of ["const input = await page.$", 'await typeTextWithRandomKeyDelay(', "await page.keyboard.press('Enter');"]) {
        updated = replaceOnce(updated, marker, 'await checkCurrent(page, assertNoPageRisk);\n            ' + marker);
      }
      return imports + updated;
    });
    extend('../toolset/action.js', 'a61f37e85292466cf7558a1d69d68eb8c04487bc4f8af43ad11c4d444a9575e2', source => {
      const start = source.indexOf('export async function runRequestAttachmentResume(');
      const end = source.indexOf('async function updateCandidateRemark(', start);
      if (start < 0 || end < 0) throw new Error('无法核对求简历入口。');
      let request = source.slice(start, end);
      for (const click of ['host.click();', 'primary.click();']) {
        request = replaceOnce(request, click, '${guardSource()}\n      ' + click);
      }
      let updated = source.slice(0, start) + request + source.slice(end);
      updated = replaceOnce(updated, 'const result = (await page.evaluate((w) => {',
        'await checkCurrent(page, assertNoPageRisk);\n    const result = (await page.evaluate(String.raw`((w) => {');
      updated = replaceOnce(updated, '    }, which));', '    })(${JSON.stringify(which)})`));');
      updated = replaceOnce(updated, '                btn.click();', '                ${guardSource()}\n                btn.click();');
      return imports + replaceOnce(updated, "await ensureInCandidateChat(page, '求简历');",
        "await checkCurrent(page, assertNoPageRisk);\n    await ensureInCandidateChat(page, '求简历');");
    });
  }

  registerHooks({
    load(url, context, next) {
      const source = modules.get(url);
      return source === undefined ? next(url, context) : { format: 'module', source, shortCircuit: true };
    },
  });
}
