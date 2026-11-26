"""V7.3 deterministic bridge: approved narration + directed beats -> V7.2 JSON.
No model calls, network, renderer changes or external dependencies beyond V7.2.
Install next to render_v72.py. See v73_director_skill.md for semantic direction.
"""
from __future__ import annotations
import argparse
import copy
import json
import math
from pathlib import Path
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parent.parent
TREE = '3612e534fe0594ceed9538dae25ab1cd89816de7'


def require(ok, message):
    if not ok:
        raise ValueError(message)


def keys(obj, required, optional, where):
    require(isinstance(obj, dict), f'{where}: expected object')
    missing = set(required) - obj.keys()
    extra = obj.keys() - set(required) - set(optional)
    require(not missing, f'{where}: missing {sorted(missing)}')
    require(not extra, f'{where}: unsupported fields {sorted(extra)}')


def string(value, where, limit=5000):
    require(isinstance(value, str) and value == value.strip() and 0 < len(value) <= limit,
            f'{where}: expected nonempty trimmed string (max {limit})')
    return value


def number(value, low, high, where):
    require(type(value) in (int, float) and math.isfinite(value) and low <= value <= high,
            f'{where}: expected finite number in [{low}, {high}]')


def load(path):
    def unique(pairs):
        obj = {}
        for k, v in pairs:
            require(k not in obj, f'Duplicate JSON key {k}')
            obj[k] = v
        return obj
    return json.loads(path.read_text(encoding='utf-8-sig'), object_pairs_hook=unique)


def canonical(value):
    return json.dumps(value, indent=2, ensure_ascii=False, allow_nan=False) + '\n'


