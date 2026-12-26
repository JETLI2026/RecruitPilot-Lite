// Only the exact reviewed 0.8.13 module, loaded inside the existing protected CLI.
import { createHash } from "node:crypto";
import { readFileSync } from "node:fs";
import { registerHooks } from "node:module";
import { pathToFileURL } from "node:url";

export async function selectExactRecommendJob(frame, wanted, readCurrent, waitSelected) {
  const target = wanted.trim();
  if (!target || await readCurrent(frame) === target) return target || await readCurrent(frame);

  // Inspect only the job selector, never candidate cards or network traffic.
  async function state() {
    return frame.evaluate((wanted) => {
      const visible = el => {
        if (!(el instanceof HTMLElement)) return false;
        const r = el.getBoundingClientRect(), st = getComputedStyle(el);
        return r.width > 0 && r.height > 0 && st.display !== "none" && st.visibility !== "hidden";
      };
      const norm = x => (x ?? "").replace(/\s+/g, " ").trim();
      const hosts = Array.from(document.querySelectorAll(".job-selecter-wrap .ui-dropmenu-label")).filter(visible);
      const menus = Array.from(document.querySelectorAll(".job-selecter-options")).filter(visible);
      const menu = menus.length === 1 ? menus[0] : null;
      const rows = menu ? Array.from(menu.querySelectorAll(".job-list .job-item")).filter(visible) : [];
      const labels = rows.map(el => norm(el.querySelector(".label")?.textContent || el.textContent));
      const search = menu?.querySelector(".top-chat-search .chat-job-search");
      return { hosts: hosts.length, menus: menus.length, rows: labels.length, exact: labels.filter(l => l === wanted).length, search: search instanceof HTMLInputElement && visible(search), searchValue: search instanceof HTMLInputElement ? search.value : "", labels };
    }, target);
  }
  // Use the same card identity component as the audited VIY reader. The
  // selected label can change before its asynchronous replacement list arrives.
  async function listState() {
    return frame.evaluate(() => {
      const cards=Array.from(document.querySelectorAll(".candidate-card-wrap:not(.anonymous-geek-guide-card)"));
      const ids=cards.map(card=>{
        const root=card.__vue__;
        const owners=[root,...(root?.$children??[])].filter(c=>c?.$options?.name==="RecommendCandidateCard" && c.$el===card);
        return owners.length===1?owners[0]?.$props?.geekInfo?.encryptGeekId??"":"";
      });
      const view=document.querySelector(".list-wrap.card-list-wrap")?.__vue__?.$props;
      const norm=x=>(x??"").replace(/\s+/g," ").trim();
      const job=norm(document.querySelector(".job-selecter-wrap .ui-dropmenu-label")?.textContent);
      return {job,ids,ready:!!view && view.loading!==true && view.error!==true && ids.every(Boolean) && new Set(ids).size===ids.length && (ids.length>0 || view.finished===true)};
    });
  }
  const oldList=await listState();
  if(!oldList.ready) throw new Error("当前推荐名单尚未稳定，未执行选岗");
  let before = await state();
  console.error("Lite选岗-初始 " + JSON.stringify(before));
  if (before.hosts !== 1 || before.menus > 1) throw new Error("推荐岗位入口不唯一");
  if (!before.menus) {
    const opened = await frame.evaluate(() => {
      const all = Array.from(document.querySelectorAll(".job-selecter-wrap .ui-dropmenu-label")).filter(el => el instanceof HTMLElement && el.getBoundingClientRect().width > 0 && el.getBoundingClientRect().height > 0);
      if (all.length !== 1) return false;
      all[0].click();
      return true;
    });
    if (!opened) throw new Error("推荐岗位入口未打开");
  }
  await frame.waitForFunction(() => Array.from(document.querySelectorAll(".job-selecter-options")).some(el => el instanceof HTMLElement && el.getBoundingClientRect().width > 0 && el.getBoundingClientRect().height > 0 && getComputedStyle(el).visibility !== "hidden"), {timeout:8000,polling:100});
  let opened = await state();
  console.error("Lite选岗-展开 " + JSON.stringify(opened));
  if (opened.menus !== 1) throw new Error("推荐岗位下拉未唯一展开");
  // A prior search may remain active. Clear only that input, not recommendation filters.
  if (opened.exact !== 1 && opened.search && opened.searchValue) {
    const reset = await frame.evaluate(() => {
      const menu = Array.from(document.querySelectorAll(".job-selecter-options")).filter(el => el instanceof HTMLElement && el.getBoundingClientRect().width > 0 && el.getBoundingClientRect().height > 0);
      if (menu.length !== 1) return false;
      const input = menu[0].querySelector(".top-chat-search .chat-job-search");
      if (!(input instanceof HTMLInputElement)) return false;
      input.value = "";
      input.dispatchEvent(new Event("input", {bubbles:true}));
      input.dispatchEvent(new Event("change", {bubbles:true}));
      return true;
    });
    if (!reset) throw new Error("推荐岗位搜索输入未确认");
  }
  // If options are initially loading, wait for the exact full label; do not guess.
  try {
    await frame.waitForFunction(wanted => {
      const norm = x => (x ?? "").replace(/\s+/g, " ").trim();
      const menus = Array.from(document.querySelectorAll(".job-selecter-options")).filter(el => el instanceof HTMLElement && el.getBoundingClientRect().width > 0 && el.getBoundingClientRect().height > 0);
      if (menus.length !== 1) return false;
      const rows = Array.from(menus[0].querySelectorAll(".job-list .job-item")).filter(el => el instanceof HTMLElement && el.getBoundingClientRect().width > 0 && el.getBoundingClientRect().height > 0);
      return rows.filter(el => norm(el.querySelector(".label")?.textContent || el.textContent) === wanted).length === 1;
    }, {timeout:8000,polling:100}, target);
  } catch (err) {
    console.error("Lite选岗-等待结果 " + JSON.stringify(await state()));
    throw new Error("推荐岗位完整标签未在已展开列表中唯一出现", {cause:err});
  }
  const clicked = await frame.evaluate(wanted => {
    const norm = x => (x ?? "").replace(/\s+/g, " ").trim();
    const menus = Array.from(document.querySelectorAll(".job-selecter-options")).filter(el => el instanceof HTMLElement && el.getBoundingClientRect().width > 0 && el.getBoundingClientRect().height > 0);
    if(menus.length !== 1) return false;
    const exact = Array.from(menus[0].querySelectorAll(".job-list .job-item")).filter(el => el instanceof HTMLElement && el.getBoundingClientRect().width > 0 && el.getBoundingClientRect().height > 0 && norm(el.querySelector(".label")?.textContent || el.textContent) === wanted);
    if(exact.length !== 1) return false;
    exact[0].click();
    return true;
  }, target);
  if (!clicked) throw new Error("推荐岗位完整标签选择失败");
  await waitSelected(frame,target);
  const oldKey=JSON.stringify(oldList.ids);
  const deadline=Date.now()+12000;
  let last="", stable=0;
  while(Date.now()<deadline){
    const newList=await listState();
    const key=JSON.stringify(newList.ids);
    if(newList.job===target && newList.ready && key!==oldKey){
      stable=last===key?stable+1:1;
      last=key;
      if(stable>=2){
        console.error("Lite选岗-新名单已更新 "+JSON.stringify({before:oldList.ids.length,after:newList.ids.length}));
        return target;
      }
    }else{last="";stable=0;}
    await new Promise(resolve=>setTimeout(resolve,350));
  }
  throw new Error("目标岗位标签已切换，但新推荐名单未确认更新；不使用旧名单");
}

