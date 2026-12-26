import { writeFileSync } from 'node:fs';
import { randomUUID } from 'node:crypto';

// Runs inside the isolated CLI list command, with the existing session and page guards.
export function nativeUnreadDom(action, batchLimit, scope) {
  const text = el => (el?.textContent ?? '').replace(/\s+/g, ' ').trim();
  const visible = el => {
    if (!el || !el.getClientRects().length) return false;
    const style = window.getComputedStyle(el);
    return style.display !== 'none' && style.visibility === 'visible' && Number(style.opacity) !== 0;
  };
  const groups = [...document.querySelectorAll('.chat-message-filter-left')].filter(visible);
  if (groups.length !== 1) return { state: 'control', issue: groups.length ? 'ambiguous' : 'not-mounted',
    shape: { groups: groups.length } };
  const controls = [...groups[0].querySelectorAll(':scope > span')].filter(visible);
  const unread = controls.filter(el => text(el) === '未读');
  const all = controls.filter(el => text(el) === '全部');
  if (unread.length !== 1 || all.length !== 1) return { state: 'control',
    issue: unread.length > 1 || all.length > 1 ? 'ambiguous' : 'not-mounted',
    shape: { groups: 1, controls: controls.length, unread: unread.length, all: all.length } };

  const selected = el => el.classList.contains('active') || el.getAttribute('aria-selected') === 'true';
  const conflicting = el => el.classList.contains('active') && el.getAttribute('aria-selected') === 'false';
  if (controls.filter(selected).length !== 1 || conflicting(unread[0]) || conflicting(all[0]) || selected(unread[0]) === selected(all[0])) {
    return { state: 'selection' };
  }

  const container = groups[0].closest('.chat-user');
  const lists = [...(container?.querySelectorAll('.user-list') ?? [])].filter(visible);
  const rowSelector = '.geek-item,.geek-item-wrap';
  const loadingSelector = '[aria-busy="true"],[class*="loading"],[class*="spinner"],[class*="skeleton"]';
  const emptyText = el => !el.childElementCount && visible(el) && !el.closest(rowSelector) &&
    /^(暂无牛人|暂无会话|暂无符合条件的会话|没有找到相关会话|暂无数据)[。！!]?$/u.test(text(el));
  // An absent list is valid only with an explicit empty message in the chat-user panel.
  // Never interpret absent/duplicated/loading containers as zero unread.
  const emptyPanel = lists.length === 0 && container &&
    !container.matches(loadingSelector) &&
    ![...container.querySelectorAll(loadingSelector)].some(visible) &&
    ![...container.querySelectorAll(rowSelector)].some(visible) &&
    [...container.querySelectorAll('*')].some(emptyText);
  if (lists.length !== 1 && !emptyPanel) return { state: 'list', shape: { lists: lists.length } };
  const list = emptyPanel ? container : lists[0];
  const top = () => emptyPanel ? 0 : list.scrollTop;
  const key = Symbol.for('RP216.nativeUnread.listChanged');
  const scopeKey = Symbol.for('RP216.nativeUnread.jobScope');

  if (!selected(unread[0])) {
    if (action === 'select') {
      const update = { changed: false };
      const observer = new MutationObserver(records => {
        if (records.some(record => record.target === list || list.contains(record.target) ||
          [...record.addedNodes, ...record.removedNodes].some(node =>
            node === list || node.nodeType === 1 && node.matches('.user-list')))) {
          update.changed = true;
          observer.disconnect();
        }
      });
      observer.observe(container, { childList: true, subtree: true, characterData: true });
      window[key] = update;
      setTimeout(() => observer.disconnect(), 8000);
      unread[0].click();
    }
    return { state: 'unselected' };
  }
  if (window[key] && !window[key].changed) return { state: 'settling' };
  if (window[key]) delete window[key];
  if (list.matches(loadingSelector) || [...list.querySelectorAll(loadingSelector)].some(visible)) {
    return { state: 'settling' };
  }

  if (scope) {
    const owners = [...document.querySelectorAll('.chat-top-filter .chat-top-job')].filter(visible);
    if (owners.length !== 1) return { state: 'scope', issue: 'job-controls', shape: {
      owners: owners.length,
      headers: [...document.querySelectorAll('span.chat-select-job')].filter(visible).length,
      menus: [...document.querySelectorAll('.ui-dropmenu-list')].filter(visible).length,
    } };
    const [owner] = owners;
    const triggers = [...owner.querySelectorAll('.ui-dropmenu-label')].filter(visible);
    const menus = [...owner.querySelectorAll('.ui-dropmenu-list')].filter(visible);
    const heading = triggers.length === 1
      ? [...triggers[0].querySelectorAll('span.chat-select-job')].filter(visible) : [];
    const label = heading.length === 1 && !menus.length
      ? text(heading[0]) || (heading[0].innerText || heading[0].getAttribute('title') || '').replace(/\s+/g, ' ').trim() : '';
    const session = window[scopeKey];
    const signature = () => {
      // Compare visible membership at the top. A label change or an unrelated DOM
      // mutation alone cannot distinguish a refreshed list from the old one.
      if (emptyPanel) return 'empty';
      const ids = [...list.querySelectorAll('.geek-item')].filter(visible).map(row => row.getAttribute('data-id'));
      if (ids.length && ids.every(Boolean)) return JSON.stringify(ids.sort());
      const empty = [...list.querySelectorAll('*')].some(el => !el.childElementCount && visible(el) &&
        !el.closest(rowSelector) && /^(暂无牛人|暂无会话|暂无符合条件的会话|没有找到相关会话|暂无数据)[。！!]?$/u.test(text(el)));
      return !ids.length && empty ? 'empty' : '';
    };

    if (action === 'scope-init') {
      if (triggers.length !== 1 || menus.length > 1 || (!menus.length && heading.length !== 1)) return { state: 'scope',
        issue: 'job-heading', shape: { triggers: triggers.length, menus: menus.length, headings: heading.length } };
      window[scopeKey] = { token: scope.token, initial: label, label: label === '全部职位' ? label : '', list };
      return { state: label === '全部职位' ? 'selected' : 'choose' };
    }
    if (session?.token !== scope.token) return { state: 'scope' };

    if (action === 'scope-open') {
      if (triggers.length !== 1 || menus.length > 1 || list !== session.list ||
          (session.label && label !== session.label)) return { state: 'scope' };
      if (!menus.length && heading.length === 1) triggers[0].click();
      return { state: 'opened' };
    }
    if (action === 'scope-pick') {
      if (menus.length !== 1 || triggers.length !== 1 || list !== session.list) return { state: 'scope' };
      const options = [...menus[0].querySelectorAll('li[value]')].filter(visible);
      const prefix = `${scope.base} _ ${scope.city} `;
      const targets = options.filter(option => {
        const value = text(option);
        return scope.all ? value === '全部职位' : value.startsWith(prefix) &&
          /^[0-9]+(-[0-9]+)?[Kk]$/.test(value.slice(prefix.length));
      });
      if (targets.length !== 1) return { state: 'scope', issue: 'target-count-' + targets.length,
        baseCount: options.filter(option => text(option).startsWith(scope.base)).length,
        cityCount: options.filter(option => text(option).startsWith(prefix)).length };
      const [target] = targets;
      const id = target.getAttribute('value');
      if (!(scope.all ? id === '-1' : /^[1-9][0-9]*$/.test(id)) ||
          options.filter(option => option.getAttribute('value') === id).length !== 1) return { state: 'scope' };
      const before = signature();
      if (!before || top() !== 0) return { state: 'scope' };
      const active = options.filter(selected);
      const already = scope.batches && (session.initial === text(target) || (!session.initial && selected(target)));
      if (already && (active.length !== 1 || active[0] !== target || conflicting(target))) return { state: 'scope' };
      session.pending = { label: text(target), id, before, sample: '', already };
      if (already) triggers[0].click();
      else target.click();
      return { state: 'picked' };
    }
    if (action === 'scope-bind') {
      const pending = session.pending;
      if (pending && !label && triggers.length === 1) {
        if (!menus.length && heading.length === 1 && !pending.rechecked) {
          triggers[0].click();
          return { state: 'settling' };
        }
        if (menus.length === 1) {
          const selectedOptions = [...menus[0].querySelectorAll('li[value]')].filter(el => visible(el) && selected(el));
          if (selectedOptions.length !== 1 || conflicting(selectedOptions[0]) ||
              selectedOptions[0].getAttribute('value') !== pending.id || text(selectedOptions[0]) !== pending.label) {
            return { state: 'scope', issue: 'selected-option-mismatch' };
          }
          pending.rechecked = true;
          triggers[0].click();
          return { state: 'settling' };
        }
      }
      const auditedBlank = !label && !menus.length && heading.length === 1 && pending?.rechecked;
      if (!pending || (!auditedBlank && label !== pending.label) || top() !== 0) return { state: 'scope',
        issue: 'job-after-pick', shape: { pending: !!pending, menus: menus.length, headings: heading.length,
          labelLength: label.length, baseOnly: label === scope.base, exact: label === pending?.label, top: top() === 0 } };
      const after = signature();
      if (!after || (!pending.already && after === pending.before && list === session.list) || after !== pending.sample || list !== pending.list) {
        pending.sample = after;
        pending.list = list;
        return { state: 'settling' };
      }
      Object.assign(session, { label: pending.label, auditedBlank, list, jobKey: pending.id, pending: null });
      return { state: 'selected', label: pending.label, jobKey: pending.id };
    }
    if (!session.label || (label !== session.label &&
        !(session.auditedBlank && !label && !menus.length && heading.length === 1)) ||
        list !== session.list) return { state: 'scope' };
  }

  if (action === 'select' || action === 'check') return { state: 'selected' };
  if (emptyPanel) {
    if (action === 'reset' || action === 'advance') return { state: 'selected', moved: false };
    return { state: 'selected', rows: [], skippedRows: false, atEnd: true, end: false, empty: true, top: 0 };
  }
  if (action === 'reset' || action === 'advance') {
    const before = list.scrollTop;
    const step = Math.max(1, Math.floor(list.clientHeight * 0.8));
    list.scrollTop = action === 'reset' ? 0 : Math.min(before + step, list.scrollHeight);
    if (list.scrollTop !== before) list.dispatchEvent(new Event('scroll'));
    return { state: 'selected', moved: list.scrollTop !== before };
  }

  const rows = [];
  let skippedRows = false;
  for (const el of [...list.querySelectorAll('.geek-item')].filter(visible).slice(0, scope?.batches ? undefined : batchLimit + 1)) {
    const badge = text(el.querySelector('.badge-count'));
    const count = /^[1-9]\d*$/.test(badge) ? Number(badge) : badge === '新' ? 1 : 0;
    const id = el.getAttribute('data-id')?.trim();
    const name = text(el.querySelector('.geek-name'));
    const job = text(el.querySelector('.source-job'));
    const time = text(el.querySelector('.time'));
    if (!Number.isSafeInteger(count) || !count || !id || !name || [name, job, time].some(s => s.includes('｜'))) {
      skippedRows = true;
      continue;
    }
    const row = { id, name, job, time, unreadCount: count };
    if (scope?.batches) row.preview = text(el.querySelector('.push-text'));
    rows.push(row);
  }

  const atEnd = list.clientHeight > 0 && list.scrollTop + list.clientHeight >= list.scrollHeight - 2;
  const labels = [...list.querySelectorAll('*')].filter(el =>
    !el.childElementCount && !el.closest(rowSelector) && visible(el));
  const end = labels.some(el => /^(没有更多了|已到底|已加载全部会话)[。！!]?$/u.test(text(el)));
  const empty = labels.some(el => /^(暂无牛人|暂无会话|暂无符合条件的会话|没有找到相关会话|暂无数据)[。！!]?$/u.test(text(el)));
  return { state: 'selected', rows, skippedRows, atEnd, end, empty, top: list.scrollTop };
}

