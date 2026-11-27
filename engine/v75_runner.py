"""Verified, immutable stage cache for the V7.4 guarded renderer.
No GPU operations on import or status. All media execution remains inside OwnedJob.
"""
from __future__ import annotations
import hashlib, json, os, shutil, subprocess, sys, uuid
from fractions import Fraction
from pathlib import Path
from importlib import metadata
from v4_cache import digest, read, save, Asset
from v74_contract import check
from v74_media import canonical, command, file_entry, preflight
from v74_picture import compile_pose, prepare_film, source_file
from v75_mux import LoudnessError, encode_mux
from v75_safety import require_owned_worker

RECIPE='v75b_1'
# Keep the existing picture key while the chunk generation code is unchanged.
# Bump this value when the runner's picture generation or wrapping changes.
PICTURE_RECIPE='a4f7312f61da12719fff99dd88a597a145ce8629e460c453a31508b5030239e0'
MUX_SOURCES=('v75_mux.py','run_lemo_reference_fixed.py','v74_media.py','v75_qc_policy.json')
STAGES=('voice','timeline','mix','picture','join','mux','qc')
STEMS=('narration.wav','score.wav','foley.wav','ambience.wav','mix.wav','sfx_events.json','metrics.json')
HEX=set('0123456789abcdef')
def hexid(s,n):return isinstance(s,str) and len(s)==n and set(s)<=HEX

def signatures(names):return {n:digest(source_file(n)) for n in names}
def hashes(folder,names):return {n:digest(folder/n) for n in names}
def shorts_duration_ok(frames):return 30*24<=frames<=60*24


def picture_code_identity():
    code=signatures(('v74_picture.py','v74_pose.mjs','v74_scene_engine.js','v72_scene_engine.js','test_zero_scifi_scene.py','upgrade_lemo_pilot.py','render_snow_globe_v61.py','v74_catalog.json'))
    return {**code,'v75_runner.py':PICTURE_RECIPE}

def inspect_asset(a, manifest=None):
    try:
        m=manifest if manifest is not None else read(a.folder/'ready.json')
        if m['inputs']!=a.inputs or not hexid(m['build'],32) or set(m['files'])!=set(a.names):return 'corrupt',None
        d=a.folder/m['build']
        if hashes(d,a.names)!=m['files']:return 'corrupt',None
        return 'ready',d
    except FileNotFoundError:return ('corrupt' if manifest is not None or (a.folder/'ready.json').exists() else 'missing'),None
    except (OSError,ValueError,TypeError,KeyError):return 'corrupt',None

