#!/usr/bin/env python3
"""Install Thesis Writing CN for this user, preserving personal manuals and memory."""
from __future__ import annotations
import argparse
from datetime import datetime,timezone
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile

HERE=Path(__file__).resolve().parent
NAMES=['thesis-triad','triad-benchmark','triad-write','triad-blind-review','triad-revise']
BEGIN='<!-- BEGIN THESIS WRITING CN -->'
END='<!-- END THESIS WRITING CN -->'


def digest(path):return hashlib.sha256(path.read_bytes()).hexdigest()


def verify_package():
    manifest=json.loads((HERE/'MANIFEST.json').read_text(encoding='utf-8'))
    for name,value in manifest['files'].items():
        path=(HERE/name).resolve()
        if not path.is_relative_to(HERE) or path.is_symlink() or digest(path)!=value:
            raise ValueError('Package integrity check failed: '+name)
    return manifest['version']


def choose_skills(codex_home,explicit):
    if explicit:return explicit.expanduser().resolve()
    candidates=[codex_home/'skills',Path.home()/'.agents/skills']
    existing=[p for p in candidates if any((p/n/'SKILL.md').is_file() for n in NAMES)]
    if len(existing)>1:raise ValueError('Multiple active installs found; specify --skills-dir and remove the unwanted copy deliberately.')
    if existing:return existing[0]
    # Keep the user's established discovery location; a fresh environment uses .agents.
    for p in [Path.home()/'.agents/skills',codex_home/'skills']:
        if p.is_dir():return p
    return Path.home()/'.agents/skills'


def guidance(skills,shared):
    return f'''{BEGIN}
## Thesis Writing CN 论文工作流

用户最新明确要求优先于旧技能默认和历史同级偏好；与更高优先级指令及实际权限一致。

- 论文段落/章节新写、修改、润色使用 `{skills}/triad-write/SKILL.md`；范文拆解更新使用 `triad-benchmark`，七维盲审使用 `triad-blind-review`，根据已采纳意见与补证修订使用 `triad-revise`。多步任务用 `{skills}/thesis-triad/SKILL.md`。显式选择其他技能时保留选择，相关论文服务仍遵守下列硬约束。
- 三册唯一有效位置为 `{shared}/manuals/`，分别读取，不合并、不在子技能中复制。用户自己的范文来自上传、粘贴或明确指定，提炼后存入 `{shared}/memory/`，不使用维护者私人范文、不自动上传记忆。
- 实质研究内容100%依据用户提供的原始素材，绝不编造、估算或篡改。裁决顺序：原始素材与方法准确性 > 理论手册任务边界与技巧手册六条法则 > 对标手册句式习惯与体量。
- 纯净论文正文与同级 `补充声明.txt` 严格物理隔离，包括聊天输出。正文不出现、提及或暗示说明、缺口、检查清单或该文件存在。对标待建时先用静态两册，不预造风格。
- 盲审用不继承写作历史的独立上下文并覆盖七维；角色重置不等于清除上下文。保留人工终审。只审阅不自动改稿，写作不自动补做实证；章节顺序自由。
- Word/PDF、文献、表格及统计分析复用当前可用技能；非论文任务不被接管。详细边界见 `{shared}/references/delivery-contract.md` 和 `integration-contract.md`。
{END}'''