export async function collectNativeUnread(page, limit, assertSafe, pause, target) {
  const seen = new Map();
  const started = Date.now();
  let firstBatchMs;
  let issue = '';
  const audit = process.env.RP216_AUDIT_ONE === '1';
  const result = stopReason => ({ items: [...seen.values()].slice(0, limit), stopReason, issue });

  async function evaluate(action, scope) {
    assertSafe(page);
    let view;
    try {
      view = await page.evaluate('(' + nativeUnreadDom.toString() + ')(...' + JSON.stringify([action, limit, scope]) + ')');
    } catch {
      assertSafe(page);
      issue = `${action}:evaluate-error`;
      return { state: 'error' };
    }
    assertSafe(page);
    if (!['selected','opened','picked','choose','settling'].includes(view.state)) issue = `${action}:${view.issue ?? view.state}`;
    if (audit) {
      process.stderr.write('RP216-SCOPE ' + JSON.stringify({
        action, state: view.state, issue: view.issue, baseCount: view.baseCount, cityCount: view.cityCount,
        rows: view.rows?.length, shape: view.shape,
      }) + '\n');
    }
    return view;
  }

  let control = await evaluate('select');
  // The CLI can reach the chat URL before the page mounts the filter controls.
  for (let retry = 0; control.issue === 'not-mounted' && retry < 12; retry++) {
    await pause(700, 950);
    control = await evaluate('select');
  }
  for (let retry = 0; retry < 8 && ['unselected', 'settling', 'list'].includes(control.state); retry++) {
    await pause(700, 950);
    control = await evaluate(control.state === 'list' ? 'select' : 'check');
    if (control.state === 'selected') break;
  }
  if (control.state !== 'selected') return result('部分，原生未读筛选未确认');

  const scope = target?.base ? {...target, audit, token: randomUUID()} : null;
  const incomplete = '部分，页面状态异常或未证实列表尾';

  async function chooseJob(all) {
    issue = '';
    if ((await evaluate('scope-open', scope)).state !== 'opened') return null;
    await pause(700, 950);
    if ((await evaluate('scope-pick', {...scope, all})).state !== 'picked') return null;
    for (let attempt = 0; attempt < 6; attempt++) {
      await pause(700, 950);
      const bound = await evaluate('scope-bind', scope);
      if (bound.state === 'selected') return bound;
      if (['error', 'unselected', 'selection', 'control'].includes(bound.state)) break;
    }
    issue ||= 'scope-bind:selection-not-stable';
    return null;
  }

  async function scan(rows, evidence, matchesJob = () => true, rounds = 48) {
    issue = '';
    const reset = await evaluate('reset', evidence);
    if (reset.state !== 'selected') return { reason: incomplete, invalid: true };

    let lastTail = '';
    let stationary = 0;
    let rowIssue = '';
    const conflictingRows = new Set();
    for (let round = 0; round < rounds; round++) {
      await pause(700, 1100);
      const view = await evaluate('read', evidence);
      if (view.state === 'settling') {
        lastTail = '';
        continue;
      }
      if (view.state !== 'selected') {
        return { reason: incomplete, invalid: true };
      }
      if (view.skippedRows) rowIssue ||= 'read:rows-skipped';
      if (view.empty && (view.rows.length || rows.size)) rowIssue ||= 'read:empty-marker-conflicts-with-rows';

      for (const row of view.rows) {
        if (conflictingRows.has(row.id)) continue;
        const prior = rows.get(row.id);
        if (!matchesJob(row.job) || (prior && (prior.name !== row.name || prior.job !== row.job || prior.preview !== row.preview ||
            prior.unreadCount !== row.unreadCount || prior.time !== row.time))) {
          rowIssue = 'read:row-or-job-changed';
          rows.delete(row.id);
          conflictingRows.add(row.id);
          continue;
        }
        if (!prior) rows.set(row.id, row);
      }
      if (firstBatchMs === undefined && rows.size >= limit) firstBatchMs = Date.now() - started;
      if (!evidence?.batches && rows.size > limit) return { reason: '部分，达到批上限且仍有剩余' };
      if (view.atEnd && (view.end || (view.empty && rows.size === 0))) {
        const signature = JSON.stringify([view.top, view.rows.map(row => row.id), rows.size]);
        if (signature === lastTail) {
          issue = rowIssue;
          return { reason: rowIssue ? incomplete : '完整，已证实列表尾', invalid: conflictingRows.size > 0 };
        }
        lastTail = signature;
        continue;
      }
      lastTail = '';
      const scroll = await evaluate('advance', evidence);
      if (scroll.state === 'settling') continue;
      if (scroll.state !== 'selected') return { reason: incomplete, invalid: true };
      stationary = scroll.moved ? 0 : stationary + 1;
      if (stationary >= 3) break;
    }
    issue = rowIssue || (stationary >= 3 ? 'read:tail-marker-missing' : 'read:scan-limit');
    return { reason: rows.size === limit ? '部分，达到批上限且未证实列表尾' : incomplete,
      invalid: conflictingRows.size > 0 };
  }

  if (!scope) return result((await scan(seen)).reason);
  const initial = await evaluate('scope-init', scope);
  if (scope.batches) {
    if (!['choose', 'selected'].includes(initial.state)) return result(incomplete);
    let binding = { label: '全部职位', jobKey: '-1' };
    if (!scope.all || initial.state !== 'selected') {
      if (!scope.all && (!scope.base || !scope.city)) return result(incomplete);
      if ((await evaluate('reset')).state !== 'selected') return result(incomplete);
      binding = await chooseJob(scope.all);
      if (!binding) return result(incomplete);
    }
    const matches = job => scope.all || job === scope.base || job === binding.label;
    const checked = await scan(seen, scope, matches);
    const valid = (await evaluate('reset', scope)).state === 'selected';
    const items = [...seen.values()];
    if (valid && !scope.all) {
      for (const item of items) item.jobProven = true;
    }
    return { items, stopReason: valid ? checked.reason : incomplete, issue: checked.reason === '完整，已证实列表尾' && valid ? '' : issue,
      firstBatchMs: items.length ? firstBatchMs ?? Date.now() - started : null,
      binding: valid ? { ...binding, token: scope.token, base: scope.base, city: scope.city } : null };
  }
  const allJobs = initial.state === 'selected' || (initial.state === 'choose' &&
    (await evaluate('reset')).state === 'selected' && await chooseJob(true));
  if (!allJobs) {
    await scan(seen);
    return result(incomplete);
  }
  const broad = await scan(seen, scope);
  if (!scope.city || broad.invalid || !seen.size || (await evaluate('reset', scope)).state !== 'selected') return result(broad.reason);
  const label = (await chooseJob(false))?.label;
  if (!label) return result(broad.reason);
  const filtered = new Map();
  const checked = await scan(filtered, scope, job => job === scope.base || job === label, 12);
  if (checked.invalid || (await evaluate('check', scope)).state !== 'selected') return result(broad.reason);

  for (const [id, row] of [...filtered].slice(0, limit)) {
    const original = seen.get(id);
    if (original?.name === row.name && original.job === row.job &&
        original.time === row.time && original.unreadCount === row.unreadCount) original.jobProven = true;
  }
  return result(broad.reason);
}

export function formatIntake(collected, opts, format) {
  const file = process.env.RP216_RESULT;
  if (!file) return format(collected, opts);
  const size = opts.mode.limit;
  const batches = [];
  for (let offset = 0; offset < collected.items.length || offset === 0; offset += size) {
    const items = collected.items.slice(offset, offset + size);
    const stopReason = offset + size < collected.items.length
      ? '部分，达到批上限且仍有剩余' : collected.stopReason;
    batches.push(format({items, stopReason}, opts));
  }
  const receipt = batches.join('\n');
  writeFileSync(file, JSON.stringify({...collected, receipt}), {flag: 'wx', mode: 0o600});
  return receipt;
}
