"""Offline, manifest-bound QC. Deterministic evidence is separate from owner review."""
from __future__ import annotations
import argparse
import copy
import hashlib
import json
import math
import os
from pathlib import Path
from fractions import Fraction
import shutil
import subprocess
import sys
import tempfile
import uuid
import numpy as np
import soundfile as sf
from v4_cache import digest, save
from v74_contract import validate, load, CATALOG
from v74_picture import compile_pose, node_path

FPS, SR, SPF = 24, 48000, 2000
POLICY_PATH=Path(__file__).with_name('v75_qc_policy.json')
STEMS=('narration','score','foley','ambience','mix')
REQUIRED=('story.json','timeline.json','cues.json','trace.json','sfx_events.json','report.json','media',*(s+'.wav' for s in STEMS))
REVIEW=['Opening hook, story meaning and payoff','Character artwork, legibility, occlusion and emotional clarity','Camera continuity, deliberate stillness and framing','Actual subtitle readability and audio perception']

def canonical(x):
    return hashlib.sha256(json.dumps(x,sort_keys=True,separators=(',',':'),ensure_ascii=False,allow_nan=False).encode('utf-8')).hexdigest()

def read_json(path):
    return load(path)

def finding(code, ok, message, location=None, evidence=None, severity='error'):
    return dict(code=code,severity='info' if ok else severity,status='pass' if ok else 'fail',message=message,location=location or {},evidence=evidence or {})

def unavailable(code, message, location=None):
    return dict(code=code,severity='error',status='unavailable',message=message,location=location or {},evidence={})

def finite(x):
    return type(x) in (int,float) and math.isfinite(x)

def close(a,b,tol=1e-6):
    return finite(a) and finite(b) and abs(a-b)<=tol

def tree_close(a,b):
    if isinstance(a,dict) and isinstance(b,dict):return a.keys()==b.keys() and all(tree_close(a[k],b[k]) for k in a)
    if isinstance(a,list) and isinstance(b,list):return len(a)==len(b) and all(tree_close(x,y) for x,y in zip(a,b))
    if finite(a) and finite(b):return close(a,b,1e-6)
    return type(a)==type(b) and a==b

def runs(flags):
    start=None
    for i,flag in enumerate(flags):
        if flag and start is None:start=i
        if not flag and start is not None:yield start,i;start=None
    if start is not None:yield start,len(flags)

def project(x,y,c):
    return 540+c['shakeX']+(x-c['x'])*c['z'],910+c['shakeY']+(y-c['y'])*c['z']