def build(brief):
    from render_v72 import validate, OBJECTS, MOTIONS, ENVIRONMENTS, EFFECTS, SOUNDS
    from v4_captions import norm
    keys(brief, ('schema','id','title','script','hooks','selected_hook','beats','publishing'),
         ('voice','speed','impact_words'), 'brief')
    require(type(brief['schema']) is int and brief['schema'] == 1, 'brief: expected schema 1')
    script = string(brief['script'], 'script')
    title = string(brief['title'], 'title', 100)
    hooks = brief['hooks']
    require(isinstance(hooks,list) and len(hooks)==5, 'Exactly five hook candidates required')
    for h in hooks: string(h, 'hook', 160)
    require(len(set(hooks))==5, 'Duplicate hooks')
    selected = brief['selected_hook']
    require(selected in hooks and script.startswith(selected), 'Selected hook must be one candidate and open the script verbatim')
    speed = brief.get('speed',1.0); number(speed,.85,1.15,'speed')
    beats = brief['beats']; require(isinstance(beats,list) and 2<=len(beats)<=12,'Expected 2–12 beats')
    scenes = []
    for i, beat in enumerate(beats,1):
        w = f'beat {i}'
        keys(beat, ('text','environment','action_word','hit_word','camera','objects','actors','sound','tension','effect'), (), w)
        s = copy.deepcopy(beat)
        text = string(s['text'],w+' text'); words = [norm(x) for x in text.split()]
        for field in ('action_word','hit_word'):
            word = string(s[field],w+' '+field,80)
            require(norm(word) and words.count(norm(word))==1, f'{w}: {field} must identify one unique spoken word')
        for f, allowed in [('environment',ENVIRONMENTS),('sound',SOUNDS),('effect',EFFECTS)]:
            require(isinstance(s[f],str) and s[f] in allowed, f'{w}: unsupported {f}')
        number(s['tension'],0,1,w+' tension')
        cam=s['camera']; keys(cam,('from',),('to','shake'),w+' camera')
        for c in (cam['from'],cam.get('to',cam['from'])):
            require(isinstance(c,list) and len(c)==3,w+' camera must be [x,y,zoom]')
            number(c[0],-1000,2500,w+' camera x'); number(c[1],-1000,2500,w+' camera y'); number(c[2],.65,2.5,w+' zoom')
        number(cam.get('shake',0),0,30,w+' shake')
        for group, limit in [('objects',8),('actors',4)]:
            require(isinstance(s[group],list) and len(s[group])<=limit,w+' invalid '+group)
            for j,o in enumerate(s[group]):
                loc=f'{w} {group}[{j}]'
                if group=='objects':
                    keys(o,('type','x','y'),('motion','scale','foreground','lines','after','open','view','beacon'),loc)
                    ty=o['type']; require(isinstance(ty,str) and ty in OBJECTS,loc+' unknown type')
                    require(o.get('motion','stopped' if ty=='clock' else 'static') in OBJECTS[ty],loc+' unknown motion')
                    for f, types in [('lines',{'board','monitor','phone'}),('after',{'board','monitor','phone'}),('open',{'train','door'}),('view',{'window'}),('beacon',{'equipment'})]:
                        require(f not in o or ty in types,loc+' unsupported '+f+' for '+ty)
                    for f in ('foreground','open','beacon'):
                        if f in o: require(type(o[f]) is bool,loc+' '+f+' must be boolean')
                    if 'view' in o: require(o['view'] in ('earth','stars'),loc+' window view must be earth or stars')
                    if ty in ('board','monitor','phone'):
                        for ls in (o.get('lines'),o.get('after',o.get('lines'))):
                            require(isinstance(ls,list) and 1<=len(ls)<=3,loc+' display lines missing')
                            for line in ls: string(line,loc+' display line',22)
                else:
                    keys(o,('x','y'),('scale','motion','to_x','to_y','to_scale','begin','finish','delay','target','look','visible_after','visible_delay'),loc)
                    motion=o.get('motion','idle'); require(motion in MOTIONS,loc+' unsupported motion')
                    for f in ('to_x','to_y','to_scale','begin','finish'):
                        require(f not in o or motion in ('walk','enter','recoil','run'),loc+' '+f+' only affects locomotion')
                    if 'target' in o: require(type(o['target']) is int,loc+' target must be an integer')
                    if 'look' in o: number(o['look'],-1,1,loc+' look')
                    if 'visible_after' in o: require(o['visible_after']=='action',loc+' only action visibility supported')
                    if 'visible_delay' in o:
                        require(o.get('visible_after')=='action',loc+' visible_delay needs visible_after')
                        number(o['visible_delay'],-2,2,loc+' visible_delay')
                    for f in ('to_x','to_y'):
                        if f in o: number(o[f],-1000,2500,loc+' '+f)
                    if 'to_scale' in o: number(o['to_scale'],.2,3,loc+' to_scale')
                    for f in ('begin','finish'):
                        if f in o: number(o[f],0,1,loc+' '+f)
                    if 'delay' in o: number(o['delay'],-2,2,loc+' delay')
                for f in ('x','y'): number(o[f],-1000,2500,loc+' '+f)
                number(o.get('scale',1),.2,3,loc+' scale')
        scenes.append(s)
    require(' '.join(s['text'] for s in scenes)==script,'Beat narration does not match approved script verbatim')
    impact=brief.get('impact_words',[])
    require(isinstance(impact,list) and len(impact)<=16,'impact_words: expected up to 16 words')
    spoken={norm(w) for w in script.split()}
    for w in impact:
        string(w,'impact word',40); require(norm(w) in spoken,'Impact word must occur in narration: '+w)
    publish=brief['publishing']; keys(publish,('title','description','tags','cover_brief'),(),'publishing')
    string(publish['title'],'publishing title',100); string(publish['description'],'description',5000); string(publish['cover_brief'],'cover brief',1000)
    require(isinstance(publish['tags'],list) and len(publish['tags'])<=15,'Expected up to 15 tags')
    for tag in publish['tags']: string(tag,'tag',80)
    story=dict(schema=1,id=brief['id'],title=title,voice=brief.get('voice','am_michael'),speed=speed,impact_words=impact,scenes=scenes)
    validate(story)  # actual approved renderer validator; no copied replacement
    return story