def atomic(path,data):
    path.parent.mkdir(parents=True,exist_ok=True)
    fd,name=tempfile.mkstemp(prefix='.'+path.name+'.',dir=path.parent)
    temp=Path(name)
    try:
        with os.fdopen(fd,'wb') as f:f.write(data);f.flush();os.fsync(f.fileno())
        temp.chmod(path.stat().st_mode & 0o777 if path.exists() else 0o600)
        os.replace(temp,path)
    finally:
        if temp.exists():temp.unlink()


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--codex-home',type=Path,default=Path(os.environ.get('CODEX_HOME',str(Path.home()/'.codex'))))
    p.add_argument('--skills-dir',type=Path)
    p.add_argument('--check',action='store_true',help='Verify an existing install without changing files.')
    args=p.parse_args()
    if sys.version_info<(3,10):p.exit(2,'Python 3.10 or newer is required.\n')
    if os.name=='nt':p.exit(2,'This version targets macOS/Linux. Run it inside WSL on Windows.\n')
    try:
        version=verify_package()
        codex_home=args.codex_home.expanduser().resolve()
        skills=choose_skills(codex_home,args.skills_dir)
        shared=skills.parent/'resources/thesis-triad'
        if any(p.is_symlink() for p in [skills,shared,codex_home/'AGENTS.md']):raise ValueError('Installation targets must not be symlinks.')
        if args.check:
            for n in NAMES:
                if not (skills/n/'SKILL.md').is_file():raise ValueError('Missing installed skill: '+n)
            result=subprocess.run([sys.executable,'-B',str(skills/'thesis-triad/scripts/manage_manuals.py'),'verify'],capture_output=True,text=True,check=True)
            print(json.dumps({'verified':True,'version':version,'skills_dir':str(skills),'shared_store':json.loads(result.stdout)},ensure_ascii=False,indent=2));return
        codex_home.mkdir(parents=True,exist_ok=True)
        backup=codex_home/'backups/thesis_writing_cn'/datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ')
        backup.mkdir(parents=True)
        agents=codex_home/'AGENTS.md';old_agents=agents.read_bytes() if agents.exists() else None
        old_text=(old_agents or b'').decode('utf-8')
        block=guidance(skills,shared)
        pattern=re.escape(BEGIN)+r'.*?'+re.escape(END)
        if len(re.findall(pattern,old_text,re.S))>1:raise ValueError('Duplicate managed guidance blocks; reconcile them first.')
        new_text=re.sub(pattern,lambda _:block,old_text,flags=re.S) if BEGIN in old_text else old_text.rstrip()+'\n\n'+block+'\n'
        if old_agents is not None:(backup/'AGENTS.md').write_bytes(old_agents)
        targets={skills/n:HERE/'skills'/n for n in NAMES};targets[shared]=HERE/'resources/thesis-triad'
        for dest in targets:
            if dest.exists() and not dest.is_dir():raise ValueError('Expected a directory: '+str(dest))
        created=[];moved=[]
        with tempfile.TemporaryDirectory(prefix='thesis-writing-cn-') as scratch:
            stage=Path(scratch)
            for i,(dest,source) in enumerate(targets.items()):
                prepared=stage/str(i);shutil.copytree(source,prepared,ignore=shutil.ignore_patterns('__pycache__','*.pyc'))
                if dest==shared and dest.exists():
                    # These are the recipient's data, never the maintainer's starter assets.
                    for part in ['manuals','provenance','memory']:
                        if (dest/part).exists():shutil.copytree(dest/part,prepared/part,dirs_exist_ok=True)
                    registry=prepared/'provenance/manual-versions.json';data=json.loads(registry.read_text());data['bundle_version']=version
                    registry.write_text(json.dumps(data,ensure_ascii=False,indent=2)+'\n')
                (prepared/'provenance').mkdir(exist_ok=True) if dest==shared else None
                if dest==shared:(prepared/'provenance/.manuals.lock').touch(exist_ok=True)
            try:
                for i,dest in enumerate(targets):
                    dest.parent.mkdir(parents=True,exist_ok=True)
                    if dest.exists():
                        old=backup/('shared' if dest==shared else dest.name);shutil.move(str(dest),old);moved.append((dest,old))
                    shutil.move(str(stage/str(i)),dest);created.append(dest)
                result=subprocess.run([sys.executable,'-B',str(skills/'thesis-triad/scripts/manage_manuals.py'),'verify'],capture_output=True,text=True,check=True)
                atomic(agents,new_text.encode('utf-8'))
            except BaseException:
                for dest in reversed(created):shutil.rmtree(dest)
                for dest,old in reversed(moved):shutil.move(str(old),dest)
                if old_agents is None:agents.unlink(missing_ok=True)
                else:atomic(agents,old_agents)
                raise
        state={'version':version,'skills_dir':str(skills),'shared_resources':str(shared),'backup':str(backup),'installed_at':datetime.now(timezone.utc).isoformat()}
        atomic(codex_home/'thesis_writing_cn-install.json',(json.dumps(state,ensure_ascii=False,indent=2)+'\n').encode())
        print(json.dumps({'installed':True,**state,'next':'Use $triad-write or $thesis-triad in Codex. Your own reference memory starts empty and remains local.'},ensure_ascii=False,indent=2))
    except (OSError,ValueError,KeyError,subprocess.CalledProcessError) as ex:
        p.exit(2,'Install error: '+str(ex)+'\n')


if __name__=='__main__':main()
