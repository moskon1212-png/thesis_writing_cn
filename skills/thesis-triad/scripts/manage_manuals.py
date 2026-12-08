#!/usr/bin/env python3
"""Read, initialize, verify and update the single authoritative triad manual store."""
from __future__ import annotations

import argparse
import contextlib
import copy
import datetime as dt
import fcntl
import hashlib
import json
import os
from pathlib import Path
import re
import tempfile

FILES = {
    'benchmark': 'manuals/写作对标手册.md',
    'theory': 'manuals/写作理论手册.md',
    'logic': 'manuals/写作逻辑与技巧手册.md',
}
VERSIONS = 'provenance/manual-versions.json'
SOURCE = 'provenance/source-index.json'
SOURCES = 'provenance/benchmark-sources.json'
HEADINGS = {'theory': '# 写作理论手册', 'logic': '# 写作逻辑与技巧手册'}
PENDING = '''# 写作对标手册

当前状态：待建立。由每位使用者上传、粘贴或指定自己的参考范文，没有预设的个人风格或篇幅结论。
本文件是唯一有效的对标手册；写作任务可先使用独立的理论、技巧两册，不将本状态写入论文正文。

## 模块一：全文宏观架构与多级标题拆解

尚无范文观察记录。

## 模块二：分粒度的内部逻辑与外部逻辑拆解

尚无范文观察记录。

## 模块三：分章节的语言风格与写作DNA档案

尚无范文观察记录。
'''


def now():
    return dt.datetime.now(dt.timezone.utc).isoformat()


def sha(data: bytes):
    return hashlib.sha256(data).hexdigest()


def encoded(value):
    return (json.dumps(value, ensure_ascii=False, indent=2) + '\n').encode('utf-8')


def load(root, relative):
    return json.loads((root / relative).read_text(encoding='utf-8'))


def extract(source):
    raw = Path(source).read_bytes()
    blocks = list(re.finditer(rb'^```markdown[^\r\n]*\r?\n(.*?)^```[ \t]*(?:\r?\n|$)', raw, re.M | re.S))
    selected = {}
    for key, heading in HEADINGS.items():
        candidates = [m for m in blocks if m.group(1).decode('utf-8').splitlines()[0] == heading]
        if len(candidates) != 1:
            raise ValueError(f'Expected exactly one verbatim source block for {heading}')
        m = candidates[0]
        selected[key] = (m.group(1), {'byte_start': m.start(1), 'byte_end_exclusive': m.end(1), 'sha256': sha(m.group(1))})
    return raw, selected


@contextlib.contextmanager
def locked(root):
    (root / 'provenance').mkdir(parents=True, exist_ok=True)
    with (root / 'provenance/.manuals.lock').open('a') as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError as ex:
            raise ValueError('Another manual update holds the lock; retry after it finishes.') from ex
        try:
            yield
        finally:
            fcntl.flock(lock, fcntl.LOCK_UN)


@contextlib.contextmanager
def read_locked(root):
    # Queries need only read access to a global store in ordinary projects.
    # Initialization creates this lock; a query never creates or updates files.
    with (root / 'provenance/.manuals.lock').open('rb') as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_SH | fcntl.LOCK_NB)
        except BlockingIOError as ex:
            raise ValueError('A manual update holds the lock; retry after it finishes.') from ex
        try:
            yield
        finally:
            fcntl.flock(lock, fcntl.LOCK_UN)


