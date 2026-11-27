"""V7.6A approval-bound orchestration. Media only through the V7.5 guarded CLI."""
from __future__ import annotations
import copy, json, os, subprocess, sys, uuid
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from v74_contract import load, check
from v74_media import canonical, file_entry
from v4_cache import digest, save, exclusive
from v75_qc import REQUIRED, POLICY_PATH, safe_path
from v75_runner import RECIPE, shorts_duration_ok, status as render_status
from v74_picture import source_file
from v76_creative import compile_brief, score, attach_research
from v77_story_quality import legacy_approval, passing

ROOT=Path(__file__).resolve().parent.parent

def utc():return datetime.now(timezone.utc).isoformat()
class GateError(ValueError):pass
class RenderError(RuntimeError):
    def __init__(self,code):self.code=code;super().__init__(f'Render exited {code}; use status and resume after fixing the cause')
def require(ok,msg):
    if not ok:raise GateError(msg)

def immutable(path,data):
    path=Path(path)
    if path.exists():require(canonical(load(path))==canonical(data),f'Immutable record differs: {path}');return
    save(path,data)

def verified(root,entry):
    require(isinstance(entry,dict) and set(entry)=={'path','size','sha256'},'Malformed artifact reference')
    p=safe_path(root,entry['path']);require(p.is_file() and p.stat().st_size==entry['size'] and digest(p)==entry['sha256'],f'Artifact missing or changed: {p}');return p

@contextmanager
def episode_lock(path):
    # Order: episode lock first, child renderer acquires its own workspace lock.
    if os.name=='nt':
        with exclusive(path):yield
    else:
        # Test-only POSIX equivalent. Actual media guard still requires Windows.
        import fcntl
        path.mkdir(parents=True,exist_ok=True)
        with (path/'writer.lock').open('a+b') as f:
            try:fcntl.flock(f,fcntl.LOCK_EX|fcntl.LOCK_NB)
            except OSError as e:raise GateError('Episode writer is active') from e
            yield

def invoke_renderer(root,story,profile):
    return subprocess.run([sys.executable,'-B',str(ROOT/'engine/render_v74.py'),str(story),'--'+profile,'--resume','--root',str(root)],cwd=root).returncode

def verify_candidate(root,entry,story,profile):
    mp=verified(root,entry);m=load(mp);qp=mp.with_name('qc.json');q=load(qp)
    require(m.get('schema')==1 and m.get('path_base')=='workspace' and m.get('recipe')==RECIPE and m.get('profile')==profile and m.get('production_sha256')==canonical(story),'Candidate recipe/profile/story mismatch')
    require(q.get('schema')==1 and q.get('overall') in ('pass','warn') and q.get('profile')==profile and q.get('production_sha256')==canonical(story) and q.get('build_sha256')==digest(mp),'QC does not pass or is not bound to candidate')
    require(q.get('policy_sha256')==digest(POLICY_PATH) and q.get('qc_source_sha256')==digest(source_file('v75_qc.py')),'QC policy or source changed; run preview again')
    require(isinstance(q.get('findings'),list) and bool(q['findings']) and not any(f['severity']=='error' and f['status']!='pass' for f in q['findings']),'QC has blocking findings or is incomplete')
    require(set(REQUIRED)|{'picture'}<=set(m['artifacts']),'Candidate missing required artifacts')
    paths={k:verified(root,e) for k,e in m['artifacts'].items()}
    require(canonical(load(paths['story.json']))==canonical(story),'Candidate story bytes differ')
    t=load(paths['timeline.json']);require(t['duration_frames']==m['duration_frames'] and shorts_duration_ok(m['duration_frames']),'Episode must be 30–60 seconds with consistent frame count')
    # V7.5 records native OS separators; compare normalized relative names on
    # both sides, without changing the signed/hashed manifest bytes.
    dependencies={}
    for name,h in m['dependencies'].items():
        key=name.replace('\\','/')
        require(key not in dependencies,f'Duplicate render dependency: {name}')
        p=safe_path(root,key);require(p.is_file() and digest(p)==h,f'Render dependency changed: {name}')
        dependencies[key]=h
    # Verify active JS source choice as well, so a newly added .mjs cannot shadow an approved fallback.
    for name in ('v74_pose.mjs','v74_scene_engine.js','v75_runner.py','v75_qc.py','v75_qc_policy.json'):
        p=source_file(name);require(dependencies.get(p.relative_to(root).as_posix())==digest(p),f'Active render source changed: {name}')
    require(qp.with_suffix('.md').is_file(),'QC human-readable report missing')
    return dict(manifest=entry,qc=file_entry(qp,root),qc_md=file_entry(qp.with_suffix('.md'),root),media=m['artifacts']['media'],profile=profile,production_sha256=m['production_sha256'],duration_frames=m['duration_frames'],recipe=m['recipe'],policy_sha256=q['policy_sha256'],qc_status=q['overall'])

def current_candidate(root,story,profile):
    s=render_status(root,story,profile)
    require(s['state']=='complete' and s.get('manifest') and all(e['verified']=='ready' for e in s['stages'].values()),f'{profile} stages not complete or failed integrity')
    return verify_candidate(root,s['manifest'],story,profile)

