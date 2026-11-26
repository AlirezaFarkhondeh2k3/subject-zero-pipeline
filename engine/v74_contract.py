"""Strict schema-2 authoring contract. Geometry is validated by the V7.4B pose sampler."""
from __future__ import annotations
import json
import math
import re
from pathlib import Path

CATALOG_PATH = Path(__file__).with_name('v74_catalog.json')
CATALOG = json.loads(CATALOG_PATH.read_text(encoding='utf-8'))
LIMITS = CATALOG['limits']
ID = re.compile(r'[a-z][a-z0-9_]{0,47}\Z')


class ContractError(ValueError):
    def __init__(self, code, pointer, message):
        self.code, self.pointer, self.message = code, pointer or '/', message
        super().__init__(f'{code} {self.pointer}: {message}')


def check(ok, code, p, msg):
    if not ok:
        raise ContractError(code, p, msg)


def ptr(p, key):
    return p + '/' + str(key).replace('~', '~0').replace('/', '~1')


def norm(text):
    # Identical to v4_captions.norm, without importing media dependencies.
    return ''.join(c for c in text.casefold() if c.isalnum())


def load(path):
    # Preserve object pairs until the recursive pass knows the full JSON pointer.
    class Pairs(list):
        pass
    def restore(value,p):
        if isinstance(value,Pairs):
            obj={}
            for key,v in value:
                q=ptr(p,key)
                check(key not in obj,'DUPLICATE_KEY',q,'Duplicate JSON key')
                obj[key]=restore(v,q)
            return obj
        if isinstance(value,list):
            return [restore(v,ptr(p,i)) for i,v in enumerate(value)]
        if type(value) is float:
            check(math.isfinite(value),'INVALID_NUMBER',p,'Nonfinite number')
        return value
    try:
        raw=json.loads(Path(path).read_text(encoding='utf-8-sig'),object_pairs_hook=Pairs)
        return restore(raw,'')
    except (json.JSONDecodeError, UnicodeError, RecursionError) as e:
        raise ContractError('INVALID_JSON','',str(e)) from e


def fields(v, required, optional, p):
    check(isinstance(v, dict), 'INVALID_TYPE', p, 'Expected object')
    for k in sorted(v.keys() - set(required) - set(optional)):
        raise ContractError('UNSUPPORTED_FIELD', ptr(p,k), 'Field not supported')
    for k in required:
        check(k in v, 'MISSING_FIELD', ptr(p,k), 'Required field')


def string(v, p, limit=None):
    check(isinstance(v,str) and bool(v) and v == v.strip() and (limit is None or len(v)<=limit),
          'INVALID_VALUE',p,'Expected nonempty trimmed string' + (f' (max {limit})' if limit else ''))


def ident(v,p):
    check(isinstance(v,str) and ID.fullmatch(v) is not None,'INVALID_ID',p,'Expected [a-z][a-z0-9_]{0,47}')


def number(v,bounds,p,integer=False):
    valid = type(v) is int if integer else type(v) in (int,float)
    check(valid and bounds[0]<=v<=bounds[1], 'INVALID_NUMBER',p,f'Expected {"integer" if integer else "finite number"} in {bounds}')


def choice(v, allowed, p, code='INVALID_VALUE'):
    check(isinstance(v,str) and v in allowed,code,p,'Expected one of '+', '.join(sorted(allowed)))


def array(v,lo,hi,p):
    check(isinstance(v,list) and lo<=len(v)<=hi,'INVALID_TYPE',p,f'Expected array of {lo}–{hi} items')


def vector(v,bounds,p):
    array(v,len(bounds),len(bounds),p)
    for i,b in enumerate(bounds): number(v[i],b,ptr(p,i))


def cue(v, words,p):
    fields(v,('word_index',),('offset_ms',),p)
    number(v['word_index'],[0,len(words)-1],ptr(p,'word_index'),True)
    check(bool(words[v['word_index']]),'BAD_REFERENCE',ptr(p,'word_index'),'Referenced token has no normalized text')
    number(v.get('offset_ms',0),LIMITS['offset_ms'],ptr(p,'offset_ms'),True)


def entity(v,p):
    ident(v['id'],ptr(p,'id'))
    for k in ('x','y'): number(v[k],LIMITS['coordinate'],ptr(p,k))
    number(v.get('scale',1),LIMITS['scale'],ptr(p,'scale'))