def score_hooks(brief, repo):
    """Execute the already reviewed hook scorer only, against the pinned tracked tree."""
    repo=repo.resolve()
    def git(*args):
        return subprocess.check_output(['git','-C',str(repo),*args],text=True,timeout=15).strip()
    require(git('rev-parse','HEAD^{tree}')==TREE,'YouTube repository tree differs from reviewed source')
    require(not git('status','--porcelain','--untracked-files=all'),'YouTube checkout is not clean; use a pristine reviewed copy')
    scorer=repo/'skills/yt-script/hookscore.py'
    require(scorer.is_file(),'Missing reviewed hook scorer')
    with tempfile.TemporaryDirectory() as d:
        p=Path(d)/'hooks.txt'; p.write_text('\n'.join(brief['hooks'])+'\n',encoding='utf8')
        raw=subprocess.check_output([sys.executable,'-I','-B','-X','utf8',str(scorer),'--json',str(p)],text=True,encoding='utf8',timeout=15)
    result=json.loads(raw)
    require(isinstance(result,list) and len(result)==5,'Unexpected hook score result')
    return result


def write_new(path, content):
    if path.exists():
        require(path.read_text(encoding='utf8')==content,f'Refusing to overwrite different file: {path}')
        return
    path.parent.mkdir(parents=True,exist_ok=True)
    with path.open('x',encoding='utf8',newline='\n') as f: f.write(content)


def selftest(brief):
    story=build(brief)
    def bad(label, mutator):
        x=copy.deepcopy(brief); mutator(x)
        try: build(x)
        except (ValueError, TypeError, KeyError) as e: print(f'PASS reject {label}: {e}')
        else: raise AssertionError(f'Accepted invalid {label}')
    bad('unknown environment',lambda x:x['beats'][0].update(environment='underwater'))
    bad('unsupported object',lambda x:x['beats'][0]['objects'][0].update(type='monster'))
    bad('unknown property',lambda x:x['beats'][0].update(custom_animation='fly'))
    bad('changed narration',lambda x:x.update(script=x['script']+' extra.'))
    bad('missing trigger',lambda x:x['beats'][0].update(hit_word='absentword'))
    bad('invalid interaction',lambda x:x['beats'][0]['actors'][0].update(motion='grab',target=999))
    bad('unknown actor field',lambda x:x['beats'][0]['actors'][0].update(costume='blue'))
    print(f'PASS valid: {story["id"]}, {len(story["scenes"])} scenes; 7 invalid cases rejected')


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('brief',type=Path); p.add_argument('--root',type=Path,default=ROOT)
    p.add_argument('--repo',type=Path,help='Pristine pinned upstream checkout; optional for hook scoring')
    mode=p.add_mutually_exclusive_group(); mode.add_argument('--check',action='store_true'); mode.add_argument('--self-test',action='store_true')
    a=p.parse_args(); brief=load(a.brief); story=build(brief)
    if a.self_test: selftest(brief); return
    if a.check: print(f'VALID: {story["id"]}, {len(story["scenes"])} scenes'); return
    metadata=dict(schema=1,id=story['id'],**brief['publishing'],hooks=brief['hooks'],selected_hook=brief['selected_hook'],hook_scores=score_hooks(brief,a.repo) if a.repo else None,hook_score_note='Heuristic only; not a virality prediction. Null means scoring was not run.')
    out=a.root/'stories'/f'{story["id"]}.json'; meta=out.with_suffix('.publishing.json')
    # Preflight both paths before writing either; do not replace approved stories.
    for path, value in ((out,story),(meta,metadata)):
        if path.exists(): require(path.read_text(encoding='utf8')==canonical(value),f'Refusing to overwrite different file: {path}')
    write_new(out,canonical(story)); write_new(meta,canonical(metadata))
    print('Production JSON:',out); print('Publishing JSON:',meta)
    if not a.repo: print('Hook scoring skipped: pass --repo to the reviewed checkout before first preparation.')
    print(f'Preview: python engine\\render_v72.py stories\\{out.name} --preview')


if __name__=='__main__':
    try: main()
    except (ValueError,TypeError,KeyError,OSError,subprocess.SubprocessError) as exc:
        print('V7.3:',exc,file=sys.stderr); sys.exit(2)