def captions_srt(cues):
    def fmt(t):
        ms=round(t*1000);h,ms=divmod(ms,3600000);m,ms=divmod(ms,60000);s,ms=divmod(ms,1000);return f'{h:02}:{m:02}:{s:02},{ms:03}'
    rows=[];last=0
    for i,c in enumerate(cues,1):
        words=c['words'];a=max(last,round(c['t0']*1000)/1000);b=max(a+.001,round(c['t1']*1000)/1000);last=b
        rows.append(f'{i}\n{fmt(a)} --> {fmt(b)}\n'+ ' '.join(w['text'] for w in words))
    return '\n\n'.join(rows)+'\n'

def immutable_text(path,text):
    if path.exists():require(path.read_text(encoding='utf8')==text,f'Immutable text differs: {path}');return
    path.parent.mkdir(parents=True,exist_ok=True);temp=path.with_name(uuid.uuid4().hex+'.tmp');temp.write_text(text,encoding='utf8');os.replace(temp,path)

class Episode:
    def __init__(self,root,brief):
        self.root=Path(root).resolve();self.brief=copy.deepcopy(brief);self.story,self.publishing,self.direction=compile_brief(brief)
        self.hashes=dict(brief_sha256=canonical(brief),story_sha256=canonical(self.story),direction_sha256=canonical(self.direction))
        self.dir=self.root/'output/episodes'/brief['id']/self.hashes['brief_sha256'];self.approvals=self.dir/'approvals';self.story_path=self.dir/'story.json';self.state=self.dir/'run.json'
    def _state(self,kind,**kw):save(self.state,dict(schema=1,**self.hashes,state=kind,updated_at_utc=utc(),**kw))
    def approve_story(self,repo=None,approver='owner',research_path=None,quality_report=None):
        with episode_lock(self.dir):
            old=self.approvals/'story.json'
            if old.exists():
                self.require_story()
                existing=load(self.dir/'publishing.json')
                if repo is not None:require(all(existing[k]==v for k,v in score(self.brief,self.publishing,repo).items() if k.startswith('hook_')),'Existing publishing score snapshot differs; create new brief revision')
                if research_path is not None:require(existing['research_provenance']==attach_research(self.brief,self.publishing,research_path)['research_provenance'],'Research snapshot differs; create new brief revision')
                return load(old)
            if quality_report is not None:
                require(passing(quality_report,self.hashes['brief_sha256']),'Passing story quality report required')
            pub=attach_research(self.brief,score(self.brief,self.publishing,repo),research_path)
            for n,v in [('brief',self.brief),('story',self.story),('direction',self.direction),('publishing',pub)]:immutable(self.dir/(n+'.json'),v)
            a=dict(schema=1,**self.hashes,publishing_sha256=canonical(pub),approved_at_utc=utc(),approver=approver)
            if quality_report is not None:
                immutable(self.dir/'story_quality.json',quality_report)
                a['quality_sha256']=canonical(quality_report)
            immutable(old,a);self._state('story_approved');return a
    def require_story(self,quality_required=False):
        p=self.approvals/'story.json';require(p.is_file(),'Story approval required: approve BRIEF --story');a=load(p)
        require(all(a.get(k)==v for k,v in self.hashes.items()),'Story approval no longer matches compiler/brief')
        for n,k in [('brief','brief_sha256'),('story','story_sha256'),('direction','direction_sha256'),('publishing','publishing_sha256')]:require(canonical(load(self.dir/(n+'.json')))==a[k],f'Approved {n} snapshot changed')
        if 'quality_sha256' in a:
            report=load(self.dir/'story_quality.json')
            require(canonical(report)==a['quality_sha256'] and passing(report,self.hashes['brief_sha256']),
                    'Approved story quality evidence changed')
        elif quality_required:
            require(legacy_approval(a),'Story quality evidence required; create and review a new brief revision')
        return a
    def record_candidate(self,profile,ref):
        d=self.dir/profile;d.mkdir(parents=True,exist_ok=True);h=ref['manifest']['sha256'];immutable(d/(h+'.json'),ref);save(d/'current.json',dict(reference=h));return ref
    def candidate(self,profile):
        d=self.dir/profile;pointer=load(d/'current.json');h=pointer['reference'];require(isinstance(h,str) and len(h)==64 and all(x in '0123456789abcdef' for x in h),'Invalid candidate reference')
        ref=load(d/(h+'.json'));require(ref['manifest']['sha256']==h,'Candidate reference mismatch');actual=verify_candidate(self.root,ref['manifest'],self.story,profile);require(canonical(actual)==canonical(ref),'Candidate evidence changed');return ref
    def preview_approval(self,ref):
        p=self.approvals/('preview_'+ref['manifest']['sha256']+'.json')
        if not p.is_file():return None
        a=load(p);require(all(a.get(k)==v for k,v in self.hashes.items()) and a.get('candidate')==ref,'Preview approval does not match exact reviewed evidence');return a
    def approve_preview(self,media_hash,approver='owner'):
        with episode_lock(self.dir):
            self.require_story();ref=self.candidate('preview');require(ref['media']['sha256']==media_hash,'Preview hash differs from current candidate; review the current preview')
            # No failed/interrupted replacement attempt can be treated as latest approval.
            require(current_candidate(self.root,self.story,'preview')==ref,'Renderer current preview differs; run again')
            old=self.preview_approval(ref)
            if old:return old
            a=dict(schema=1,**self.hashes,candidate=ref,approved_at_utc=utc(),approver=approver)
            immutable(self.approvals/('preview_'+ref['manifest']['sha256']+'.json'),a);self._state('preview_approved',preview=ref);return a
    def _render(self,profile):
        self._state(profile+'_rendering')
        code=invoke_renderer(self.root,self.story_path,profile)
        if code:raise RenderError(code)
        return self.record_candidate(profile,current_candidate(self.root,self.story,profile))
    def run(self,quality_required=False,stage=None):
        with episode_lock(self.dir):
            self.require_story(quality_required)
            if stage is not None:
                status=self.status(quality_required=True)
                require(status['next']==stage and not status.get('evidence_note'),
                        'Queued production stage or evidence changed; inspect status again')
            try:
                # Always re-enter the guarded renderer's preview path: it recomputes live
                # model/runtime/dependency keys, but valid stages are reused. Only then
                # can the previously reviewed build authorize full-resolution rendering.
                preview=self._render('preview');approval=self.preview_approval(preview)
                if not approval or stage=='run_preview':self._state('preview_ready',preview=preview);return self.status()
                final=self._render('final')
                pm=load(verified(self.root,preview['manifest']));fm=load(verified(self.root,final['manifest']))
                require(pm['dependencies']==fm['dependencies'] and pm['runtime']==fm['runtime'],'Runtime changed between preview and final; review a fresh preview')
                for name in ('story.json','timeline.json','cues.json','trace.json','narration.wav','score.wav','foley.wav','ambience.wav','mix.wav','sfx_events.json'):
                    require(pm['artifacts'][name]['sha256']==fm['artifacts'][name]['sha256'],f'Final differs from reviewed preview evidence: {name}')
                # Reverify after rendering, not merely trust earlier pointers.
                require(self.candidate('preview')==preview and self.preview_approval(preview)==approval and self.candidate('final')==final,'Reviewed candidate changed')
                self.require_story();folder=self.dir/'final'/final['manifest']['sha256'];folder.mkdir(parents=True,exist_ok=True)
                cues=load(verified(self.root,fm['artifacts']['cues.json']));immutable_text(folder/'captions.srt',captions_srt(cues));immutable(folder/'publishing.json',load(self.dir/'publishing.json'))
                release=dict(schema=1,**self.hashes,preview=preview,final=final,approval_sha256=canonical(approval),story_approval_sha256=canonical(self.require_story()),captions=file_entry(folder/'captions.srt',self.root),publishing=file_entry(folder/'publishing.json',self.root),status='offline_ready_for_owner_final_review')
                immutable(folder/'release.json',release);self._state('final_ready',preview=preview,final=final,release=file_entry(folder/'release.json',self.root));return self.status()
            except BaseException as e:
                self._state('interrupted' if isinstance(e,KeyboardInterrupt) or getattr(e,'code',None)==130 else 'failed',error=str(e));raise
    def status(self,quality_required=False):
        out=dict(**self.hashes,episode=str(self.dir),next='approve_story')
        if self.state.is_file():out['run']=load(self.state)
        try:self.require_story(quality_required)
        except (ValueError,OSError,KeyError) as e:out['story_gate']=str(e);return out
        out['next']='run_preview'
        if quality_required:
            preview=self.dir/'preview'
            pointer=preview/'current.json'
            if not pointer.exists() and not pointer.is_symlink():
                previous=out.get('run',{}).get('state')
                if previous not in ('preview_ready','preview_approved','final_rendering','final_ready') and not any(preview.glob('*.json')):
                    return out
        try:
            p=self.candidate('preview');out.update(preview=str(verified(self.root,p['media'])),preview_sha256=p['media']['sha256'],preview_manifest_sha256=p['manifest']['sha256'],preview_qc=p['qc_status'],preview_qc_path=str(verified(self.root,p['qc_md'])));out['next']='approve_preview'
            if self.preview_approval(p):out['next']='run_final'
            else:return out
            if out.get('run',{}).get('state')=='final_ready':
                release=load(verified(self.root,out['run']['release']));f=self.candidate('final');require(release['final']==f and release['preview']==p and release['approval_sha256']==canonical(self.preview_approval(p)) and release['story_approval_sha256']==canonical(self.require_story()),'Release approval binding changed');verified(self.root,release['captions']);verified(self.root,release['publishing']);out.update(next='owner_final_review',final=str(verified(self.root,f['media'])),final_qc=f['qc_status'],final_qc_path=str(verified(self.root,f['qc_md'])),release=str(verified(self.root,out['run']['release'])))
        except (OSError,ValueError,KeyError,TypeError) as e:out['evidence_note']=str(e)
        return out