def validate(story):
    """Validate authoring fields without synthesis, rendering or changing input."""
    fields(story,('schema','id','title','scenes'),('voice','speed','impact_words'),'')
    check(type(story['schema']) is int and story['schema']==2,'UNSUPPORTED_SCHEMA','/schema','Expected schema 2; use V7.2 for schema 1')
    ident(story['id'],'/id'); string(story['title'],'/title',100)
    choice(story.get('voice','am_michael'),['am_michael'],'/voice')
    number(story.get('speed',1),[.85,1.15],'/speed')
    scenes=story['scenes']; array(scenes,*LIMITS['scenes'],'/scenes')
    seen_scenes=set(); recurring={}; total=0; all_words=set()
    for i,s in enumerate(scenes):
        p=f'/scenes/{i}'
        fields(s,('id','text','environment','action_word','hit_word','camera','objects','actors'),('effect','tension','sound','events','transition','detail','reset_entities'),p)
        ident(s['id'],p+'/id'); check(s['id'] not in seen_scenes,'DUPLICATE_ID',p+'/id','Scene ID already used'); seen_scenes.add(s['id'])
        string(s['text'],p+'/text'); words=[norm(w) for w in s['text'].split()]; total+=len(words); all_words.update(words)
        number(len(words),LIMITS['words_per_scene'],p+'/text',True)
        for k in ('action_word','hit_word'):
            string(s[k],p+'/'+k,80)
            check(bool(norm(s[k])) and words.count(norm(s[k]))==1,'BAD_REFERENCE',p+'/'+k,'Must match exactly one normalized spoken token')
        check(words.index(norm(s['action_word']))<=words.index(norm(s['hit_word'])),'INVALID_ORDER',p+'/hit_word','Hit precedes action')
        choice(s['environment'],CATALOG['environments'],p+'/environment')
        choice(s.get('effect','none'),CATALOG['effects'],p+'/effect')
        choice(s.get('sound','none'),CATALOG['sounds'],p+'/sound')
        choice(s.get('detail','standard'),CATALOG['details'],p+'/detail')
        number(s.get('tension',.5),[0,1],p+'/tension')
        namespace=set(); actors={}; objects={}
        def register(id_,typ,loc):
            check(id_ not in namespace,'DUPLICATE_ID',loc,'Actor, object and event IDs share one scene namespace')
            namespace.add(id_)
            check(id_ not in recurring or recurring[id_]==typ,'IDENTITY_CONFLICT',loc,'Recurring entity changed type')
            recurring[id_]=typ
        array(s['actors'],0,LIMITS['actors'],p+'/actors')
        for j,a in enumerate(s['actors']):
            q=f'{p}/actors/{j}'; fields(a,('id','x','y'),('scale','look','reaction'),q); entity(a,q)
            register(a['id'],'subject_zero',q+'/id'); actors[a['id']]=a
            number(a.get('look',1),[-1,1],q+'/look'); choice(a.get('reaction','neutral'),CATALOG['reactions'],q+'/reaction')
        array(s['objects'],0,LIMITS['objects'],p+'/objects')
        for j,o in enumerate(s['objects']):
            q=f'{p}/objects/{j}'
            fields(o,('id','type','x','y'),('scale','layer','motion','lines','after','open','view','beacon'),q); entity(o,q)
            choice(o['type'],CATALOG['objects'],q+'/type','UNSUPPORTED_OBJECT'); spec=CATALOG['objects'][o['type']]
            register(o['id'],o['type'],q+'/id'); objects[o['id']]=o
            choice(o.get('layer','depth'),CATALOG['layers'],q+'/layer')
            choice(o.get('motion',spec['baseline']),spec['motions'],q+'/motion','UNSUPPORTED_ACTION')
            for k in ('lines','after','open','view','beacon'):
                check(k not in o or k in spec['fields'],'UNSUPPORTED_FIELD',q+'/'+k,'Not supported by object type')
            if 'lines' in spec['fields']:
                check('lines' in o,'MISSING_FIELD',q+'/lines','Display requires initial lines')
                for k in ('lines','after'):
                    if k in o:
                        array(o[k],1,3,q+'/'+k)
                        for n,t in enumerate(o[k]): string(t,f'{q}/{k}/{n}',22)
            for k in ('open','beacon'):
                if k in o: check(type(o[k]) is bool,'INVALID_TYPE',q+'/'+k,'Expected boolean')
            if 'view' in o: choice(o['view'],['earth','stars'],q+'/view')
        if 'reset_entities' in s:
            resets=s['reset_entities']; q=p+'/reset_entities'; array(resets,0,LIMITS['actors']+LIMITS['objects'],q)
            for j,id_ in enumerate(resets):
                loc=f'{q}/{j}'; ident(id_,loc); check(id_ in namespace,'BAD_REFERENCE',loc,'Reset must name a local actor or prop'); check(id_ not in resets[:j],'DUPLICATE_ID',loc,'Duplicate reset entity')
        cam=s['camera']; q=p+'/camera'
        fields(cam,('from',),('to','shake','mode','target','timing'),q)
        mode=cam.get('mode','glide'); choice(mode,CATALOG['camera_modes'],q+'/mode')
        for k in ('from','to'):
            if k in cam: vector(cam[k],[LIMITS['coordinate']]*2+[LIMITS['zoom']],q+'/'+k)
        number(cam.get('shake',0),LIMITS['shake'],q+'/shake')
        if mode=='track':
            check('target' in cam,'MISSING_FIELD',q+'/target','Tracking needs a local entity')
            ident(cam['target'],q+'/target'); check(cam['target'] in namespace,'BAD_REFERENCE',q+'/target','Unknown camera target')
        else: check('target' not in cam,'UNSUPPORTED_FIELD',q+'/target','Only tracking uses target')
        if mode=='static': check(cam.get('to',cam['from'])==cam['from'],'INVALID_VALUE',q+'/to','Static camera cannot move')
        if 'timing' in cam:
            t=cam['timing']; tq=q+'/timing'
            fields(t,('at','until'),(),tq)
            for k in ('at','until'): cue(t[k],words,tq+'/'+k)
            check(mode=='glide','INVALID_VALUE',q+'/mode','Timed camera requires glide')
            check('to' in cam,'MISSING_FIELD',q+'/to','Timed camera needs explicit endpoint')
            check(cam['to']!=cam['from'],'INVALID_VALUE',q+'/to','Timed camera endpoints must differ')
            check(cam.get('shake',0)==0,'INVALID_VALUE',q+'/shake','Timed camera must not shake')
        if 'transition' in s:
            tr=s['transition']; q=p+'/transition'; fields(tr,('kind',),('frames',),q); choice(tr['kind'],CATALOG['transitions'],q+'/kind')
            if tr['kind']=='dip':
                check(i>0,'INVALID_VALUE',q,'First scene cannot dip'); check('frames' in tr,'MISSING_FIELD',q+'/frames','Dip needs frame count'); number(tr['frames'],LIMITS['dip_frames'],q+'/frames',True)
            else: check('frames' not in tr,'UNSUPPORTED_FIELD',q+'/frames','Cut has no frame count')
        events=s.get('events',[]); array(events,0,LIMITS['events'],p+'/events')
        for j,e in enumerate(events):
            q=f'{p}/events/{j}'; check(isinstance(e,dict),'INVALID_TYPE',q,'Expected event object'); choice(e.get('kind'),CATALOG['events'],q+'/kind','UNSUPPORTED_ACTION')
            spec=CATALOG['events'][e['kind']]
            fields(e,('id','kind','at',*spec['required']),('sound',*spec['optional']),q)
            ident(e['id'],q+'/id'); check(e['id'] not in namespace,'DUPLICATE_ID',q+'/id','Actor, object and event IDs share one scene namespace'); namespace.add(e['id'])
            for k in ('at','until'):
                if k in e: cue(e[k],words,q+'/'+k)
            for k,group in [('actor',actors),('other',actors),('object',objects)]:
                if k in e:
                    ident(e[k],q+'/'+k); check(e[k] in group,'BAD_REFERENCE',q+'/'+k,'Unknown local entity of required type')
            if 'other' in e: check(e['other']!=e['actor'],'BAD_REFERENCE',q+'/other','Other actor must be distinct')
            if 'hand' in e: choice(e['hand'],['left','right'],q+'/hand')
            if 'to' in e: vector(e['to'],[LIMITS['coordinate']]*2,q+'/to')
            if 'reaction' in e: choice(e['reaction'],CATALOG['reactions'],q+'/reaction')
            if 'sound' in e: choice(e['sound'],CATALOG['sounds'],q+'/sound')
            if e['kind']=='react': check(not ('other' in e and 'object' in e),'INVALID_VALUE',q,'Reaction may target one entity')
            if 'capability' in spec:
                o=objects[e['object']]; ospec=CATALOG['objects'][o['type']]
                check(spec['capability'] in ospec,'UNSUPPORTED_ACTION',q+'/object',f"{e['kind']} unsupported for {o['type']}")
                check(o.get('layer','depth')!='front','UNREACHABLE_CONTACT',q+'/object','Deliberate foreground occluder cannot be interaction target')
                check(o.get('motion',ospec['baseline'])==ospec['baseline'],'STATE_CONFLICT',q+'/object','Targeted event requires baseline prop motion')
    check(total<=LIMITS['total_words'],'INVALID_VALUE','/scenes','Narration exceeds 220 words')
    impact=story.get('impact_words',[]); array(impact,0,16,'/impact_words')
    for j,w in enumerate(impact):
        q=f'/impact_words/{j}'; string(w,q,40); check(bool(norm(w)) and norm(w) in all_words,'BAD_REFERENCE',q,'Impact word must be spoken')
    return story