def check_production(story,timeline,cues,trace,policy):
    out=[]; validate(story); n=timeline['duration_frames']; shots=timeline['shots']; ts=trace['shots']
    clock=(type(n) is int and n>0 and timeline['fps']==FPS and timeline['sample_rate']==SR and close(timeline['duration'],n/FPS) and trace['fps']==FPS and len(shots)==len(ts)==len(story['scenes']))
    out.append(finding('MASTER_CLOCK',clock,'Timeline, trace and story share the master clock'))
    if not clock:return out
    rows=[]; end=0; invalid=[]; cameras=[]; contacts=[]; short_words=[]
    from render_v74 import resolve_cue, validate_temporal_channels, CONTACT_KINDS
    for i,(s,t,tr) in enumerate(zip(story['scenes'],shots,ts)):
        loc={'scene':s['id']}; a,b=t['start_frame'],t['end_frame']; fs=tr['frames']
        if not (a==end and b>a and b<=n and t['id']==tr['id']==s['id'] and tr['start_frame']==a and tr['end_frame']==b and len(fs)==b-a and all(f['frame']==a+j for j,f in enumerate(fs))):invalid.append(s['id'])
        end=b; rows.extend(t['word_rows'])
        # Compare authored fields including camera, actors and prop state; runtime fields are additive.
        if any(k not in t or not tree_close(v,t[k]) for k,v in s.items() if k!='events'):invalid.append(s['id']+'/authored')
        if [r[0] for r in t['word_rows']]!=s['text'].split():invalid.append(s['id']+'/words')
        expected=[]
        for e in s.get('events',[]):
            actual=next((x for x in t['events'] if x['id']==e['id']),None)
            if actual is None or any(not tree_close(v,actual.get(k)) for k,v in e.items()):invalid.append(s['id']+'/'+e['id']);continue
            expected.append(e['id'])
            for key in ('at','until'):
                if key in e:
                    r=resolve_cue(e[key],t['word_rows'],a,b,f'/scenes/{i}/events/{e["id"]}/{key}')
                    if not tree_close(r,actual[key+'_resolved']) or r['frame']!=actual[key+'_frame']:invalid.append(e['id']+'/'+key)
                    if e['kind'] in CONTACT_KINDS and r['source']!='kokoro':out.append(finding('ESTIMATED_CONTACT',False,'Contact timing is estimated',dict(loc,event=e['id'],frame=r['frame']),severity='warning'))
            sound_frame=actual.get('until_frame',actual['at_frame']) if e['kind'] in CONTACT_KINDS else actual['at_frame']
            if actual['sound_frame']!=sound_frame:invalid.append(e['id']+'/sound')
        if sorted(expected)!=sorted(e['id'] for e in t['events']):invalid.append(s['id']+'/events')
        validate_temporal_channels(t['events'])
        for key in ('action','hit'):
            from v74_contract import norm
            idx=next(j for j,r in enumerate(t['word_rows']) if norm(r[0])==norm(s[key+'_word']))
            r=t['word_rows'][idx]; rec=t['legacy_cues'][key]
            if rec['word_index']!=idx or rec['word']!=r[0] or rec['source']!=r[3] or not close(rec['original_seconds'],r[1]) or not close(rec['clamped_seconds'],t[key]):invalid.append(s['id']+'/'+key)
        timing=s['camera'].get('timing'); resolved=t.get('camera_timing')
        if timing:
            ra=resolve_cue(timing['at'],t['word_rows'],a,b,f'/scenes/{i}/camera/timing/at'); rb=resolve_cue(timing['until'],t['word_rows'],a,b,f'/scenes/{i}/camera/timing/until')
            good=(resolved is not None and ra['source']==rb['source']=='kokoro' and rb['frame']-ra['frame']>=18 and tree_close(resolved,dict(at_frame=ra['frame'],until_frame=rb['frame'],at_resolved=ra,until_resolved=rb)))
            if good:
                for f in fs:
                    x=f['frame']
                    # Check holds independently; exact interior easing checked by replay.
                    if x<=ra['frame'] or x>=rb['frame']:
                        target=s['camera']['from'] if x<=ra['frame'] else s['camera']['to']
                        good=good and all(close(f['camera'][k],v) for k,v in zip(('x','y','z'),target)) and close(f['camera']['shakeX'],0) and close(f['camera']['shakeY'],0)
            cameras.append(finding('TIMED_CAMERA',good,'Native timed camera and endpoint holds',loc,{'at_frame':ra['frame'],'until_frame':rb['frame']}))
        elif resolved is not None:invalid.append(s['id']+'/unexpected_camera_timing')
        for f in fs:
            actors={x['id']:x for x in f['actors']}; objs={x['id']:x for x in f['objects']}
            if any(x.get('rig')!='subject_zero' for x in actors.values()):invalid.append(s['id']+'/rig');break
            if set(actors)!=set(x['id'] for x in s['actors']) or set(objs)!=set(x['id'] for x in s['objects']):invalid.append(s['id']+'/identity');break
            for o in objs.values():
                if o.get('owner'):
                    actor=actors.get(o['owner']); hand=o['hand']; gx,gy=CATALOG['objects'][o['type']]['grip']; theta=o['angle']; z=o['scale']
                    socket=(o['x']+z*(gx*math.cos(theta)-gy*math.sin(theta)),o['y']+z*(gx*math.sin(theta)+gy*math.cos(theta)))
                    if actor is None or actor['held'][hand]!=o['id'] or math.dist(socket,actor['hands'][hand]['world'])>2.000001:invalid.append(s['id']+'/attachment');break
        for c in tr['contacts']:
            if c['kind'] not in ('grab','handoff','interact','sit','release','landing','stand','fall'):continue
            frame=c['frame']; ev=next((e for e in t['events'] if e['id']==c['event']),None)
            if not ev or not a<=frame<b:invalid.append(s['id']+'/contact');continue
            f=fs[frame-a]
            o=next((o for o in f['objects'] if o['id']==ev.get('object')),None)
            if o:
                x,y=project(o['x'],o['y'],f['camera'])
                if not (0<=x<=1080 and 0<=y<=1920):contacts.append(finding('CONTACT_FRAMING',False,'Contact prop anchor outside frame; inspect actual artwork',dict(loc,frame=frame,entity=o['id']),{'anchor':[x,y]},'warning'))
        if i and story['scenes'][i-1]['environment']==s['environment'] and fs and ts[i-1]['frames']:
            old=ts[i-1]['frames'][-1];new=fs[0];reset=set(s.get('reset_entities',[]))
            for kind in ('actors','objects'):
                lookup={o['id']:o for o in old[kind]}
                for o in new[kind]:
                    p=lookup.get(o['id']); location=dict(loc,entity=o['id'],frame=a)
                    if p is None:continue
                    if o['id'] in reset:out.append(finding('CONTINUITY_RESET',True,'Author-declared boundary reset',location));continue
                    distance=math.dist((p['x'],p['y']),(o['x'],o['y'])); scale=abs(p['scale']-o['scale']); states=[k for k in ('state','owner','seat','occupied','fallen') if p.get(k)!=o.get(k)]
                    if distance>policy['continuity_position_px'] or scale>policy['continuity_scale'] or states:out.append(finding('CONTINUITY',False,'Recurring entity changed across cut; review intentional changes',location,{'distance_px':distance,'scale_delta':scale,'changed_states':states},'warning'))
    out.append(finding('TRACE_AUTHORED_CLOCK',not invalid and end==n,'Trace coverage, identity, attachments and authored cue consistency',evidence={'issues':sorted(set(invalid))[:30]}));out+=cameras+contacts
    exact=' '.join(s['text'] for s in story['scenes']).split(); last=0; good=len(rows)==len(exact)
    for r,w in zip(rows,exact):
        good=good and r[0]==w and finite(r[1]) and finite(r[2]) and last-1e-8<=r[1]<r[2]<=n/FPS+1e-8 and r[3] in ('kokoro','estimated');last=r[2]
    out.append(finding('WORD_ROWS',good,'Exact narration and ordered word intervals',evidence={'words':len(exact),'rows':len(rows)}))
    if not good or not rows:return out
    native=sum(r[3]=='kokoro' for r in rows)/len(rows); coverage=sum(r[2]-r[1] for r in rows)/(n/FPS);gap=max((b[1]-a[2] for a,b in zip(rows,rows[1:])),default=0)
    out.extend([finding('NATIVE_WORDS',native>=policy['native_fraction_min'],'Native word fraction',evidence={'fraction':native}),finding('WORD_COVERAGE',policy['word_coverage_min']<=coverage<=policy['word_coverage_max'],'Word occupancy',evidence={'fraction':coverage},severity='warning'),finding('WORD_GAP',gap<=policy['max_speech_gap_s'],'Maximum internal word gap',evidence={'seconds':gap},severity='warning')])
    caption_rows=[];cap_good=True;prev=0
    for c in cues:
        cap_good=cap_good and finite(c['t0']) and finite(c['t1']) and prev<=c['t0']<c['t1']<=n/FPS+1e-8 and bool(c['words']);prev=c['t1']
        cap_good=cap_good and math.ceil(c['t0']*FPS-1e-8)<math.ceil(c['t1']*FPS-1e-8)
        for w in c['words']:
            caption_rows.append([w['text'],w['a'],w['b'],'kokoro' if w['native'] else 'estimated'])
            cap_good=cap_good and c['t0']-1e-8<=w['a']<w['b']<=c['t1']+1e-8
            if math.ceil(w['a']*FPS-1e-8)>=math.ceil(w['b']*FPS-1e-8):short_words.append(w['text'])
    out.append(finding('CAPTIONS',cap_good and tree_close(caption_rows,rows),'Caption cue coverage and timestamps',evidence={'caption_words':len(caption_rows)}))
    if short_words:out.append(finding('CAPTION_SUBFRAME',False,'Words shorter than display sampling interval',evidence={'words':short_words},severity='warning'))
    return out