class Run:
    """One serialized production/profile journal, with immutable per-stage generations.
    A forced attempt is pinned until completion; a crash after stage commit but before
    journal commit may redo only that stage, never promote partial bytes.
    """
    def __init__(self,root,story,profile,force=()):
        self.root=Path(root);self.story=story;self.profile=profile;self.production=canonical(story)
        self.base=self.root/'cache/v75';self.path=self.base/'runs'/story['id']/self.production/profile/'run.json'
        old=read(self.path) if self.path.exists() else None
        if old and old.get('state')!='complete' and old.get('recipe')==RECIPE and not (old.get('state')=='failed' and force and set(force)!=set(old.get('force',[]))):
            if force and set(force)!=set(old['force']):raise ValueError('An unfinished attempt exists; resume without --rebuild-stage first')
            self.j=old
        else:
            self.j=dict(schema=1,recipe=RECIPE,attempt=uuid.uuid4().hex,production=self.production,profile=profile,force=list(force),state='running',stages={},failure=None)
        self.j['state']='running';self.j['failure']=None;self.flush()
    def flush(self):save(self.path,self.j)
    def get(self,stage,label,inputs,names,build,validate=lambda p:None,retry=None):
        inputs={'recipe':RECIPE,**inputs};a=Asset(self.base/'assets',stage,inputs,list(names));old=self.j['stages'].get(label)
        forced=stage in self.j['force'];status,folder=inspect_asset(a)
        if forced:
            status,folder=inspect_asset(a,old['manifest']) if old and old.get('key')==a.folder.name and old.get('manifest') else ('forced',None)
        if folder is None:
            self.j['stages'][label]=dict(stage=stage,key=a.folder.name,inputs=inputs,names=list(names),status='building');self.flush()
            print(f'STAGE {label}: {status}; building',flush=True)
            try:
                for attempt in range(2):
                    folder=a.folder/uuid.uuid4().hex;folder.mkdir(parents=True)
                    try:
                        build(folder);validate(folder);break
                    except Exception as e:
                        # Only an explicitly classified transient may retry. Each
                        # generation is private, and the safety recheck may stop it.
                        if attempt or retry is None or not retry(e):raise
                        self.j['stages'][label]['retry']=dict(type=type(e).__name__,message=str(e),generation=folder.name);self.flush()
                        print(f'STAGE {label}: retrying classified transient in fresh generation',flush=True)
                m=dict(inputs=inputs,build=folder.name,files=hashes(folder,names))
                save(a.folder/'ready.json',m)
            except BaseException as e:
                self.j['stages'][label]['status']='failed';self.j['failure']=dict(stage=label,type=type(e).__name__,message=str(e));self.flush();raise
            used='built'
        else:
            m=dict(inputs=inputs,build=folder.name,files=hashes(folder,names));used='reused';print(f'STAGE {label}: reused',flush=True)
        retry_info=self.j['stages'].get(label,{}).get('retry')
        self.j['stages'][label]=dict(stage=stage,key=a.folder.name,inputs=inputs,names=list(names),status=used,manifest=m)
        if retry_info:self.j['stages'][label]['retry']=retry_info
        self.flush();return folder
    def finish(self,manifest,qc):
        self.j.update(state='complete',failure=None,manifest=file_entry(manifest,self.root),qc=file_entry(qc,self.root));self.flush()


def status(root,story,profile):
    root=Path(root);path=root/'cache/v75/runs'/story['id']/canonical(story)/profile/'run.json'
    if not path.exists():return dict(state='missing',profile=profile,stages={s:'not planned' for s in STAGES})
    j=read(path);rows={}
    for label,e in j['stages'].items():
        a=Asset(root/'cache/v75/assets',e['stage'],e['inputs'],e['names'])
        verified=inspect_asset(a,e['manifest'])[0] if e.get('manifest') else 'incomplete'
        if label=='qc' and j.get('state')=='complete':
            try:verified='ready' if all(digest(root/j[k]['path'])==j[k]['sha256'] for k in ('manifest','qc')) else 'corrupt'
            except (OSError,KeyError,ValueError):verified='corrupt'
        rows[label]=dict(last=e['status'],verified=verified,key=e['key'])
    return dict(state=j['state'],profile=profile,attempt=j['attempt'],failure=j.get('failure'),stages=rows,manifest=j.get('manifest'),note='Checks recorded generations only; next render recomputes current dependency keys.')


def version(name):
    try:return metadata.version(name)
    except metadata.PackageNotFoundError:return 'not-installed'

def voice_identity(story):
    # Selected local snapshot metadata, not recursive hashing of model weights.
    home=Path(os.environ.get('HF_HOME',str(Path.home()/'.cache/huggingface')))
    try:
        from huggingface_hub.constants import HF_HUB_CACHE
        hub=Path(HF_HUB_CACHE)
    except ImportError:hub=Path(os.environ.get('HF_HUB_CACHE',os.environ.get('HUGGINGFACE_HUB_CACHE',str(home/'hub'))))
    repo=hub/'models--hexgrad--Kokoro-82M';ref=repo/'refs/main';rev=ref.read_text().strip() if ref.is_file() else None
    local={}
    if not rev and (repo/'snapshots').is_dir():
        revisions=[p.name for p in (repo/'snapshots').iterdir() if p.is_dir() and hexid(p.name,40)]
        if len(revisions)==1:rev=revisions[0]
    if rev and hexid(rev,40):
        snap=repo/'snapshots'/rev
        for n in ('config.json','kokoro-v1_0.pth','voices/'+story.get('voice','am_michael')+'.pt'):
            p=snap/n
            if p.is_file():
                st=p.stat();local[n]=dict(size=st.st_size,mtime_ns=st.st_mtime_ns,sha256=digest(p) if st.st_size<5_000_000 else None)
    # Missing identity does not enable network; fail closed instead of silently reusing a different model.
    if not local or 'kokoro-v1_0.pth' not in local or 'voices/'+story.get('voice','am_michael')+'.pt' not in local:
        from v75_safety import SafetyStop
        raise SafetyStop('Cannot identify cached Kokoro model/voice in HF snapshot; verify HF_HOME/HF_HUB_CACHE and installed voice files')
    return dict(revision=rev,files=local,packages={n:version(n) for n in ('kokoro','torch','numpy','scipy','soundfile','huggingface_hub')})

