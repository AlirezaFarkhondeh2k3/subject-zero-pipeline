"""Offline editorial helpers. No model, scraping or fabricated performance data."""
from __future__ import annotations
import copy, json, subprocess, sys, tempfile
from collections import Counter
from datetime import datetime
from pathlib import Path
from urllib.parse import urlsplit
from v74_contract import fields, check, string, ident, number, array, choice, load, validate, CATALOG, LIMITS
from v74_media import canonical
from v4_cache import digest

DIRECTION=Path(__file__).with_name('v76_direction.json')
SCORER_COMMIT='a2feb2104981a375ffd4f87ee04f4f5344ac43c6'
SCORER_TREE='3612e534fe0594ceed9538dae25ab1cd89816de7'
SCORER_FILES={
    'hookscore.py':'70e53442f72bf52a1ee5da3dc8d6af8e4618766bbaac40e72e9d0035e9502d93',
    'hooks.json':'aaca94a00ab265be1ae922bd5ff4c1fce181336f61a70c3c4c24bdf1ff1df204',
}
ROOT_FIELDS=('schema','id','title','script','hooks','selected_hook','beats','publishing')
OPTIONAL=('voice','speed','impact_words','research_refs','idea_id','editorial_notes','unsupported')
COMMON=('id','text','action_word','hit_word')

def need(ok,p,msg,code='INVALID_VALUE'):check(ok,code,p,msg)

def requirements(scene, reqs, p):
    array(reqs,1,64,p); seen=set(); result=[]
    groups={k:{e['id']:e for e in scene.get(k,[])} for k in ('actors','objects','events')}
    for i,r in enumerate(reqs):
        q=f'{p}/{i}';fields(r,('id','kind'),('actor','other','object','event','note'),q)
        ident(r['id'],q+'/id');need(r['id'] not in seen,q+'/id','Duplicate requirement ID','DUPLICATE_ID');seen.add(r['id'])
        choice(r['kind'],('show_actor','show_object','depict_event'),q+'/kind','UNSUPPORTED_REQUIREMENT')
        required={'show_actor':{'actor'},'show_object':{'object'},'depict_event':{'event'}}[r['kind']]
        actual=set(r)-{'id','kind','note'}
        need(required<=actual and (r['kind']=='depict_event' or actual==required),q,'Missing or extraneous requirement reference','BAD_REFERENCE')
        if 'note' in r:string(r['note'],q+'/note',1000)
        for k,g in [('actor','actors'),('other','actors'),('object','objects'),('event','events')]:
            if k in r:ident(r[k],q+'/'+k);need(r[k] in groups[g],q+'/'+k,'Unknown local reference','BAD_REFERENCE')
        if r['kind']=='depict_event':
            event=groups['events'][r['event']]
            for k in ('actor','other','object'):
                if k in r:need(event.get(k)==r[k],q+'/'+k,'Requirement disagrees with event','BAD_REFERENCE')
        result.append(dict(scene=scene['id'],**r,status='authored',visibility='owner_review'))
    return result

