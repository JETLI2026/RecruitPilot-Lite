// Reuse the exact VIY 0.8.13 current-chat wait and renderer inside the protected CLI.
// No new browser connection, selectors, clicks, navigation, or changes to vendor guards.
import { createHash } from "node:crypto";
import { readFileSync } from "node:fs";
import { registerHooks } from "node:module";
import { pathToFileURL } from "node:url";

export async function readAlreadyOpened(page, name, exact, isChatUrl, waitOpened, renderOpened) {
  if (!exact || !name || !isChatUrl(page.url())) throw new Error("同页读取仅允许已打开的指定候选人会话");
  // VIY validates selected row, candidate detail and loaded message list.
  // If the user switched the page, fail closed; never search or click another conversation.
  await waitOpened(page, name);
  const result = await renderOpened(page, name);
  return result;
}

export function patchCurrentChat(source, loaderUrl) {
  const anchor = "export async function runOpenCandidateChat(page, candidateName, exact = true) {";
  if (source.split(anchor).length !== 2) throw new Error("聊天模块入口未核对");
  return "import { readAlreadyOpened } from "+JSON.stringify(loaderUrl)+";\n"+source.replace(anchor, anchor+
    "\n    if (process.env.RP_LITE_CURRENT_CHAT === '1') {"+
    "\n        const result = await readAlreadyOpened(page, candidateName.trim(), exact, isBossChatIndexUrl, waitForOpenedCandidateChat, renderOpenedCandidateChat);"+
    "\n        console.error('[Lite] 当前会话同页读取（未重复点击名单）');"+
    "\n        return result;\n    }");
}

if (process.env.RP_LITE_CURRENT_CHAT === "1") {
  // NODE_OPTIONS can be inherited by node helper subprocesses. Activate only
  // for the intended chat command; other commands should be unchanged.
  if (process.argv[2] === "chat") {
    if (process.env.BOSS_BROWSER_HEADLESS !== "false" || process.env.BOSS_RUN_NO_RISKSCAN !== "0" ||
        process.env.BOSS_RUN_REQUIRE_HEADED !== "1") throw new Error("同页读取仅限受保护有头 CLI");
    const entry=process.argv[1];
    if (!entry || !/[\\/]boss-cli-fork[\\/]dist[\\/]cli[\\/]index\.js$/.test(entry)) throw new Error("聊天 CLI 入口未核实");
    const url=new URL("../toolset/chat.js",pathToFileURL(entry));
    const raw=readFileSync(url);
    if (createHash("sha256").update(raw).digest("hex") !== "0c82e08cf1af25312c2c0d69e52753d76a9cbac2b3d669865ff43199f29da32a") throw new Error("聊天模块不是已核对的0.8.13版本");
    const updated=patchCurrentChat(raw.toString("utf8"),import.meta.url);
    registerHooks({load(urlString,context,next){return urlString===url.href?{format:"module",source:updated,shortCircuit:true}:next(urlString,context);}});
  }
}
