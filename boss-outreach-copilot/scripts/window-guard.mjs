// Briefly restore a minimized Chrome window for a write action, then minimize it again.
// A minimized window produces no frames; the reviewed CLI documents that render-dependent
// steps (screenshot, and observed on a 2026-12-20 send timeout) can hang there.
// Only window bounds are read/changed; no page content is touched here.
//
// 用法（由 boss-exec.sh 在 send/action 前调用；失败一律静默放行，不阻塞业务）：
//   node window-guard.mjs enter   # 若最小化：还原为 normal，并输出 minimized
//   node window-guard.mjs leave   # 若收到过 minimized：恢复最小化
// 环境变量：RP216_WINDOW_GUARD=0 关闭；RP216_TEST_TRACE / RECRUIT_TEST_BASH 存在时视为离线测试，跳过。
import process from 'node:process';
import {gateAccount} from './diag/account-gate.mjs';

const action = process.argv[2];
const finish = value => {
  if (value) process.stdout.write(value + '\n');
  process.exit(0);
};
if (action !== 'enter' && action !== 'leave' && action !== 'normal') process.exit(0);
if (process.env.RP216_WINDOW_GUARD === '0') process.exit(0);
if (process.env.RP216_TEST_TRACE || process.env.RECRUIT_TEST_BASH) process.exit(0);
// 账号级闸门（2026-12-21，2.0.25）：风控熔断锁存中不还原窗口去配合写动作；leave（收尾最小化）永远放行。
if (action === 'enter') gateAccount({label: 'scripts/window-guard.mjs'});

const port = process.env.BOSS_CDP_PORT || '53470';
const timeout = ms => new Promise((_, reject) => setTimeout(() => reject(new Error('timeout')), ms));
const wait = ms => new Promise(resolve => setTimeout(resolve, ms));

try {
  const response = await Promise.race([fetch(`http://127.0.0.1:${port}/json`), timeout(1500)]);
  const tabs = await Promise.race([response.json(), timeout(1500)]);
  const page = Array.isArray(tabs)
    ? tabs.find(tab => tab.type === 'page' && /zhipin\.com/.test(tab.url || '')) : null;
  if (!page?.webSocketDebuggerUrl) finish('');
  const ws = new WebSocket(page.webSocketDebuggerUrl);
  let seq = 0;
  const pending = new Map();
  const send = (method, params = {}) => new Promise((resolve, reject) => {
    const id = ++seq;
    pending.set(id, {resolve, reject});
    ws.send(JSON.stringify({id, method, params}));
    setTimeout(() => {
      if (pending.delete(id)) reject(new Error('cdp timeout'));
    }, 2500);
  });
  ws.onmessage = event => {
    const data = JSON.parse(event.data);
    const slot = data.id && pending.get(data.id);
    if (!slot) return;
    pending.delete(data.id);
    if (data.error) slot.reject(new Error(data.error.message || 'cdp error'));
    else slot.resolve(data.result);
  };
  await Promise.race([
    new Promise((resolve, reject) => {
      ws.onopen = resolve;
      ws.onerror = () => reject(new Error('ws error'));
    }),
    timeout(1500),
  ]);
  const {windowId, bounds} = await send('Browser.getWindowForTarget');
  if (action === 'normal') {
    // 2026-12-25 业务确认（VIY 做法）：窗口保持 normal，不最小化也不前置；若当前是最小化就还原一次，之后不再来回最小化。
    if (bounds.windowState === 'minimized') {
      await send('Browser.setWindowBounds', {windowId, bounds: {windowState: 'normal'}});
      ws.close();
      await wait(50);
      finish('normalized');
    }
    ws.close();
    finish('');
  }
  if (action === 'enter') {
    if (bounds.windowState === 'minimized') {
      await send('Browser.setWindowBounds', {windowId, bounds: {windowState: 'normal'}});
      ws.close();
      await wait(50);
      finish('minimized');
    }
    ws.close();
    finish('');
  }
  await send('Browser.setWindowBounds', {windowId, bounds: {windowState: 'minimized'}});
  ws.close();
  await wait(50);
} catch {
  // Keep the action path unchanged when the window state cannot be read.
}
finish('');