# The current mixer has a fixed component vocabulary. Independent expected offsets.
COMPONENTS={'announcement':{'tone':'a','reply':6},'electric':{'click':'a','tone':'a'},'arrival':{'rumble':'a','whoosh':'a','hit':'h'},'door':{'creak':'a','latch':'h'},'tension':{'whoosh':'a','thump':'h'},'reveal':{'tone':'a','ding':'h'},'phone':{'ring1':'a','ring2':7},'alarm':{'alarm1':'a','alarm2':14},'power':{'rumble':'a','click':'h'},'impact':{'whoosh':'a','thump':'h'},'footsteps':{'step':'a'}}

def check_foley(timeline,trace,ledger):
    from v74_audio import foley_schedule
    expected={}
    for q in foley_schedule(timeline,trace):
        for label,offset in COMPONENTS[q['cue']].items():
            f=q['start_frame'] if offset=='a' else q['hit_frame'] if offset=='h' else q['start_frame']+offset
            expected[q['scene']+'/'+q['id']+'/'+label]=(f,q,label)
    actual={};issues=[];n=timeline['duration_frames']*SPF; onset_warnings=[]
    for e in ledger['events']:
        k=e['cue_id']; p=expected.get(k)
        if k in actual or p is None:issues.append(k+'/unexpected_or_duplicate');continue
        actual[k]=e;f,q,label=p;start=e['actual_sample_offset'];length=e['written_samples'];raw=e['untrimmed_samples'];onset=e['audible_onset_offset_samples']
        if not (e['scheduled_frame']==f and start==f*SPF and e['scene']==q['scene'] and e['source']==q['origin'] and e['source_event']==q['id'] and e['cue']==q['cue'] and e['component']==label and 0<=start<n and 0<length==min(raw,n-start) and 0<=onset<length and finite(e['peak_before_duck']) and e['peak_before_duck']>0):issues.append(k+'/placement')
        if onset>SPF:onset_warnings.append(k)
    issues+=sorted(set(expected)-set(actual)); out=[finding('FOLEY_LEDGER',ledger['fps']==FPS and ledger['sample_rate']==SR and not issues,'Required cue components and exact sample placement',evidence={'expected':len(expected),'actual':len(actual),'issues':issues[:30]})]
    if onset_warnings:out.append(finding('FOLEY_ONSET',False,'Synth attack exceeds one frame; review audible timing',evidence={'cues':onset_warnings},severity='warning'))
    return out

