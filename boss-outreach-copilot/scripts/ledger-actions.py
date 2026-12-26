"""Apply confirmed RecruitPilot receipts to the local CSV. This module has no network calls."""

import argparse
import csv
import io
import os
import re
import sys
import tempfile
import unicodedata
from pathlib import Path

PACKAGE = Path(__file__).resolve().parents[1]
HISTORY = PACKAGE / '.throttle/action-receipts.tsv'
TEMPLATE = PACKAGE / 'templates/outreach-ledger.csv'
STAGES = ('未触达', '已打招呼', '已回复', '已要简历', '简历已收', '简历已入库', '已推荐', '已约面')
LABELS = {
    'greet': ('招呼已确认', '已打招呼'), 'firstmsg': ('首条文字已发', None),
    'followup2': ('次日跟进文字已发', None), 'request': ('平台求简历已确认', '已要简历'),
    'agree': ('已同意接收附件', '简历已收'), 'reply': ('普通回复文字已确认发出', None),
}


def ledger_path():
    if os.environ.get('LEDGER_CSV'):
        return Path(os.environ['LEDGER_CSV'])
    cfg = PACKAGE / '.throttle/ledger.cfg'
    if cfg.is_file():
        selected = cfg.read_text(encoding='utf-8-sig').strip()
        if selected.startswith('local:') and selected[6:]:
            path = Path(selected[6:])
            return path if path.is_absolute() else PACKAGE / path
        raise ValueError('未配置本地 CSV 台账')
    return PACKAGE.parent / '02-sourcing/dedup-ledger.csv'


def read_events(action_id):
    if not HISTORY.exists():
        return []
    entries = {}
    for line in HISTORY.read_text(encoding='utf-8').splitlines():
        cols = line.split('\t')
        if len(cols) < 9 or cols[7] != 'ledger-v1' or cols[5] not in ('confirmed', 'reviewed-confirmed'):
            continue
        key, kind, name, job = cols[:4]
        if re.fullmatch(r'\d{8}-\d{6}-\d+-\d+', key) and kind in LABELS and name and (not action_id or key == action_id):
            background = cols[9].strip() if len(cols) > 9 else ''
            rating = cols[10].strip() if len(cols) > 10 else ''
            entries[key] = key, kind, name, cols[8] or job, background, rating
    return list(entries.values())


def tencent_status(action_id):
    state = ''
    for line in HISTORY.read_text(encoding='utf-8').splitlines():
        cols = line.split('\t')
        if len(cols) >= 6 and cols[:2] == [action_id, 'tencent']:
            state = cols[5]
    return {'': '确认未发生', 'not-sent': '确认未发生', 'confirmed': '已确认成功'}.get(state, '待核')


def ledger_fields():
    with TEMPLATE.open(encoding='utf-8-sig', newline='') as stream:
        return next(csv.reader(stream))


def check_ledger(init):
    path = ledger_path()
    if path.exists() or path.is_symlink():
        read_ledger(path)
        print(f'本地台账可用：{path}')
        return 0
    if (HISTORY.exists() and HISTORY.stat().st_size) or (HISTORY.parent / 'pending-action.tsv').exists():
        print(f'本地台账缺失：{path}。已有动作记录，请找回原台账。', file=sys.stderr)
        return 2
    if not init:
        print(f'本地台账缺失：{path}。确认是新项目后用 sh scripts/ledger-actions.sh init 建账。', file=sys.stderr)
        return 2
    fields = ledger_fields()
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open('x', encoding='utf-8-sig', newline='') as stream:
        csv.writer(stream).writerow(fields)
    print(f'已新建空白本地台账：{path}')
    return 0


def read_ledger(path):
    raw = path.read_bytes()
    codec = 'utf-8-sig' if raw.startswith(b'\xef\xbb\xbf') else 'utf-8'
    fields = ledger_fields()
    reader = csv.DictReader(io.StringIO(raw.decode(codec), newline=''), strict=True)
    if len(reader.fieldnames or ()) != len(fields) or set(reader.fieldnames or ()) != set(fields):
        raise ValueError('本地 CSV 不是既有 17 列台账')
    rows = list(reader)
    if any(None in r or None in r.values() for r in rows):
        raise ValueError('本地 CSV 存在列数不一致的行')
    return raw, codec, reader.fieldnames, rows