def resolve_template(beat,p,config):
    d=beat['direction'];q=p+'/direction'
    fields(d,('template','environment','participants','objects','events'),('detail','incoming','sound','tension','effect'),q)
    choice(d['template'],config['templates'],q+'/template');choice(d['environment'],config['environments'],q+'/environment')
    spec=config['templates'][d['template']];env=config['environments'][d['environment']]
    scene={k:copy.deepcopy(beat[k]) for k in COMMON};scene['environment']=d['environment'];scene['events']=copy.deepcopy(d['events'])
    for src,dest in [('participants','actors'),('objects','objects')]:
        group=d[src];array(group,*spec[dest+'_count'],q+'/'+src); resolved=[];used=set()
        for i,entity in enumerate(group):
            loc=f'{q}/{src}/{i}';need(isinstance(entity,dict),loc,'Expected entity object','INVALID_TYPE');e=copy.deepcopy(entity)
            if 'slot' in e:
                slot=e.pop('slot');choice(slot,spec[dest+'_slots'],loc+'/slot','UNSUPPORTED_SLOT');need(slot not in used,loc+'/slot','Slot already used','DUPLICATE_SLOT');used.add(slot)
                need('x' not in e and 'y' not in e,loc,'Use slot or explicit x/y, not both');defaults=env[dest][slot]
                if dest=='objects':need(e.get('type') in defaults['types'],loc+'/type','Object type incompatible with slot','UNSUPPORTED_SLOT')
                for k,v in defaults.items():
                    if k!='types':e.setdefault(k,v)
            else:need('x' in e and 'y' in e,loc,'Explicit x and y or named slot required')
            resolved.append(e)
        scene[dest]=resolved
    def focal(e,actor=False):return [e['x'],e['y']-(313*e.get('scale',1) if actor else 0)]
    t=d['template']; a=scene['actors'];o=scene['objects'];z=spec['zoom']
    # Validate geometry values before using them to author a camera.
    for group in (a,o):
        for e in group:
            for k in ('x','y'):number(e[k],LIMITS['coordinate'],q+'/'+k)
            number(e.get('scale',1),LIMITS['scale'],q+'/scale')
    if t=='reaction':cam=dict(mode='static',**{'from':[*focal(a[0],True),z]})
    elif t=='prop_reveal':cam=dict(mode='static',**{'from':[*focal(o[0]),z]})
    elif t=='approach':cam=dict(mode='track',target=a[0]['id'],**{'from':[0,-180*a[0].get('scale',1),z]})
    elif t=='exchange':cam=dict(mode='static',**{'from':[(a[0]['x']+a[1]['x'])/2,(a[0]['y']+a[1]['y'])/2-200,z]})
    else:cam=dict(mode='static',**{'from':[*env['wide_center'],z]})
    scene['camera']=cam
    for k in ('detail','sound','tension','effect'):
        if k in d:scene[k]=copy.deepcopy(d[k])
    if 'incoming' in d:scene['transition']=copy.deepcopy(d['incoming'])
    return scene

def compile_brief(brief):
    fields(brief,ROOT_FIELDS,OPTIONAL,'');need(type(brief['schema']) is int and brief['schema']==2,'/schema','Expected schema 2; legacy check uses V7.3','UNSUPPORTED_SCHEMA')
    ident(brief['id'],'/id');string(brief['title'],'/title',100);string(brief['script'],'/script',5000)
    hooks=brief['hooks'];array(hooks,5,5,'/hooks')
    for i,h in enumerate(hooks):string(h,f'/hooks/{i}',160)
    need(len(set(hooks))==5,'/hooks','Duplicate hooks');selected=brief['selected_hook'];string(selected,'/selected_hook',160)
    script=brief['script'];need(selected in hooks and script.startswith(selected) and (len(script)==len(selected) or not selected[-1].isalnum() or not script[len(selected)].isalnum()),'/selected_hook','Selected hook must open script verbatim on a token boundary')
    array(brief.get('unsupported',[]),0,64,'/unsupported')
    for i,u in enumerate(brief.get('unsupported',[])):
        fields(u,('requirement','reason'),(),f'/unsupported/{i}');string(u['requirement'],f'/unsupported/{i}/requirement',500);string(u['reason'],f'/unsupported/{i}/reason',1000)
        need(False,f'/unsupported/{i}',u['requirement']+': '+u['reason'],'UNSUPPORTED_REQUIREMENT')
    refs=brief.get('research_refs',[]);array(refs,0,100,'/research_refs')
    for i,x in enumerate(refs):ident(x,f'/research_refs/{i}')
    need(len(set(refs))==len(refs),'/research_refs','Duplicate research references')
    if 'idea_id' in brief:ident(brief['idea_id'],'/idea_id')
    if 'editorial_notes' in brief:string(brief['editorial_notes'],'/editorial_notes',5000)
    pub=brief['publishing'];fields(pub,('title','description','tags','cover_brief'),(),'/publishing')
    for k,n in [('title',100),('description',5000),('cover_brief',1000)]:string(pub[k],'/publishing/'+k,n)
    array(pub['tags'],0,15,'/publishing/tags')
    for i,t in enumerate(pub['tags']):string(t,f'/publishing/tags/{i}',80)
    config=load(DIRECTION);beats=brief['beats'];array(beats,2,12,'/beats');scenes=[];intents=[];modes=[]
    for i,b in enumerate(beats):
        p=f'/beats/{i}';need(isinstance(b,dict),p,'Expected beat object','INVALID_TYPE')
        if 'direction' in b:
            fields(b,(*COMMON,'direction','requirements'),(),p);s=resolve_template(b,p,config);modes.append(b['direction']['template'])
        else:
            fields(b,(*COMMON,'environment','camera','actors','objects','requirements'),('effect','tension','sound','events','transition','detail','reset_entities'),p);s=copy.deepcopy({k:v for k,v in b.items() if k!='requirements'});modes.append('explicit')
        scenes.append(s)
    story=dict(schema=2,id=brief['id'],title=brief['title'],voice=brief.get('voice','am_michael'),speed=brief.get('speed',1),impact_words=copy.deepcopy(brief.get('impact_words',[])),scenes=scenes)
    validate(story);need(' '.join(s['text'] for s in scenes)==script,'/script','Beat narration differs verbatim')
    for i,(s,b,mode) in enumerate(zip(scenes,beats,modes)):
        p=f'/beats/{i}/requirements';r=requirements(s,b['requirements'],p)
        if mode!='explicit':
            spec=config['templates'][mode];need(set(spec['required_kinds'])<={x['kind'] for x in r},p,'Template requires '+', '.join(spec['required_kinds']),'MISSING_REQUIREMENT')
            if mode=='prop_reveal':need(any(x['kind']=='show_object' and x['object']==s['objects'][0]['id'] for x in r),p,'Evidence insert must declare its focal object','MISSING_REQUIREMENT')
            if mode in ('approach','exchange'):
                expected={'walk','run'} if mode=='approach' else {'handoff'};events={x['id']:x for x in s['events']}; depicted=[events[x['event']] for x in r if x['kind']=='depict_event' and events[x['event']]['kind'] in expected]
                if mode=='approach':depicted=[e for e in depicted if e['actor']==s['actors'][0]['id']]
                else:depicted=[e for e in depicted if {e['actor'],e['other']}=={a['id'] for a in s['actors']} and any(x['kind']=='show_object' and x['object']==e['object'] for x in r)]
                need(bool(depicted),p,'Template requires a depicted '+ '/'.join(sorted(expected))+' matching the focal participants and props','MISSING_REQUIREMENT')
        intents.extend(r)
    report=dict(schema=1,recipe='v76a_1',production_sha256=canonical(story),direction_config_sha256=digest(DIRECTION),beat_modes=modes,requirements=intents,unsupported=[],review='Authored references validated; physical timing, visibility and semantic fidelity require render and owner review.')
    publishing=dict(**copy.deepcopy(pub),selected_hook=selected,hooks=copy.deepcopy(hooks),hook_scores=None,hook_score_status='skipped',hook_score_provenance=None,research_refs=refs,research_provenance=None)
    return story,publishing,report


