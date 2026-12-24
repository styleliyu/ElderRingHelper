"""Match original dialogue to uniquely identified guide sections, without guessing stages.

Downloaded pages and generated proprietary text remain in ignored artifacts.
Exact long-text matches establish a guide section, not event-flag semantics.
"""
from __future__ import annotations
import argparse
from concurrent.futures import ThreadPoolExecutor
import hashlib
import html
import json
from pathlib import Path
import re
import urllib.parse
import urllib.request
from threading import Event

from elden_rag.storage import DetailReadOnlyRepository


def normalized(text: str) -> str:
    return ''.join(re.findall(r'[\u3400-\u9fffA-Za-z0-9]', html.unescape(text)))


def guide_sections(text: str) -> list[tuple[str, str]]:
    parts = re.split(r'(?m)^={2,5}\s*(.*?)\s*={2,5}\s*$', text)
    return [(re.sub(r"'''?|<[^>]+>", '', parts[i]).strip(), normalized(parts[i+1])) for i in range(1,len(parts)-1,2)]


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--root', type=Path, required=True)
    parser.add_argument('--input', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--cache', type=Path, required=True)
    args = parser.parse_args()
    if args.output.exists():
        raise FileExistsError('Choose a new output candidate')
    args.cache.mkdir(parents=True, exist_ok=True)
    content = json.loads(args.input.read_text(encoding='utf-8'))
    with DetailReadOnlyRepository.open_current(args.root) as repo:
        entities = {e['entity_id']: e for e in repo.iter_entities()}
    profiles = json.loads(Path('config/character_biography_reviews.json').read_text(encoding='utf-8'))['profiles']
    titles = {}
    for row in content:
        if row['section']['kind'] == 'dialogue_archive':
            eid = row['entity_id']
            titles[eid] = entities[eid].get('name_zh') or ''
    for profile in profiles:
        if profile.get('source_url', '').startswith('https://wiki.biligame.com/eldenring/'):
            for eid in profile['ids']:
                if eid in titles:
                    titles[eid] = urllib.parse.unquote(profile['source_url'].rsplit('/',1)[-1])

    stop_requests = Event()
    def fetch(title: str) -> tuple[str, dict]:
        path = args.cache / (hashlib.sha256(title.encode()).hexdigest()[:20]+'.json')
        if path.exists():
            return title, json.loads(path.read_text(encoding='utf-8'))
        if stop_requests.is_set():
            return title, {'fetch_error': 'source_unavailable_request_stopped'}
        params = urllib.parse.urlencode({'action':'parse','page':title,'prop':'wikitext','format':'json','redirects':1})
        try:
            req=urllib.request.Request('https://wiki.biligame.com/eldenring/api.php?'+params,headers={'User-Agent':'ElderRingHelper local research/1.0'})
            with urllib.request.urlopen(req,timeout=25) as response:
                result=json.load(response)
        except Exception as exc:
            code = getattr(exc, 'code', None)
            result={'fetch_error':type(exc).__name__, 'http_status':code}
            if code in {403, 429, 567}:
                stop_requests.set()
        path.write_text(json.dumps(result,ensure_ascii=False),encoding='utf-8')
        return title,result
    with ThreadPoolExecutor(max_workers=3) as pool:
        pages=dict(pool.map(fetch, sorted(set(titles.values())-{''})))
    report=[]
    for row in content:
        section=row['section']
        if section['kind']!='dialogue_archive':
            continue
        title=titles[row['entity_id']]
        page=pages.get(title,{}).get('parse',{})
        sections=guide_sections(page.get('wikitext',{}).get('*',''))
        assigned=0
        for dialogue in section['data']['conversations']:
            anchors=[normalized(line['text']) for line in dialogue['lines'] if len(normalized(line['text']))>=12]
            matches={name for name,body in sections if any(anchor in body for anchor in anchors)}
            if len(matches)!=1:
                continue
            name=next(iter(matches))
            if name in {'对话','人物对白','相关对话','对白','简介','台词','对话文本','其他','支线任务','任务流程'}:
                continue
            # Require multiple original lines or one substantial unique quotation.
            matching_body=next(body for heading,body in sections if heading==name)
            hits=[a for a in anchors if a in matching_body]
            if len(hits)<2 and not any(len(a)>=25 for a in hits):
                continue
            dialogue['scene_title']=name
            source={'source_id':'bwiki_dialogue_context','kind':'fact','url':'https://wiki.biligame.com/eldenring/'+urllib.parse.quote(page.get('title',title)),
                    'revision':str(page.get('revid','')), 'usage_restrictions':'仅采用段落标题建立对白上下文；原文来自本地游戏。'}
            dialogue['field_evidence'].append({'evidence_id':'guide-context:'+dialogue['dialogue_link_id'],'field_path':'scene_title','level':'guide','source_refs':[source]})
            if source not in section['source_refs']:
                section['source_refs'].append(source)
            assigned+=1
        report.append({'entity_id':row['entity_id'],'page':title,'page_found':bool(page),'contextual_scenes':assigned,'total_scenes':len(section['data']['conversations'])})
    args.output.parent.mkdir(parents=True,exist_ok=True)
    args.output.write_text(json.dumps(content,ensure_ascii=False),encoding='utf-8')
    args.output.with_suffix('.coverage.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
    print(json.dumps({'characters_checked':len(report),'pages_found':sum(r['page_found'] for r in report),'characters_with_context':sum(r['contextual_scenes']>0 for r in report),'contextual_scenes':sum(r['contextual_scenes'] for r in report)}))


if __name__=='__main__':
    main()