def marker(event):
    return f'【RP:{event[0]}】'


# Platform title for the current Hefei implementation role. Keep city in the canonical title.
CURRENT_JOB_ALIASES = {}


def name_key(value):
    value = unicodedata.normalize('NFKC', value).strip()
    # WorkBuddy sometimes appends display-only years of experience.
    return re.sub(r'\s*\(\s*\d+\s*年(?:经验)?\s*\)\s*$', '', value).strip()


def normalize_job(value):
    value = unicodedata.normalize('NFKC', value).strip()
    return ''.join(value.split()).casefold()


def job_key(value):
    key = normalize_job(value)
    roles = job_aliases().get(key, [])
    if len(roles) > 1:
        raise ValueError('平台岗位对应多个城市，请填写带城市的内部岗位')
    if roles:
        return normalize_job(roles[0])
    return key


def job_aliases():
    path = Path(os.environ.get('GREET_JOB_MAP') or PACKAGE / 'references/job-map.tsv')
    aliases = {}
    if path.is_file():
        for line in path.read_text(encoding='utf-8-sig').splitlines():
            if line.lstrip().startswith('#'):
                continue
            cells = line.split('\t')
            if len(cells) != 2 or not all(cell.strip() for cell in cells):
                continue
            internal, platform = (cell.strip() for cell in cells)
            targets = aliases.setdefault(normalize_job(platform), [])
            if normalize_job(internal) not in map(normalize_job, targets):
                targets.append(internal)
    for alias, internal in CURRENT_JOB_ALIASES.items():
        aliases.setdefault(normalize_job(alias), [internal])
    return aliases


def canonical_job(job, rows):
    job = job.strip()
    if not job:
        return job
    roles = {normalize_job(r['应聘岗位']): r['应聘岗位'] for r in rows if r['应聘岗位'].strip()}
    key, canonical_key = normalize_job(job), job_key(job)
    mapped = job_aliases().get(key, [])
    return roles.get(canonical_key, mapped[0] if mapped else job)


def update(rows, fields, event, apply):
    key, kind, name, job, background, rating = event
    if background == '~':
        background = ''
    label, next_status = LABELS[kind]
    job = canonical_job(job, rows)
    named = [r for r in rows if name_key(r['姓名']) == name_key(name)]
    if job and any(not r['应聘岗位'].strip() for r in named):
        raise ValueError('同名记录的岗位缺失，需先核对台账行')
    matches = [r for r in named if not job or job_key(r['应聘岗位']) == job_key(job)]
    legacy = f'【RP:{key[:8]}:{kind}】 {label}（{key}）'
    if len(matches) > 1:
        raise ValueError('同名或同岗记录不唯一，需先核对岗位和台账行')
    already = any(marker(event) in r['备注'] or legacy in r['备注'] for r in matches)
    if already:
        row = matches[0]
        current = row['状态']
        advance = bool(next_status and (not current or
                  (current in STAGES and STAGES.index(current) < STAGES.index(next_status))))
        if apply and advance:
            row['状态'] = next_status
            return True
        return advance and not apply
    if not apply:
        return True
    if matches:
        row = matches[0]
    else:
        if not job:
            raise ValueError('无可唯一匹配的台账行，请补充应聘岗位')
        row = dict.fromkeys(fields, '')
        row.update({'序号': str(1 + max((int(r['序号']) for r in rows if r['序号'].isdigit()), default=0)),
                    '姓名': name, '应聘岗位': job, '来源轮次': f'{key[:8]}boss动作'})
        row['备注'] = '自动建行，待人工补背景' if not background else '自动建行'
        if kind == 'agree':
            row['状态'] = '已回复'
        rows.append(row)
    if background and '现职/背景' in fields and not row['现职/背景']:
        row['现职/背景'] = background
    if kind == 'greet' and '评级' in fields and not row['评级']:
        if rating in ('⭐', '⭐⭐', '⭐⭐⭐'):
            row['评级'] = rating
        elif '待人工评级' not in row['备注']:
            row['备注'] = ' | '.join(filter(None, (row['备注'], '待人工评级')))
    current = row['状态']
    if next_status and (not current or (current in STAGES and STAGES.index(current) < STAGES.index(next_status))):
        row['状态'] = next_status
    row['备注'] = ' | '.join(filter(None, (row['备注'], f'{marker(event)} {label}（{key}）')))
    return True