def atomic(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, name = tempfile.mkstemp(prefix='.' + path.name + '.', dir=path.parent)
    temp = Path(name)
    try:
        with os.fdopen(fd, 'wb') as out:
            out.write(data)
            out.flush()
            os.fsync(out.fileno())
        temp.chmod(path.stat().st_mode & 0o777 if path.exists() else 0o600)
        os.replace(temp, path)
    finally:
        if temp.exists():
            temp.unlink()


def commit(root, changes):
    before = {}
    for relative in changes:
        is_memory = bool(re.fullmatch(r'memory/(?:sources/[0-9a-f]{64}/source\.[a-z0-9]{1,8}|notes/ref-[0-9a-f]{12}\.md)', relative))
        if relative not in {*FILES.values(), VERSIONS, SOURCE, SOURCES} and not is_memory:
            raise ValueError('Unexpected managed path: ' + relative)
        path = root / relative
        if path.is_symlink() or path.parent.is_symlink():
            raise ValueError('Managed manual paths must not be symlinks.')
        before[relative] = path.read_bytes() if path.exists() else None
    changed = {p: data for p, data in changes.items() if data != before[p]}
    if not changed:
        return {'changed': False, 'files': []}
    backup = None
    existing = [p for p in changed if before[p] is not None]
    if existing:
        stamp = dt.datetime.now(dt.timezone.utc).strftime('%Y%m%dT%H%M%S%fZ')
        backup = root.parents[1] / 'backups/thesis-triad' / stamp
        for relative in existing:
            target = backup / relative
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(before[relative])
    written = []
    try:
        for relative, data in changed.items():
            atomic(root / relative, data)
            written.append(relative)
    except BaseException:
        for relative in reversed(written):
            if before[relative] is None:
                (root / relative).unlink(missing_ok=True)
            else:
                atomic(root / relative, before[relative])
        raise
    return {'changed': True, 'files': list(changed), 'inactive_backup': str(backup) if backup else None}


def verify(root, source=None):
    index = load(root, VERSIONS)
    origin = load(root, SOURCE)
    sources = load(root, SOURCES)
    if set(index['manuals']) != set(FILES):
        raise ValueError('Manual registry must contain the three separate manuals.')
    for key, relative in FILES.items():
        entry = index['manuals'][key]
        if entry['path'] != relative:
            raise ValueError('Canonical manual path mismatch: ' + key)
        if sha((root / relative).read_bytes()) != entry['sha256']:
            raise ValueError('Manual hash mismatch: ' + key)
        if key != 'benchmark' and entry['sha256'] != origin['blocks'][key]['sha256']:
            raise ValueError('Static manual no longer matches its source extraction: ' + key)
    ids = [s['id'] for s in sources['sources']]
    if len(ids) != len(set(ids)):
        raise ValueError('Duplicate benchmark source identifiers.')
    memory_count = 0
    for entry in sources['sources']:
        if 'memory_source' not in entry:
            continue
        if not re.fullmatch(r'memory/sources/'+re.escape(entry['sha256'])+r'/source\.[a-z0-9]{1,8}', entry['memory_source']):
            raise ValueError('Invalid local memory source path.')
        if entry.get('memory_note') != 'memory/notes/'+entry['id']+'.md':
            raise ValueError('Invalid local memory note path.')
        if sha((root/entry['memory_source']).read_bytes()) != entry['sha256']:
            raise ValueError('Archived reference file changed: '+entry['id'])
        if sha((root/entry['memory_note']).read_bytes()) != entry['memory_note_sha256']:
            raise ValueError('Reference memory note changed outside a registered update: '+entry['id'])
        memory_count += 1
    result = {'verified': True, 'root': str(root), 'manuals': index['manuals'], 'benchmark_source_count': len(ids), 'memory_source_count':memory_count}
    if source is not None:
        raw, extracted = extract(source)
        if sha(raw) != origin['source_sha256']:
            raise ValueError('Source document changed; explicit refresh-static is required.')
        for key, (data, _) in extracted.items():
            if data != (root / FILES[key]).read_bytes():
                raise ValueError('Static source bytes differ: ' + key)
        result['source_bytes_equal'] = True
    return result


def initialize(root, source):
    raw, extracted = extract(source)
    if any((root / p).exists() for p in [*FILES.values(), VERSIONS, SOURCE, SOURCES]):
        raise ValueError('Manual store already exists; initialization never overwrites it.')
    stamp = now()
    data = {'benchmark': PENDING.encode(), **{k:v[0] for k,v in extracted.items()}}
    index = {'schema': 1, 'bundle_version': '1.1.0', 'manuals': {
        k: {'path': FILES[k], 'version': 0 if k == 'benchmark' else 1,
            'state': 'pending' if k == 'benchmark' else 'ready', 'sha256': sha(v), 'updated_at': stamp}
        for k,v in data.items()}}
    origin = {'schema': 1, 'source_path': str(Path(source).resolve()), 'source_sha256': sha(raw),
              'extraction': 'Exact UTF-8 bytes between the Markdown fence lines; no added frontmatter or reformatted text.',
              'blocks': {k:v[1] for k,v in extracted.items()}, 'registered_at': stamp}
    changes = {FILES[k]:v for k,v in data.items()}
    changes.update({VERSIONS:encoded(index), SOURCE:encoded(origin), SOURCES:encoded({'schema':1,'sources':[]})})
    return commit(root, changes)


def check_expected(index, args):
    current = index['manuals']['benchmark']
    if current['version'] != args.expected_version or current['sha256'] != args.expected_sha256:
        raise ValueError('Benchmark changed since it was read; reread and reconcile before updating.')


def benchmark(root, args):
    verify(root)
    index = load(root, VERSIONS)
    check_expected(index, args)
    prior = load(root, SOURCES)
    incoming = json.loads(Path(args.sources).read_text())
    if not isinstance(incoming.get('sources'), list) or not incoming['sources']:
        raise ValueError('An update needs actual input sources and their reading evidence.')
    draft = Path(args.draft).read_bytes()
    text = draft.decode('utf-8')
    if not text.startswith('# 写作对标手册') or any(f'模块{n}' not in text for n in ['一','二','三']):
        raise ValueError('The benchmark draft must keep its title and all three modules.')
    merged = {v['id']:copy.deepcopy(v) for v in prior['sources']}
    memory_changes = {}
    for item in incoming['sources']:
        path = Path(item['path']).expanduser().resolve(strict=True)
        digest = sha(path.read_bytes())
        if item.get('sha256') != digest:
            raise ValueError('A benchmark source hash does not match its actual file.')
        sid = 'ref-' + digest[:12]
        if item.get('id', sid) != sid:
            raise ValueError('Source id must be ref- followed by the first 12 hash characters.')
        scope = item.get('read_scope')
        locations = item.get('evidence_locations')
        if scope not in ['full-text','partial','abstract'] or not isinstance(locations,list) or not locations or not all(isinstance(x,str) and x.strip() for x in locations):
            raise ValueError('Each source needs an honest reading scope and actual evidence locations.')
        if sid not in text:
            raise ValueError('The manual must reference each incoming source id.')
        if sid in merged and merged[sid]['sha256'] != digest:
            raise ValueError('Source identifier collision; do not merge different files.')
        note_path = item.get('memory_note_path')
        if not note_path:
            raise ValueError('Each uploaded reference needs a per-source memory_note_path with actual reading observations.')
        note = Path(note_path).expanduser().resolve(strict=True).read_text(encoding='utf-8')
        if not note.strip() or note.lstrip().startswith('# 写作对标手册'):
            raise ValueError('Memory notes must contain source-specific observations, not a duplicate cumulative manual.')
        if sid not in merged:
            merged[sid] = {'id':sid, 'sha256':digest, 'paths':[str(path)], 'title':item.get('title',path.stem),
                           'read_scope':scope, 'evidence_locations':locations, 'registered_at':now()}
        else:
            entry = merged[sid]
            if str(path) not in entry['paths']:
                entry['paths'].append(str(path))
            # A repeated upload cannot downgrade previously recorded full-text coverage.
            if ['abstract','partial','full-text'].index(scope) > ['abstract','partial','full-text'].index(entry['read_scope']):
                entry['read_scope'] = scope
            entry['evidence_locations'] = list(dict.fromkeys(entry['evidence_locations'] + locations))
        entry=merged[sid]
        suffix=path.suffix.lower().lstrip('.')
        suffix=suffix if re.fullmatch(r'[a-z0-9]{1,8}',suffix) else 'bin'
        source_relative=entry.get('memory_source',f'memory/sources/{digest}/source.{suffix}')
        note_relative=f'memory/notes/{sid}.md'
        note_bytes=(f'# 范文记忆 {sid}\n\n阅读范围：{entry["read_scope"]}\n\n'+note.rstrip()+'\n').encode('utf-8')
        memory_changes[source_relative]=path.read_bytes()
        memory_changes[note_relative]=note_bytes
        entry.update(memory_source=source_relative,memory_note=note_relative,memory_note_sha256=sha(note_bytes))
    if any(sid not in text for sid in merged):
        raise ValueError('The cumulative manual must retain previous source identifiers; reconcile omissions explicitly.')
    sources = {'schema':1, 'sources':list(merged.values())}
    if draft == (root / FILES['benchmark']).read_bytes() and sources == prior:
        return {'changed':False, 'files':[], 'reason':'identical manual and already registered sources'}
    updated = copy.deepcopy(index)
    updated['manuals']['benchmark'].update(version=index['manuals']['benchmark']['version']+1,
                                           state='ready',sha256=sha(draft),updated_at=now())
    changes = {**memory_changes,FILES['benchmark']:draft, VERSIONS:encoded(updated), SOURCES:encoded(sources)}
    if not args.apply:
        return {'mode':'preview','would_change':True,'files':list(changes),'next_version':updated['manuals']['benchmark']['version']}
    return commit(root, changes)


def refresh(root, args):
    verify(root)
    origin = load(root, SOURCE)
    if args.expected_source_sha256 != origin['source_sha256']:
        raise ValueError('Source registration changed since it was read.')
    raw, extracted = extract(args.source)
    if sha(raw) == origin['source_sha256']:
        return {'changed':False,'files':[],'reason':'identical source'}
    index = load(root, VERSIONS)
    changes = {}
    for key,(data,block) in extracted.items():
        if data != (root / FILES[key]).read_bytes():
            index['manuals'][key].update(version=index['manuals'][key]['version']+1,sha256=sha(data),updated_at=now())
            changes[FILES[key]] = data
        origin['blocks'][key] = block
    origin.update(source_path=str(Path(args.source).resolve()),source_sha256=sha(raw),registered_at=now())
    changes.update({VERSIONS:encoded(index),SOURCE:encoded(origin)})
    if not args.apply:
        return {'mode':'preview','would_change':True,'files':list(changes)}
    if not args.authorized_source_update:
        raise ValueError('Applying a static refresh requires the explicit authorized-source-update flag and actual user authorization.')
    return commit(root, changes)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--root',type=Path,default=Path(__file__).resolve().parents[3]/'resources/thesis-triad')
    sub = parser.add_subparsers(dest='command',required=True)
    init = sub.add_parser('initialize');init.add_argument('--source',required=True,type=Path)
    for name in ['status','verify']:
        p=sub.add_parser(name);p.add_argument('--source',type=Path)
    update=sub.add_parser('update-benchmark')
    update.add_argument('--draft',required=True,type=Path);update.add_argument('--sources',required=True,type=Path)
    update.add_argument('--expected-version',required=True,type=int);update.add_argument('--expected-sha256',required=True)
    update.add_argument('--apply',action='store_true')
    static=sub.add_parser('refresh-static')
    static.add_argument('--source',required=True,type=Path);static.add_argument('--expected-source-sha256',required=True)
    static.add_argument('--apply',action='store_true');static.add_argument('--authorized-source-update',action='store_true')
    args=parser.parse_args();root=args.root.expanduser().resolve()
    try:
        if args.command in ['status','verify']:
            if not (root/VERSIONS).is_file():
                raise ValueError('Manual store is not initialized at this root.')
            with read_locked(root):
                result=verify(root,args.source)
        else:
            with locked(root):
                if args.command=='initialize':result=initialize(root,args.source)
                elif args.command=='update-benchmark':result=benchmark(root,args)
                else:result=refresh(root,args)
        print(json.dumps(result,ensure_ascii=False,indent=2))
    except (OSError,ValueError,KeyError,TypeError) as ex:
        parser.exit(2, 'Manual store error: '+str(ex)+'\n')


if __name__=='__main__':
    main()