TEXT_DISPLAYS = {'monitor', 'board', 'phone'}
PHYSICAL_MOTIONS = {'walk', 'enter', 'run', 'sit', 'fall', 'hide', 'grab', 'interact'}


def shot_structure(story):
    """Coarse composition sequence, independent of plot text, names and setting."""
    return tuple(
        (scene['camera']['mode'], round(scene['camera']['from'][2], 1),
         len(scene['actors']), tuple(sorted(obj['type'] for obj in scene['objects'])))
        for scene in story['scenes']
    )


def creative_review(story, direction, comparisons=()):
    """Surface patterns for editorial review without changing any approval evidence."""
    scenes = story['scenes']
    structure = shot_structure(story)
    monitor_led, text_led, physical = [], [], []
    required_objects = {}
    for req in direction['requirements']:
        if req['kind'] == 'show_object':
            required_objects.setdefault(req['scene'], set()).add(req['object'])

    for scene in scenes:
        scene_id = scene['id']
        props = required_objects.get(scene_id, set())
        evidence = [obj for obj in scene['objects'] if obj['id'] in props]
        display_text = [obj for obj in evidence if obj['type'] in TEXT_DISPLAYS
                        and (obj.get('lines') or obj.get('after'))]
        if any(obj['type'] == 'monitor' for obj in display_text):
            monitor_led.append(scene_id)
        if display_text and len(display_text) == len(evidence):
            text_led.append(scene_id)
        moving_props = any(obj['type'] not in TEXT_DISPLAYS and 'motion' in obj
                           and obj['motion'] != CATALOG['objects'][obj['type']]['baseline']
                           for obj in scene['objects'])
        if (moving_props or any(event['kind'] != 'react' for event in scene.get('events', []))
                or any(actor.get('motion') in PHYSICAL_MOTIONS for actor in scene['actors'])):
            physical.append(scene_id)

    findings = []
    def flag(code, scene_ids, message):
        findings.append(dict(code=code, scenes=scene_ids, message=message))

    monitor_heavy = len(monitor_led) >= 3 and len(monitor_led) * 3 >= len(scenes) * 2
    if monitor_heavy:
        flag('MONITOR_DEPENDENCE', monitor_led,
             'Text-bearing monitors recur as required evidence. Review which clues could be conveyed through staging or consequences.')
    counts = Counter(structure)
    repeated = [scene['id'] for scene, shot in zip(scenes, structure)
                if counts[shot] >= 3 and counts[shot] * 2 >= len(scenes)]
    matches = sorted({other['id'] for other in comparisons
                      if other['id'] != story['id'] and len(scenes) >= 3
                      and shot_structure(other) == structure})
    if repeated:
        flag('REPEATED_COMPOSITION', repeated,
             'The same coarse composition dominates. Review what each shot needs the audience to see.')
    if matches:
        flag('REUSED_SHOT_SEQUENCE', [scene['id'] for scene in scenes],
             'The coarse shot sequence matches another brief. Review whether the new episode needs different staging.')
    if (monitor_heavy or repeated or matches) and len(physical) * 4 <= len(scenes):
        flag('LITTLE_PHYSICAL_PROGRESSION', [scene['id'] for scene in scenes if scene['id'] not in physical],
             'A recurring visual pattern has little authored physical change. Review whether staging shows the consequences of the character’s choices.')
    bookends = [scenes[0], scenes[-1]]
    if all(scene['id'] in text_led and scene['id'] not in physical
           and len(scene['actors']) <= 1 for scene in bookends):
        flag('TEXT_LED_BOOKENDS', [scene['id'] for scene in bookends],
             'Both the opening and ending rely on text-bearing props as the only required object evidence. Check what viewers can infer before reading.')
    return dict(findings=findings, matching_episode_ids=matches, monitor_evidence_scenes=monitor_led,
                physical_action_scenes=physical)