def check_stems(artifacts,timeline,policy):
    out=[];n=timeline['duration_frames']*SPF
    for name in STEMS:
        p=artifacts[name+'.wav']; info=sf.info(p); x,sr=sf.read(p,dtype='float32',always_2d=True)
        valid=(sr==SR and x.shape==(n,2) and np.isfinite(x).all() and info.subtype.startswith('PCM_'))
        out.append(finding('STEM_FORMAT',bool(valid),'48 kHz stereo PCM, exact frame clock and finite samples',{'artifact':name}, {'samples':len(x),'sample_rate':sr,'channels':x.shape[1]}))
        if not valid:continue
        peak=float(np.max(np.abs(x)));out.append(finding('STEM_SIGNAL',peak>0 or (name=='foley' and not read_json(artifacts['sfx_events.json'])['events']),'Required stem is not silent (empty foley allowed)',{'artifact':name},{'peak':peak}))
        if name in ('score','ambience','mix'):
            k=SR//4; m=max(0,(n-2*k)//k); e=np.sqrt(np.mean(x[k:k+m*k].reshape(m,k,2)**2,axis=(1,2))) if m else np.array([])
            floor=policy['score_floor_rms'] if name=='score' else policy['bed_floor_rms']; bad=np.flatnonzero(e<floor)
            out.append(finding('STEM_CONTINUITY',bool(m and not len(bad)),'Interior 250 ms RMS floor',{'artifact':name},{'minimum_rms':float(e.min()) if m else None,'floor':floor,'bad_windows_s':[(int(i)+1)/4 for i in bad[:30]]},severity='error' if name=='score' or (len(bad) and np.any(e[bad]==0)) else 'warning'))
        if name=='narration':
            rows=[r for s in timeline['shots'] for r in s['word_rows']]; k=480;m=n//k;e=np.sqrt(np.mean(x[:m*k].reshape(m,k,2)**2,axis=(1,2)));threshold=max(.0008,peak*.012)
            left=math.ceil(rows[0][1]*100);right=min(m,math.floor(rows[-1][2]*100));gaps=[[(a+left)/100,(b+left)/100] for a,b in runs(e[left:right]<=threshold) if b-a>50]
            out.append(finding('NARRATION_QUIET',not gaps,'Internal quiet regions longer than 0.5 s',{'artifact':name},{'ranges_s':gaps,'threshold':threshold},severity='warning'))
            silent=[r[0] for r in rows if not np.any(np.abs(x[max(0,math.floor(r[1]*SR)):min(n,math.ceil(r[2]*SR))])>threshold)]
            if silent:out.append(finding('WORD_ENERGY',False,'No measured narration energy in word interval',{'artifact':name},{'words':silent},severity='warning'))
    return out