def write_csv(path, raw, codec, fields, rows):
    temp_path = None
    try:
        with tempfile.NamedTemporaryFile(mode='w', encoding=codec, newline='', dir=path.parent, delete=False) as stream:
            temp_path = Path(stream.name)
            writer = csv.DictWriter(stream, fieldnames=fields, lineterminator='\r\n' if b'\r\n' in raw else '\n')
            writer.writeheader()
            writer.writerows(rows)
            stream.flush()
            os.fsync(stream.fileno())
        if path.read_bytes() != raw:
            raise OSError('台账已被其他作业修改')
        os.replace(temp_path, path)
    finally:
        if temp_path is not None:
            temp_path.unlink(missing_ok=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('command', choices=('status', 'apply', 'check', 'init'))
    parser.add_argument('action_id', nargs='?')
    parser.add_argument('--job', help='Only with a single action ID and when its job was missing')
    parser.add_argument('--create', action='store_true', help='Create the missing row for a confirmed action with a supplied job')
    parser.add_argument('--tencent', action='store_true', help='Explicitly project the confirmed action when WorkBuddy allows it')
    parser.add_argument('--tencent-file', default='XgfFAkPkEUMY')
    parser.add_argument('--tencent-sheet')
    parser.add_argument('--tencent-job')
    args = parser.parse_args()
    if args.job and not args.action_id:
        parser.error('--job requires a single action ID')
    if args.create and (args.command != 'apply' or not args.action_id or not args.job):
        parser.error('--create requires apply, a single action ID and --job')
    if args.tencent and (args.command != 'apply' or not args.action_id):
        parser.error('--tencent requires apply and a single action ID')
    if args.command in ('check', 'init'):
        if args.action_id:
            parser.error('check and init do not take an action ID')
        try:
            return check_ledger(args.command == 'init')
        except (OSError, ValueError, StopIteration, csv.Error) as error:
            print(f'本地台账检查或初始化失败：{error}', file=sys.stderr)
            return 2
    try:
        events = read_events(args.action_id)
    except OSError as error:
        print(f'动作流水不可读：{error}')
        return 2
    if not events:
        print('没有可补记的确认回执。')
        return 2 if args.action_id else 0
    failed = False
    for event in events:
        key = event[0]
        try:
            if args.command == 'status' and args.action_id:
                print(f'腾讯台账：{tencent_status(key)}')
            path = ledger_path()
            raw, codec, fields, rows = read_ledger(path)
            if args.job:
                if event[3] and normalize_job(canonical_job(event[3], rows)) != normalize_job(canonical_job(args.job, rows)):
                    raise ValueError('补记岗位与动作回执不一致')
                event = (*event[:3], args.job, *event[4:])
            if update(rows, fields, event, args.command == 'apply'):
                if args.command == 'apply':
                    write_csv(path, raw, codec, fields, rows)
                    print(f'台账已补记 {key}')
                else:
                    print(f'台账待补记 {key}')
            if args.tencent:
                from ledger_tencent import sync

                job = canonical_job(event[3], rows)
                if not job:
                    matches = [r['应聘岗位'] for r in rows if name_key(r['姓名']) == name_key(event[2])]
                    if len(matches) != 1:
                        raise ValueError('腾讯补记需要唯一岗位')
                    job = matches[0]
                result = sync(HISTORY, *event[:3], job, args)
                print(result)
                failed |= tencent_status(key) != '已确认成功'
        except (OSError, ValueError, RuntimeError, csv.Error) as error:
            print(f'台账待补记 {key}：{error}')
            failed = True
    return 2 if failed else 0


if __name__ == '__main__':
    raise SystemExit(main())