const entry=process.argv[1];
if (process.argv[2]==="recommend" && process.argv.length>3 && process.env.RP_LITE_EXACT_RECOMMEND==="1") {
  if(process.env.BOSS_BROWSER_HEADLESS!=="false" || process.env.BOSS_RUN_NO_RISKSCAN!=="0" || process.env.BOSS_RUN_REQUIRE_HEADED!=="1")
    throw new Error("推荐选岗仅限受保护有头 CLI");
  if(!entry || !/[\\/]boss-cli-fork[\\/]dist[\\/]cli[\\/]index\.js$/.test(entry)) throw new Error("推荐CLI入口未核实");
  const url=new URL("../toolset/recommend.js",pathToFileURL(entry));
  const raw=readFileSync(url);
  if(createHash("sha256").update(raw).digest("hex")!=="6d6cae0487a374662ae51163a6d9e0e79de9df63db170cffe9ee4969bafd3b9d")
    throw new Error("推荐模块不是已核对的0.8.13版本");
  const source=raw.toString("utf8").replaceAll("\r\n","\n");
  const start=source.indexOf("export async function selectRecommendJob(frame, keyword) {");
  const end=source.indexOf("export async function ensureInRecommendPage(page) {",start);
  if(start<0 || end<0) throw new Error("推荐选岗代码入口未核对");
  const updated="import { selectExactRecommendJob } from "+JSON.stringify(import.meta.url)+";\n"+source.slice(0,start)+
    "export async function selectRecommendJob(frame, keyword) {\n    return selectExactRecommendJob(frame, keyword, readCurrentRecommendJobLabel, waitForRecommendJobSelected);\n}\n"+source.slice(end);
  registerHooks({load(urlString,context,next){return urlString===url.href?{format:"module",source:updated,shortCircuit:true}:next(urlString,context);}});
}