def run(args,timeout=180,**kw):
    return subprocess.run([str(a) for a in args],check=True,timeout=timeout,stderr=subprocess.PIPE,**kw)

def probe(path,*args):
    return json.loads(run(['ffprobe','-v','error',*args,'-of','json',path],stdout=subprocess.PIPE).stdout)

def motion_expected(frames,a,b):
    # Exact duplicate pixels are a failure only with material projected movement.
    first=frames[a]
    for frame in frames[a+1:b]:
        c0,c1=first['camera'],frame['camera']
        for kind in ('actors','objects'):
            lookup={o['id']:o for o in first[kind]}
            for o in frame[kind]:
                p=lookup.get(o['id'])
                if p:
                    # Actor origin is feet; include an approximate head anchor for close-ups.
                    for shift in ((0,-313) if kind=='actors' else (0,)):
                        u=project(p['x'],p['y']+shift*p['scale'],c0); v=project(o['x'],o['y']+shift*o['scale'],c1)
                        visible=lambda q: -54<=q[0]<=1134 and -96<=q[1]<=2016
                        if (visible(u) or visible(v)) and math.dist(u,v)>12:return True
    return False

def scan_gray(path,frames,policy):
    n=len(frames); width,height=96,170;size=width*height;black=[];exact=[];near=[];prev=None
    # Temporary file avoids holding the decoded video in RAM and subprocess pipe deadlocks.
    with tempfile.TemporaryFile() as tmp:
        run(['ffmpeg','-nostdin','-v','error','-xerror','-threads','1','-i',path,'-map','0:v:0','-vf',f'scale={width}:{height},format=gray','-fps_mode','passthrough','-threads','1','-f','rawvideo','-pix_fmt','gray','-'],stdout=tmp);tmp.seek(0)
        for i in range(n):
            raw=tmp.read(size)
            if len(raw)!=size:raise ValueError('Decoded frame count shorter than trace')
            y=np.frombuffer(raw,np.uint8).astype(np.int16);mean=float(y.mean());sd=float(y.std());dip=frames[i]['dip']>0
            black.append(not dip and sd<policy['blank_std'] and (mean<policy['blank_low'] or mean>policy['blank_high']))
            diff=float(np.abs(y-prev).mean()) if prev is not None else 999
            exact.append(diff==0 and not dip and not (i and frames[i-1]['dip']>0));near.append(diff<policy['near_freeze_difference'] and not dip and not (i and frames[i-1]['dip']>0));prev=y
        if tmp.read(1):raise ValueError('Decoded frame count exceeds trace')
    blank=[(a,b) for a,b in runs(black) if b-a>=policy['blank_frames']]
    dup=[(a-1,b) for a,b in runs(exact) if b-a+1>=policy['freeze_frames']]
    slow=[(a-1,b) for a,b in runs(near) if b-a+1>=policy['freeze_frames']]
    unexpected=[(a,b) for a,b in dup if motion_expected(frames,a,b)]
    return [finding('BLANK_FRAMES',not blank,'No unintended blank-frame runs',evidence={'frame_ranges':blank}),finding('FREEZE_MOTION',not unexpected,'Exact duplicate runs while trace expects motion',evidence={'frame_ranges':unexpected}),finding('STILLNESS_REVIEW',not slow,'Near-still ranges; deliberate suspense may be valid',evidence={'frame_ranges':slow,'exact_duplicate_ranges':dup},severity='warning')]