def score(brief,publishing,repo):
    if repo is None:return publishing
    repo=Path(repo).resolve()
    def git(*a):return subprocess.check_output(['git','-C',str(repo),*a],text=True,timeout=15).strip()
    revision=git('rev-parse','HEAD','HEAD^{tree}').splitlines()
    need(revision==[SCORER_COMMIT,SCORER_TREE],'/hooks','Unreviewed repository commit or tree','HOOK_SCORER_UNAVAILABLE')
    need(not git('status','--porcelain','--untracked-files=all'),'/hooks','Repository is not clean','HOOK_SCORER_UNAVAILABLE')
    directory=repo/'skills/yt-script'
    hooks=brief['hooks']
    need(all(h.splitlines()==[h] for h in hooks),'/hooks','Each scored hook must occupy one line','HOOK_SCORER_UNAVAILABLE')
    with tempfile.TemporaryDirectory() as tmp:
        sandbox=Path(tmp)
        for name, expected in SCORER_FILES.items():
            source=directory/name
            need(source.is_file(),'/hooks',f'Reviewed file missing: {name}','HOOK_SCORER_UNAVAILABLE')
            verified=sandbox/name;verified.write_bytes(source.read_bytes())
            need(digest(verified)==expected,'/hooks',f'Reviewed file changed: {name}','HOOK_SCORER_UNAVAILABLE')
        p=sandbox/'hooks.txt';p.write_text('\n'.join(hooks)+'\n',encoding='utf8')
        scorer=sandbox/'hookscore.py'
        raw=subprocess.check_output([sys.executable,'-I','-B','-X','utf8',str(scorer),'--json',str(p)],text=True,encoding='utf8',timeout=15,cwd=sandbox)
    scores=json.loads(raw)
    need(isinstance(scores,list) and all(isinstance(row,dict) and isinstance(row.get('hook'),str) for row in scores)
         and sorted(row['hook'] for row in scores)==sorted(hooks),'/hooks','Unexpected score output','HOOK_SCORER_UNAVAILABLE')
    canonical(scores)
    return dict(publishing,hook_scores=scores,hook_score_status='measured',hook_score_provenance={'tree':SCORER_TREE,'scorer_sha256':SCORER_FILES['hookscore.py'],'interpretation':'Editorial heuristic, not audience evidence'})