def runtime_identity(bench,node,root,profile):
    common={'ffmpeg':command(['ffmpeg','-version'],root,timeout=30,capture=True).splitlines()[0], 'ffprobe':command(['ffprobe','-version'],root,timeout=30,capture=True).splitlines()[0]}
    if profile!='audio':
        chrome=Path(os.environ['PLAYWRIGHT_CHROME']);st=chrome.stat()
        common.update(node=command([node,'--version'],root,timeout=30,capture=True).strip(),chrome=[str(chrome),st.st_size,st.st_mtime_ns],render={p.name:digest(p) for p in sorted((bench/'core/render').glob('*.mjs'))},playwright=digest(bench/'node_modules/playwright-core/package.json'),core=digest(bench/'core/lib.js'))
    return common


def verify_picture(path,n,size):
    from v75_qc import probe
    m=probe(path,'-show_streams');v=m['streams'];w,h=map(int,size.split('x'))
    if len(v)!=1:raise ValueError('Picture must contain only one video stream')
    s=v[0];tick=Fraction(s['time_base']);f=probe(path,'-select_streams','v:0','-show_frames','-show_entries','frame=best_effort_timestamp')['frames']
    if (s['codec_name'],s['pix_fmt'],s['width'],s['height'])!=('h264','yuv420p',w,h) or Fraction(s['avg_frame_rate'])!=24 or Fraction(s['r_frame_rate'])!=24 or len(f)!=n or any(abs(int(r['best_effort_timestamp'])*tick-Fraction(i,24))>tick for i,r in enumerate(f)):
        raise ValueError('Picture frame count/PTS/profile mismatch')
    command(['ffmpeg','-nostdin','-v','error','-xerror','-threads','1','-i',path,'-f','null','-'],path.parent)


class TransientRenderError(RuntimeError):pass


def render_chunk_command(cmd,cwd,log):
    # stdout remains live in the user's console; stderr is retained for diagnostics.
    with log.open('w',encoding='utf-8') as stream:
        result=subprocess.run([str(x) for x in cmd],cwd=cwd,stderr=stream,timeout=1800)
    if result.returncode:
        tail=log.read_text(encoding='utf-8',errors='replace')[-4000:];print(tail,file=sys.stderr,flush=True)
        lower=tail.lower()
        transient=any(x in lower for x in ('target page, context or browser has been closed','browser has been closed','browser closed unexpectedly'))
        unsafe=any(x in lower for x in ('webgl context','out of memory','no space left','disk full','thermal','gpu process'))
        message=f'Render exit {result.returncode}: {tail}'
        if transient and not unsafe:raise TransientRenderError(message)
        raise RuntimeError(message)


def safe_retry(error):
    if not isinstance(error,TransientRenderError):return False
    from v75_safety import Telemetry
    Telemetry().preflight()  # new explicit GPU/ownership boundary check; no thermal retry
    return True


def record_stop(root,story,profile,code,message):
    # Called by the lock-owning parent only after the owned worker has exited.
    path=Path(root)/'cache/v75/runs'/story['id']/canonical(story)/profile/'run.json'
    if not path.is_file():return
    j=read(path)
    if j.get('state')=='running':
        j.update(state='interrupted',failure={'exit_code':code,'message':message});save(path,j)


