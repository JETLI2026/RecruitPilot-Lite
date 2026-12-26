// 账号级闸门（2026-12-21，2.0.25）：直连浏览器的脚本启动前统一过闸。
//   - 只读文件，不改任何状态、不写配额、不锁存。
//   - 账号目录与 scripts/throttle.sh 同一口径：
//       THROTTLE_ACCOUNT_DIR → 成对布局共享账号目录 → 本包 .throttle。
// 规则：
//   1) 风控熔断（risk-blocked）存在 → 一律拒绝，退出码 42，无豁免开关。
//      解除只有人工：sh scripts/throttle.sh riskblock clear
//   2) 会改页面/会话的动作（write=true）必须持有「手工锁」：
//      run.lock 第一行须以 manual- 开头。
//        - 没锁           → 退出码 13，打印占锁/放锁三步
//        - 锁是正式任务的  → 退出码 13（正式任务正在用浏览器，不插队）
//   3) 只读动作（write=false）只受风控熔断约束，不要求持锁。
import fs from 'node:fs';
import path from 'node:path';
import {fileURLToPath} from 'node:url';

const HERE = path.dirname(fileURLToPath(import.meta.url)); // <包>/scripts/diag
const PKG = path.resolve(HERE, '..', '..');

export function accountDir() {
  if (process.env.THROTTLE_ACCOUNT_DIR) return path.resolve(process.env.THROTTLE_ACCOUNT_DIR);
  // 生产包：本包 ../_deliver/RP216/candidate/scripts/throttle.sh 存在 → 共用本包 .throttle
  if (fs.existsSync(path.join(PKG, '..', '_deliver', 'RP216', 'candidate', 'scripts', 'throttle.sh'))) {
    return path.join(PKG, '.throttle');
  }
  // 候选包：本包 ../../../boss-outreach-copilot/scripts/throttle.sh 存在 → 共用生产包 .throttle
  const paired = path.resolve(PKG, '..', '..', '..', 'boss-outreach-copilot');
  if (fs.existsSync(path.join(paired, 'scripts', 'throttle.sh'))) return path.join(paired, '.throttle');
  return path.join(PKG, '.throttle');
}

export function lockOwner(dir = accountDir()) {
  try {
    const first = fs.readFileSync(path.join(dir, 'run.lock'), 'utf8').split(/\r?\n/)[0] || '';
    return first.trim();
  } catch {
    return '';
  }
}

export function checkAccountGate({write = false} = {}, dir = accountDir()) {
  try {
    if (fs.existsSync(path.join(dir, 'risk-blocked'))) {
      let detail = '';
      try {
        detail = fs.readFileSync(path.join(dir, 'risk-blocked'), 'utf8').trim()
          .split(/\r?\n/).filter(Boolean).slice(0, 2).join('；');
      } catch { /* 读不到内容也照拒 */ }
      return {
        ok: false, code: 42,
        message: [
          '[账号闸] 账号处于风控熔断锁存状态，已拒绝直接操作浏览器。',
          ...(detail ? ['        锁存内容：' + detail] : []),
          '        确认平台恢复后由人工执行：sh scripts/throttle.sh riskblock clear',
        ],
      };
    }
    if (write) {
      const owner = lockOwner(dir);
      if (!owner) {
        return {
          ok: false, code: 13,
          message: [
            '[账号闸] 这个动作会改页面或会话，必须先占账号运行锁（manual- 开头）再跑。',
            '        三步走：',
            '          sh scripts/throttle.sh lock acquire manual-diag',
            '          node <本脚本> <参数>',
            '          sh scripts/throttle.sh lock release manual-diag',
          ],
        };
      }
      if (!/^manual-/.test(owner)) {
        return {
          ok: false, code: 13,
          message: [
            `[账号闸] 账号运行锁被「${owner}」占用（正式任务正在使用浏览器），诊断脚本不插队。`,
            '        等它结束（或确认已停）再跑。',
          ],
        };
      }
    }
    return {ok: true};
  } catch (error) {
    return {ok: false, code: 13, message: ['[账号闸] 无法确认账号安全状态，按停手处理：' + (error?.message || String(error))]};
  }
}

export function gateAccount({write = false, label = ''} = {}, dir = accountDir()) {
  const result = checkAccountGate({write}, dir);
  if (result.ok) return;
  if (label) {
    result.message = result.message.map(line => line.split('<本脚本>').join(label));
  }
  for (const line of result.message) console.error(line);
  process.exit(result.code);
}