PREMISES = [
    ('bunker_double', 'A keycard opens a bunker that already contains your double.', 'bunker',
     ['Your double holds the only keycard.', 'The door opens for both of you.',
      'Someone inside is waiting to trade.', 'Your own face waits downstairs.',
      'The room has two of you.'],
     ['Shared access', 'The trade', 'Who gets out'],
     '[Why you need access] [What each person offers] [Who gains something from your choice]'),
    ('orbital_silence', 'A spacecraft loses power while an impossible signal arrives.', 'spaceship',
     ['The call comes from this cabin.', 'Your distress call arrives early.',
      'The stars go out first.', 'You hear yourself ask for rescue.',
      'Someone answers from the empty ship.'],
     ['Signal and source', 'A test under pressure', 'The cost of answering'],
     '[Why the signal matters to you] [What you test against physical evidence] [What your response costs]'),
    ('forest_signal', 'A rescue beacon lights up behind you on the trail you just left.', 'forest',
     ['The beacon followed you uphill.', 'The rescue light is behind you now.',
      'Something below is calling rescuers.', 'Your way back just lit up.',
      'The beacon points toward the wrong trail.'],
     ['The route', 'Conflicting evidence', 'Who follows the beacon'],
     '[Whom you are trying to reach] [What contradicts the safe route] [What happens when someone trusts the light]'),
]
def research(path):
    r=load(path);fields(r,('schema','observations'),(),'/');need(type(r['schema']) is int and r['schema']==1,'/schema','Expected schema 1');array(r['observations'],1,1000,'/observations');seen=set()
    for i,o in enumerate(r['observations']):
        p=f'/observations/{i}';fields(o,('id','url','observed_at','format','topic','hook_pattern'),('age_hours','metrics','notes'),p);ident(o['id'],p+'/id');need(o['id'] not in seen,p+'/id','Duplicate observation');seen.add(o['id'])
        for k in ('url','observed_at','format','topic','hook_pattern'):string(o[k],p+'/'+k,500)
        u=urlsplit(o['url']);need(u.scheme in ('https','http') and bool(u.hostname),p+'/url','Expected source URL')
        try:stamp=datetime.fromisoformat(o['observed_at'].replace('Z','+00:00'));need(stamp.tzinfo is not None,p+'/observed_at','Timezone required')
        except ValueError:need(False,p+'/observed_at','Expected ISO timestamp with offset')
        if 'age_hours' in o:number(o['age_hours'],[0,1e7],p+'/age_hours')
        if 'notes' in o:string(o['notes'],p+'/notes',2000)
        if 'metrics' in o:
            m=o['metrics'];fields(m,(),('views','likes','comments'),p+'/metrics')
            for k,v in m.items():number(v,[0,10**12],p+'/metrics/'+k,True)
    return r

def ideas(path):
    r=research(path);topics={};hooks={}
    for o in r['observations']:
        for d,k in [(topics,'topic'),(hooks,'hook_pattern')]:d[o[k]]=d.get(o[k],0)+1
    entries=[]
    for id_,premise,env,candidates,headings,outline in PREMISES:
        entries.append(dict(id=id_,premise=premise,environment=env,hook_candidates=candidates.copy(),
                            headings=headings.copy(),outline=outline))
    return dict(schema=1,source_sha256=digest(Path(path)),observations=r['observations'],topics=topics,hook_patterns=hooks,metrics_status='No performance ranking; supplied metrics may be incomparable or absent.',ideas=entries)

def draft(data,id_,episode):
    ident(episode,'/id');need(isinstance(data,dict) and data.get('schema')==1,'/ideas','Invalid ideas file');matches=[x for x in data.get('ideas',[]) if x.get('id')==id_];need(len(matches)==1,'/idea','Unknown idea');i=matches[0]
    # Deliberately not a render-ready brief: approval must follow authored text and beats.
    return dict(schema=2,id=episode,title=i['premise'][:100],script=i['outline'],hooks=i['hook_candidates'],selected_hook='',beats=[],publishing=dict(title=i['premise'][:100],description='EDIT: describe the fictional episode.',tags=['science fiction','horror'],cover_brief='EDIT: identify a readable anomaly.'),idea_id=id_,research_refs=[x['id'] for x in data.get('observations',[])],editorial_notes='Unapproved skeleton. Write spoken motivation, choices and consequences. Direct visible clues and changes in the shot plan. Select a hook and check the completed brief.',unsupported=[dict(requirement='Unwritten shot plan',reason='Complete the editable brief before approval')])


def attach_research(brief,publishing,path=None):
    refs=brief.get('research_refs',[])
    if path is None:
        need(not refs,'/research_refs','Provide --research PATH or an adjacent research.json to verify these references','RESEARCH_UNAVAILABLE')
        return publishing
    r=research(path);by_id={o['id']:o for o in r['observations']}
    need(all(i in by_id for i in refs),'/research_refs','Unknown research observation ID','BAD_REFERENCE')
    return dict(publishing,research_provenance=dict(input_sha256=digest(Path(path)),observations=[by_id[i] for i in refs],interpretation='Owner-supplied observations; no independent performance verification'))