def wrap_chunk(film,start,end):
    # Append after the original caption wrapper, preserve full-film absolute time.
    with (film/'main.js').open('a',encoding='utf-8') as f:f.write(f'\nconst fullRender75=window.render;window.DUR=({end}-{start})/24;window.render=t=>fullRender75(({start}+Math.round(t*24))/24);\n')


def chunk_inputs(data,cues,story,trace,i,visual,profile):
    # Conservative exact inputs: global data and captions are part of the actual film.
    # The approved caption wrapper picks the first interval containing absolute t.
    # Preserve order and all intervals intersecting the sampled range.
    s=data['shots'][i];nxt=data['shots'][i+1] if i+1<len(data['shots']) else None
    return dict(profile=profile,visual=visual,globals={k:v for k,v in data.items() if k!='shots'},shot=s,trace=trace['shots'][i],next_transition=nxt.get('transition') if nxt else None,cues=[q for q in cues if q['t1']>s['start_frame']/24 and q['t0']<s['end_frame']/24],impact=story.get('impact_words',[]))


def join_pictures(paths,counts,out,size):
    # Use ASCII relative names in a staging directory to avoid quoting Windows paths.
    links=[];lines=[]
    for i,(p,n) in enumerate(zip(paths,counts)):
        dest=out.parent/f'part_{i:03}.mp4';shutil.copyfile(p,dest);links.append(dest);lines.extend([f"file '{dest.name}'",f'duration {n/24:.12f}'])
    listing=out.parent/'concat.txt';listing.write_text('\n'.join(lines)+'\n',encoding='ascii')
    try:
        command(['ffmpeg','-nostdin','-y','-v','error','-f','concat','-safe','1','-i',listing,'-map','0:v:0','-c:v','copy','-video_track_timescale','12288',out],out.parent)
        verify_picture(out,sum(counts),size)
    finally:
        for p in links:p.unlink(missing_ok=True)
        listing.unlink(missing_ok=True)


