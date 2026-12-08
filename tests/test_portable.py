import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT=Path(__file__).resolve().parents[1]
MANAGER=ROOT/'skills/thesis-triad/scripts/manage_manuals.py'
CHECKER=ROOT/'skills/thesis-triad/scripts/check_delivery.py'


def run(*args,expected=0):
    p=subprocess.run([sys.executable,'-B',*map(str,args)],capture_output=True,text=True)
    if p.returncode!=expected:raise AssertionError((p.returncode,p.stdout,p.stderr))
    return json.loads(p.stdout) if p.stdout.strip() else p.stderr


def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()


class PortableReleaseTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory(prefix='thesis-writing-cn-test-')
        self.base=Path(self.temp.name)
        self.store=self.base/'container/resources/thesis-triad'
        shutil.copytree(ROOT/'resources/thesis-triad',self.store)

    def tearDown(self):self.temp.cleanup()

    def command(self,*args,expected=0):return run(MANAGER,'--root',self.store,*args,expected=expected)

    def inputs(self):
        source=self.base/'reference.txt';source.write_text('明确的测试用节选。\n引言先提出问题。\n结果引用图表，再说明发现。')
        note=self.base/'observation.md';note.write_text('引言：先提出问题；结果：图文分工。实际阅读范围为本节选，不推断未提供全文。')
        sid='ref-'+sha(source)[:12]
        draft=self.base/'benchmark.md';draft.write_text(f'# 写作对标手册\n\n来源：{sid}\n\n## 模块一\n可见引言与结果。\n\n## 模块二\n先问题后发现。\n\n## 模块三\n只记录实际节选。\n')
        provenance=self.base/'source.json';provenance.write_text(json.dumps({'sources':[{'path':str(source),'sha256':sha(source),'read_scope':'partial','evidence_locations':['引言','结果'],'memory_note_path':str(note)}]},ensure_ascii=False))
        return source,note,draft,provenance

    def update(self,draft,provenance,apply=True):
        v=self.command('status')['manuals']['benchmark']
        args=['update-benchmark','--draft',draft,'--sources',provenance,'--expected-version',v['version'],'--expected-sha256',v['sha256']]
        return self.command(*args,*(['--apply'] if apply else []))

    def test_empty_recipient_store_and_static_integrity(self):
        j=self.command('verify')
        self.assertEqual(j['benchmark_source_count'],0)
        self.assertEqual(j['memory_source_count'],0)
        self.assertEqual(j['manuals']['benchmark']['state'],'pending')
        source=json.loads((self.store/'provenance/source-index.json').read_text())
        for key in ['theory','logic']:
            self.assertEqual(sha(self.store/j['manuals'][key]['path']),source['blocks'][key]['sha256'])

    def test_own_reference_archived_and_duplicate_is_noop(self):
        source,note,draft,provenance=self.inputs()
        before=self.command('status')['manuals']
        self.assertEqual(self.update(draft,provenance,False)['mode'],'preview')
        self.assertEqual(self.command('status')['memory_source_count'],0)
        self.update(draft,provenance)
        after=self.command('verify');self.assertEqual(after['memory_source_count'],1)
        registry=json.loads((self.store/'provenance/benchmark-sources.json').read_text())['sources'][0]
        self.assertEqual((self.store/registry['memory_source']).read_bytes(),source.read_bytes())
        self.assertIn(note.read_text(),(self.store/registry['memory_note']).read_text())
        self.assertEqual(self.update(draft,provenance)['changed'],False)
        self.assertEqual(after['manuals']['theory'],before['theory'])
        self.assertEqual(after['manuals']['logic'],before['logic'])
        source.unlink()
        self.assertTrue(self.command('verify')['verified'])

    def test_source_specific_notes_are_required(self):
        source,note,draft,provenance=self.inputs()
        j=json.loads(provenance.read_text());del j['sources'][0]['memory_note_path'];provenance.write_text(json.dumps(j))
        v=self.command('status')['manuals']['benchmark']
        self.command('update-benchmark','--draft',draft,'--sources',provenance,'--expected-version',v['version'],'--expected-sha256',v['sha256'],'--apply',expected=2)
        self.assertEqual(self.command('status')['memory_source_count'],0)

    def test_install_upgrade_preserves_user_memory_and_other_skills(self):
        codex=self.base/'codex';skills=self.base/'slot/skills';codex.mkdir()
        (codex/'AGENTS.md').write_text('# Existing user rules\nKeep this line.\n')
        unrelated=skills/'unrelated/SKILL.md';unrelated.parent.mkdir(parents=True);unrelated.write_text('untouched')
        args=[ROOT/'install.py','--codex-home',codex,'--skills-dir',skills]
        first=run(*args);self.assertTrue(first['installed'])
        self.store=skills.parent/'resources/thesis-triad'
        source,note,draft,provenance=self.inputs();self.update(draft,provenance)
        before=self.command('verify');run(*args)
        after=self.command('verify');self.assertEqual(after['manuals'],before['manuals'])
        self.assertEqual(after['memory_source_count'],1)
        self.assertEqual(unrelated.read_text(),'untouched')
        agents=(codex/'AGENTS.md').read_text();self.assertTrue(agents.startswith('# Existing user rules\nKeep this line.'))
        self.assertEqual(agents.count('<!-- BEGIN THESIS WRITING CN -->'),1)
        self.assertTrue(run(*args,'--check')['verified'])

    def test_body_and_editorial_notes_stay_separate(self):
        body=self.base/'正文.txt';notes=self.base/'补充声明.txt';evidence=self.base/'证据.txt'
        body.write_text('估计系数为0.25。');notes.write_text('改动说明：只改文字。');evidence.write_text('估计系数0.25。')
        self.assertTrue(run(CHECKER,body,'--supplement',notes,'--evidence',evidence)['passed'])
        body.write_text('估计系数为0.25。详见补充声明.txt。')
        self.assertFalse(run(CHECKER,body,'--supplement',notes,expected=1)['passed'])


if __name__=='__main__':unittest.main()