def check_media(candidate,artifacts,profile,policy):
    timeline=read_json(artifacts['timeline.json']);trace=read_json(artifacts['trace.json']);n=timeline['duration_frames'];duration=n/FPS
    meta=probe(candidate,'-show_streams');a=[x for x in meta['streams'] if x['codec_type']=='audio'];v=[x for x in meta['streams'] if x['codec_type']=='video'];out=[]
    valid_audio=len(a)==1 and a[0]['codec_name']=='aac' and int(a[0]['sample_rate'])==SR and a[0]['channels']==2 and abs(float(a[0]['duration'])-duration)<=policy['av_tolerance_s']
    out.append(finding('AUDIO_STREAM',valid_audio,'AAC stereo 48 kHz and expected duration'))
    if len(a)==1:
        stream=a[0];packets=probe(candidate,'-select_streams','a:0','-show_packets','-show_entries','packet=pts,duration')['packets'];tick=Fraction(stream['time_base']); pts=[int(p['pts']) for p in packets];ends=[int(p['pts'])+int(p['duration']) for p in packets];tol=policy['av_tolerance_s']; good=bool(pts) and abs(float(pts[0]*tick))<=tol and abs(float(ends[-1]*tick)-duration)<=tol and all(y>x and abs(y-e)<=1 for x,y,e in zip(pts,pts[1:],ends));out.append(finding('AUDIO_PTS',good,'Audio packet clock including AAC priming',evidence={'packets':len(pts)}))
    if profile!='audio':
        w,h=(540,960) if profile=='preview' else (1080,1920)
        valid=len(v)==1 and v[0]['codec_name']=='h264' and v[0]['pix_fmt']=='yuv420p' and (v[0]['width'],v[0]['height'])==(w,h) and Fraction(v[0]['r_frame_rate'])==Fraction(FPS) and Fraction(v[0]['avg_frame_rate'])==Fraction(FPS) and abs(float(v[0]['duration'])-duration)<=policy['av_tolerance_s']
        out.append(finding('VIDEO_STREAM',valid,'H.264, yuv420p, correct dimensions, rates and duration'))
        if len(v)==1:
            f=probe(candidate,'-select_streams','v:0','-show_frames','-show_entries','frame=best_effort_timestamp')['frames'];tick=Fraction(v[0]['time_base']); pts=[Fraction(int(r['best_effort_timestamp']))*tick for r in f]
            good=len(pts)==n and all(abs(t-Fraction(i,FPS))<=tick for i,t in enumerate(pts)) and all(y>x and abs(y-x-Fraction(1,FPS))<=tick for x,y in zip(pts,pts[1:]))
            out.append(finding('FRAME_PTS',good,'Decoded frame count and presentation clock',evidence={'expected':n,'decoded':len(pts),'time_base':str(tick)}))
            if a:out.append(finding('AV_ALIGNMENT',abs(float(v[0]['duration'])-float(a[0]['duration']))<=policy['av_tolerance_s'],'Audio/video stream duration alignment',evidence={'difference_seconds':abs(float(v[0]['duration'])-float(a[0]['duration']))}))
    else:out.append(finding('AUDIO_ONLY',not v,'Audio-only profile contains no video'))
    # Decode without hardware acceleration or output encoding.
    run(['ffmpeg','-nostdin','-v','error','-xerror','-threads','1','-i',candidate,'-map','0:a:0','-map','0:v:0?','-f','null','-'],stdout=subprocess.DEVNULL)
    out.append(finding('FULL_DECODE',True,'Full-stream decode succeeded'))
    from run_lemo_reference_fixed import measure
    m=measure(candidate);i,tp=float(m['input_i']),float(m['input_tp']);good=math.isfinite(i) and math.isfinite(tp) and policy['lufs_min']<=i<=policy['lufs_max'] and tp<=policy['true_peak_max']
    out.append(finding('LOUDNESS',good,'Measured decoded input loudness and true peak',evidence={'lufs':i if math.isfinite(i) else str(i),'dbtp':tp if math.isfinite(tp) else str(tp)}))
    pcm=run(['ffmpeg','-nostdin','-v','error','-xerror','-i',candidate,'-map','0:a:0','-c:a','pcm_f32le','-f','f32le','-'],stdout=subprocess.PIPE).stdout;x=np.frombuffer(pcm,dtype='<f4');clip=np.flatnonzero(np.abs(x)>=1)
    out.append(finding('DECODED_CLIPPING',bool(np.isfinite(x).all() and not len(clip)),'No nonfinite or clipped decoded samples',evidence={'count':len(clip),'first_sample_indices':(clip[:20]//2).tolist()}))
    out.append(finding('DECODED_AUDIO_LENGTH',abs(len(x)/2/SR-duration)<=policy['av_tolerance_s'],'Decoded AAC duration including padding',evidence={'seconds':len(x)/2/SR}))
    if profile!='audio' and len(v)==1:out+=scan_gray(candidate,[f for t in trace['shots'] for f in t['frames']],policy)
    return out

def safe_path(root,name):
    path=(root/name).resolve();path.relative_to(root.resolve());return path

def report_text(report):
    lines=['# V7.5A quality control','',f"Overall: **{report['overall'].upper()}**",f"Profile: {report['profile']}",f"Production: `{report['production_sha256']}`",f"Build: `{report['build_sha256']}`",'','## Findings','']
    for f in report['findings']:
        lines.append(f"- **{f['status'].upper()} / {f['code']}** — {f['message']} | {json.dumps(f['location'],ensure_ascii=False)} | {json.dumps(f['evidence'],ensure_ascii=False)}")
    lines+=['','## Owner review (not automatically approved)','']+['- '+r for r in report['review_items']]
    return '\n'.join(lines)+'\n'

def audit_manifest(manifest_path,root,report_path=None):
    manifest_path=Path(manifest_path).resolve();root=Path(root).resolve()
    if report_path and Path(report_path).resolve()==manifest_path:raise ValueError('Report must not overwrite manifest')
    out=[];paths={};protected_paths=set();manifest={};policy=read_json(POLICY_PATH)
    def guarded(code,fn):
        try:out.extend(fn())
        except Exception as e:out.append(unavailable(code,f'{type(e).__name__}: {e}'))
    try:
        manifest=read_json(manifest_path);profile=manifest['profile'];expected=set(REQUIRED)|({'picture'} if profile!='audio' else set())
        if manifest['schema']!=1 or manifest['path_base']!='workspace' or profile not in ('preview','final','audio'):raise ValueError('Unsupported manifest')
        for name in sorted(expected):
            try:
                e=manifest['artifacts'][name];p=safe_path(root,e['path']);protected_paths.add(p);good=p.is_file() and p.stat().st_size==e['size'] and digest(p)==e['sha256']
                out.append(finding('ARTIFACT_DIGEST',good,'Manifest artifact bytes verified',{'artifact':name}));
                if good:paths[name]=p
            except Exception as e:out.append(unavailable('ARTIFACT_MISSING',str(e),{'artifact':name}))
        if set(paths)==expected:
            story=read_json(paths['story.json']);t=read_json(paths['timeline.json']);c=read_json(paths['cues.json']);tr=read_json(paths['trace.json']);ledger=read_json(paths['sfx_events.json'])
            out.append(finding('PRODUCTION_DIGEST',canonical(story)==manifest['production_sha256'] and t['duration_frames']==manifest['duration_frames'],'Story hash and expected duration agree with manifest'))
            guarded('PRODUCTION_CHECK',lambda:check_production(story,t,c,tr,policy))
            def replay():
                expected_trace=compile_pose(copy.deepcopy(t),node_path(root));return [finding('POSE_REPLAY',tree_close(expected_trace,tr),'Independent deterministic replay of contact, collision, rig and camera trace')]
            guarded('POSE_REPLAY_UNAVAILABLE',replay)
            for name in ('test_zero_scifi_scene.py','v74_pose.mjs','v74_scene_engine.js'):
                entries=[(k,h) for k,h in manifest['dependencies'].items() if Path(k.replace('\\','/')).name in (name,name+'.txt')]
                if not entries:out.append(unavailable('RIG_SOURCE',f'Missing source digest for {name}'));continue
                k,h=entries[0];p=safe_path(root,k.replace('\\','/'));good=p.is_file() and digest(p)==h
                out.append(finding('RIG_SOURCE',good,('Recorded rig/pose/drawing source matches installed bytes' if good else 'Recorded rig/pose/drawing source differs from installed bytes'),{'source':name},severity='error' if manifest.get('recipe') in ('v75a_1','v75b_1') else 'warning'))
            guarded('FOLEY_UNAVAILABLE',lambda:check_foley(t,tr,ledger));guarded('STEMS_UNAVAILABLE',lambda:check_stems(paths,t,policy));guarded('MEDIA_UNAVAILABLE',lambda:check_media(paths['media'],paths,profile,policy))
    except Exception as e:out.append(unavailable('MANIFEST_INVALID',f'{type(e).__name__}: {e}'))
    order={'error':0,'warning':1,'info':2};out.sort(key=lambda f:(order[f['severity']],f['code'],json.dumps(f['location'],sort_keys=True)))
    overall='fail' if any(f['severity']=='error' and f['status']!='pass' for f in out) else 'warn' if any(f['severity']=='warning' and f['status']!='pass' for f in out) else 'pass'
    report=dict(schema=1,production_sha256=manifest.get('production_sha256'),build_sha256=digest(manifest_path) if manifest_path.is_file() else None,policy_sha256=digest(POLICY_PATH),qc_source_sha256=digest(Path(__file__)),profile=manifest.get('profile'),overall=overall,measurements={f['code']:f['evidence'] for f in out if f['code'] in ('LOUDNESS','FRAME_PTS','NATIVE_WORDS','WORD_COVERAGE','WORD_GAP','AV_ALIGNMENT')},findings=out,review_items=REVIEW)
    path=Path(report_path) if report_path else manifest_path.with_name('qc.json');md=path.with_suffix('.md')
    # Never overwrite an input artifact or manifest through --report.
    protected={manifest_path,*protected_paths}
    if path.suffix!='.json' or path.resolve() in protected or md.resolve() in protected:raise ValueError('Report output must be a separate .json path')
    if path.exists() and not tree_close(read_json(path),report):raise ValueError('Existing QC report differs; use --report with a new filename to retain audit history')
    save(path,report);temp=md.with_name(uuid.uuid4().hex+'.tmp');temp.write_text(report_text(report),encoding='utf-8');os.replace(temp,md)
    return report

def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--manifest',required=True,type=Path);p.add_argument('--root',type=Path,default=Path(__file__).resolve().parent.parent);p.add_argument('--report',type=Path);a=p.parse_args(argv)
    try:
        report=audit_manifest(a.manifest,a.root,a.report);print('QC:',report['overall'].upper());
        for f in report['findings']:
            if f['status']!='pass':print(f"{f['severity'].upper()} {f['code']}: {f['message']} {f['location']} {f['evidence']}")
        print('REPORT:',a.report or a.manifest.with_name('qc.json'));return 5 if report['overall']=='fail' else 0
    except Exception as e:print(f'QC_FAILURE: {type(e).__name__}: {e}',file=sys.stderr);return 5
if __name__=='__main__':sys.exit(main())
