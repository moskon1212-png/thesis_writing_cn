#!/usr/bin/env python3
"""Check physical separation and editorial leakage; not a proof of research correctness."""
import argparse
import json
import re
from pathlib import Path
import xml.etree.ElementTree as ET
import zipfile

W={'w':'http://schemas.openxmlformats.org/wordprocessingml/2006/main'}
LEAKS=[r'补充声明',r'【(?:待补充|待核实|待确认|存疑)[^】]*】',r'\[(?:TODO|TBD|待补充|待核实)[^\]]*\]',
       r'\b(?:TODO|TBD)\b',r'(?m)^\s*(?:#{1,6}\s*)?(?:组织思路|改动说明|自查清单|待补充事项|素材缺口|审稿意见逐条修改对照表|人工终审逻辑核查清单)\s*[:：]?\s*$',
       r'(?:以下|下面)是.{0,15}(?:修改|润色|定稿).{0,8}正文',r'请(?:补充|核实|确认).{0,15}(?:数据|文献|结果|系数)',r'\[(?:INSERT|CITATION NEEDED)[^\]]*\]']
NUMBER=re.compile(r'(?<![\d.])[-+−]?\d+(?:\.\d+)?(?:[eE][-+]?\d+)?%?')


def text_from(path):
    suffix=path.suffix.lower()
    if suffix in ['.txt','.md','.tex']:
        return path.read_text(encoding='utf-8'),[]
    if suffix!='.docx':
        raise ValueError('Supported: TXT, Markdown, TeX or DOCX. Use the existing PDF skill to extract and inspect PDF separately.')
    warnings=[];parts=[]
    with zipfile.ZipFile(path) as z:
        for name in z.namelist():
            if not name.startswith('word/') or not name.endswith('.xml'):
                continue
            if not any(t in name for t in ['document.xml','header','footer','footnotes','endnotes','comments']):
                continue
            tree=ET.fromstring(z.read(name))
            if tree.findall('.//w:ins',W) or tree.findall('.//w:del',W):
                warnings.append('DOCX contains tracked revisions; final body must be accepted and clean.')
            if tree.findall('.//w:comment',W):
                warnings.append('DOCX contains comments; move editorial comments outside the final body.')
            parts.extend(''.join(t.text or '' for t in p.findall('.//w:t',W)) for p in tree.findall('.//w:p',W))
    return '\n'.join(parts),warnings


def numbers(text):
    return {m.group(0).replace('−','-').lstrip('+') for m in NUMBER.finditer(text)}


def check(body,supplement,evidence):
    body=body.resolve(strict=True);supplement=supplement.resolve(strict=True)
    issues=[]
    if body==supplement or body.samefile(supplement):issues.append('Body and supplement must be distinct physical files.')
    if body.parent!=supplement.parent:issues.append('补充声明.txt must be in the same directory as the body.')
    if supplement.name!='补充声明.txt':issues.append('The separate supplement must be named 补充声明.txt.')
    text,warnings=text_from(body);issues.extend(warnings)
    if not text.strip():issues.append('No supported manuscript body could be extracted.')
    if not supplement.read_text(encoding='utf-8').strip():issues.append('The separate supplement is empty.')
    for pattern in LEAKS:
        found=re.search(pattern,text,re.I)
        if found:issues.append('Possible editorial leakage in body: '+found.group(0))
    alignment={'performed':bool(evidence),'method':'lexical numeric tokens only; does not verify attribution, units, sign semantics, inference or truth'}
    if evidence:
        source='\n'.join(text_from(Path(p).resolve(strict=True))[0] for p in evidence)
        unknown=sorted(numbers(text)-numbers(source))
        alignment['body_numbers_not_found_in_supplied_evidence']=unknown
        if unknown:issues.append('Numeric tokens not present in supplied evidence: '+', '.join(unknown))
    return {'passed':not issues,'body':str(body),'supplement':str(supplement),'issues':issues,
            'numeric_alignment':alignment,'remaining_human_checks':['Claims and evidence refer to the same objects, units, periods and models.','No unsupported factual or causal claim was introduced.','Independent review and author final reading when required.']}


def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('body',type=Path)
    p.add_argument('--supplement',required=True,type=Path);p.add_argument('--evidence',action='append',type=Path,default=[])
    args=p.parse_args()
    try:result=check(args.body,args.supplement,args.evidence)
    except (OSError,ValueError,ET.ParseError,zipfile.BadZipFile) as ex:p.exit(2,str(ex)+'\n')
    print(json.dumps(result,ensure_ascii=False,indent=2));raise SystemExit(0 if result['passed'] else 1)


if __name__=='__main__':main()