def worker(story,root,profile,force=()):
    require_owned_worker()
    import numpy as np
    from render_v72 import speech
    from render_v74 import compile_timeline
    from v74_audio import mix_audio
    from v75_qc import POLICY_PATH, audit_manifest
    root=Path(root);source,bench,node=preflight(root,profile);run=Run(root,story,profile,force)
    try:
        rt=runtime_identity(bench,node,root,profile);vi=voice_identity(story)
        voice_inputs=dict(text=' '.join(s['text'] for s in story['scenes']),voice=story.get('voice','am_michael'),speed=float(story.get('speed',1)),model=vi,code=signatures(('render_v72.py','v4_captions.py','render_snow_globe_v62.py')))
        def raw_build(p):
            raw,rows,spec=speech(story,p);np.save(p/'voice.npy',raw,allow_pickle=False);save(p/'rows.json',rows)
        raw=run.get('voice','voice',voice_inputs,('voice.npy','rows.json'),raw_build)
        def timing_build(p):
            d,c,v,stats=compile_timeline(story,np.load(raw/'voice.npy',allow_pickle=False),read(raw/'rows.json'));tr=compile_pose(d,node);stats['pose_status']='validated'
            for n,x in [('timeline',d),('cues',c),('trace',tr),('stats',stats)]:save(p/(n+'.json'),x)
            np.save(p/'padded.npy',v,allow_pickle=False)
        tn=('timeline.json','cues.json','trace.json','stats.json','padded.npy')
        timing=run.get('timeline','timeline',dict(story=story,raw=hashes(raw,('voice.npy','rows.json')),code=signatures(('render_v74.py','v74_contract.py','v74_catalog.json','v74_pose.mjs','v74_picture.py','render_v72.py','render_snow_globe_v62.py')),node=command([node,'--version'],root,capture=True)),tn,timing_build)
        data,cues,trace,stats=(read(timing/(n+'.json')) for n in ('timeline','cues','trace','stats'));n=data['duration_frames'];size='540x960' if profile=='preview' else '1080x1920'
        if profile!='audio':
            check(shorts_duration_ok(n),'EPISODE_DURATION','/duration_frames',
                  f'Episode must be 30–60 seconds ({n/24:.2f} seconds, {n} frames)')
        audio_src={str(p.relative_to(root)):digest(p) for p in (source/'music/score.py',source.parents[2]/'core/audio/sfx.py')}
        def mix_build(p):
            _,metrics=mix_audio(source,p,data,np.load(timing/'padded.npy',allow_pickle=False),trace);save(p/'metrics.json',metrics)
        def mix_verify(p):
            import soundfile as sf
            for name in STEMS[:5]:
                info=sf.info(p/name)
                if (info.frames,info.channels,info.samplerate)!=(n*2000,2,48000):raise ValueError('Invalid stem '+name)
        mix=run.get('mix','mix',dict(timing=hashes(timing,('timeline.json','trace.json','padded.npy')),code=signatures(('v74_audio.py','render_v72.py')),source=audio_src,packages={k:version(k) for k in ('numpy','scipy','soundfile')}),STEMS,mix_build,mix_verify)
        stats.update(read(mix/'metrics.json'));picture=None;chunks=[]
        if profile!='audio':
            visual=dict(code=picture_code_identity(),runtime=rt,art={k:digest(source/k) for k in ('toon.js','chars.js')})
            counts=[]
            for i,s in enumerate(data['shots']):
                a,b=s['start_frame'],s['end_frame'];count=b-a;counts.append(count)
                def build(p,a=a,b=b):
                    film=prepare_film(source,p/'film',data,cues,story,profile=='preview');wrap_chunk(film,a,b)
                    render_chunk_command([node,bench/'core/render/video.mjs',film,'--size',size,'--fps','24','--workers','1','--out',p/'picture.mp4'],bench,p/'renderer.stderr.log')
                p=run.get('picture','picture:'+s['id'],chunk_inputs(data,cues,story,trace,i,visual,profile),('picture.mp4',),build,lambda p,count=count:verify_picture(p/'picture.mp4',count,size),retry=safe_retry);chunks.append(p/'picture.mp4')
            joined=run.get('join','join',dict(chunks=[digest(p) for p in chunks],counts=counts,size=size,ffmpeg=rt['ffmpeg']),('picture.mp4',),lambda p:join_pictures(chunks,counts,p/'picture.mp4',size));picture=joined/'picture.mp4'
        name='audio.m4a' if profile=='audio' else profile+'.mp4'
        mux_code=signatures(MUX_SOURCES)
        policy=read(POLICY_PATH)
        mux_inputs=dict(picture=digest(picture) if picture else None,mix=digest(mix/'mix.wav'),profile=profile,ffmpeg=rt['ffmpeg'],code=mux_code)
        try:
            mux=run.get('mux','mux',mux_inputs,(name,'loudness.json','normalization.json'),
                        lambda p:encode_mux(p,name,picture,mix/'mix.wav',policy))
        except LoudnessError as e:
            print(f'QC: FAIL | {e}',file=sys.stderr,flush=True)
            run.j['state']='failed';run.flush();return 5
        stats.update(decoded_loudness=read(mux/'loudness.json'),profile=profile,visual_review='pending')
        sources=signatures(('v74_catalog.json','v74_pose.mjs','v74_scene_engine.js','v74_picture.py','v74_audio.py','v75_runner.py','render_v74.py','v74_contract.py','render_v72.py','v75_safety.py','test_zero_scifi_scene.py','render_snow_globe_v62.py','v4_captions.py','upgrade_lemo_pilot.py','v75_qc.py'))
        dependencies={str(source_file(k).relative_to(root)):v for k,v in {**sources,**mux_code}.items()};dependencies.update(audio_src)
        if picture:dependencies.update({str((source/k).relative_to(root)):digest(source/k) for k in ('toon.js','chars.js')});dependencies.update({str((bench/'core/render'/k).relative_to(root)):v for k,v in rt['render'].items()})
        # Reuse the existing verified candidate only if the exact input bytes, policy,
        # current dependencies and QC record still match. Never trust a stale pointer.
        paths={k:timing/k for k in ('timeline.json','cues.json','trace.json')}
        paths.update({k:mix/k for k in STEMS if k!='metrics.json'});paths['media']=mux/name
        if picture:paths['picture']=picture
        parent=root/'output/v74'/story['id']/run.production/profile
        latest=parent/'latest.json'
        if not run.j['force'] and latest.is_file():
            try:
                from v75_qc import safe_path
                pointer=read(latest);mp=safe_path(root,pointer['manifest']['path']);qp=safe_path(root,pointer['qc']['path']);m=read(mp);q=read(qp)
                good=(digest(mp)==pointer['manifest']['sha256'] and digest(qp)==pointer['qc']['sha256'] and q['build_sha256']==digest(mp) and q['overall'] in ('pass','warn') and q['policy_sha256']==digest(source_file('v75_qc_policy.json')) and q['qc_source_sha256']==digest(source_file('v75_qc.py')) and m['recipe']==RECIPE and m['production_sha256']==run.production and m['profile']==profile and m['dependencies']==dependencies and m['runtime']==rt and m['duration_frames']==n)
                good=good and m['stages']['mux']['manifest']==run.j['stages']['mux']['manifest']
                good=good and all(digest(safe_path(root,e['path']))==e['sha256'] for e in m['artifacts'].values()) and all(digest(p)==m['artifacts'][k]['sha256'] for k,p in paths.items()) and canonical(read(safe_path(root,m['artifacts']['story.json']['path'])))==run.production
                if good:
                    run.j['stages']['qc']=dict(stage='qc',key=digest(mp),inputs={},names=[],status='reused');run.finish(mp,qp)
                    print('STAGE qc: reused\nCANDIDATE:',safe_path(root,m['artifacts']['media']['path']),flush=True);print('MANIFEST:',mp,flush=True);print('QC:',q['overall'].upper(),flush=True);return 0
            except (OSError,ValueError,TypeError,KeyError):pass
        # A fresh candidate directory per QC attempt. Stage artifacts are immutable and shared.
        out=parent/uuid.uuid4().hex;out.mkdir(parents=True)
        save(out/'story.json',story);save(out/'report.json',stats)
        media=out/name;shutil.copy2(mux/name,media)
        if digest(media)!=digest(mux/name):raise ValueError('Candidate copy digest mismatch')
        paths['media']=media;paths.update({'story.json':out/'story.json','report.json':out/'report.json'})
        artifacts={k:file_entry(p,root) for k,p in paths.items()}
        manifest=out/'manifest.json';save(manifest,dict(schema=1,status='candidate',profile=profile,production_sha256=run.production,attempt=out.name,path_base='workspace',duration_frames=n,recipe=RECIPE,dependencies=dependencies,artifacts=artifacts,visual_review='pending',stages=run.j['stages'],runtime=rt))
        # QC must inspect this exact candidate and manifest. Never reuse a report for another manifest.
        run.j['stages']['qc']=dict(stage='qc',key=canonical({'manifest':digest(manifest),'policy':digest(source_file('v75_qc_policy.json'))}),inputs={},names=[],status='building');run.flush()
        qc=audit_manifest(manifest,root);print('QC:',qc['overall'].upper(),'| REPORT:',out/'qc.json',flush=True)
        print(json.dumps(stats,indent=2),flush=True);print('CANDIDATE:',media,flush=True);print('MANIFEST:',manifest,flush=True)
        if qc['overall']=='fail':run.j['state']='failed';run.j['failure']=dict(stage='qc',message='Deterministic QC failed');run.j['stages']['qc']['status']='failed';run.flush();return 5
        save(out.parent/'latest.json',dict(attempt=out.name,manifest=file_entry(manifest,root),qc=file_entry(out/'qc.json',root),qc_status=qc['overall']))
        run.j['stages']['qc']['status']='passed';run.finish(manifest,out/'qc.json');return 0
    except BaseException as e:
        run.j['state']='failed';run.j['failure']=run.j.get('failure') or dict(type=type(e).__name__,message=str(e));run.flush();raise
