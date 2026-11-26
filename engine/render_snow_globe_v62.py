"""V6.2 continuous-audio experiment. Install in engine/, next to V6.1.
No edits to V6.1; new voice cache, film, outputs and reports. Local Kokoro only.
--audio-only creates a mastered listening preview; --preview renders 540x960.
"""
import argparse
import hashlib
import json
import math
import os
from pathlib import Path
import shutil
import sys
import numpy as np
import soundfile as sf
from scipy.signal import resample_poly, butter, sosfilt
from scipy.ndimage import maximum_filter1d, uniform_filter1d
from v4_cache import Asset, read, save
from v4_captions import capture, timestamps, norm
from render_snow_globe_v61 import film_js, HTML, run, measure

SR, FPS = 48000, 24
LINES = (
    "You've been alone for six years, so who just knocked?",
    "Before you could move, a piece of blue sky fell and shattered across the empty platform.",
    "You followed the sound to a wall you could barely see, and knocked back.",
    "Then, for the first time in years, the pressure gauge needle began to move.",
    "The floor tilted beneath your feet, and a bottle rolled off the platform onto the tracks.",
    "You grabbed the railing, as something enormous began picking up your entire town.",
    "Through the glass, you saw a room so vast that it made the sky look small.",
    "Your town was a snow globe, surrounded by dozens of others, and only yours had answered.",
)
TEXT = ' '.join(LINES)


def rms(x):
    return float(np.sqrt(np.mean(np.square(x, dtype=np.float64))))


def speech(root, out):
    old = read(root/'cache/v6_snow_globe/story_used.json')
    spec = dict(text=TEXT, voice=old.get('voice','am_michael'), speed=float(old.get('speed',1)), engine='kokoro_cpu_v62_continuous_1')
    asset = Asset(out/'cache','voice',spec,['voice.wav','tokens.json'])
    def build(folder):
        from kokoro import KPipeline
        pipe=KPipeline(lang_code='a',device='cpu',repo_id='hexgrad/Kokoro-82M')
        capture(pipe,spec,folder)
    print('Continuous narration:',asset.inspect()[0], '| voice:',spec['voice'],flush=True)
    folder=asset.get(build)
    voice,rate=sf.read(folder/'voice.wav',dtype='float32')
    if voice.ndim!=1 or not len(voice) or not np.isfinite(voice).all(): raise ValueError('Invalid narration')
    rows=timestamps(TEXT,read(folder/'tokens.json'),len(voice)/rate)
    if len(rows)!=len(TEXT.split()) or sum(r[3]=='kokoro' for r in rows)/len(rows)<.80:
        raise RuntimeError('Insufficient native word alignment; inspect Kokoro token output before rendering.')
    voice=resample_poly(voice,SR//math.gcd(SR,rate),rate//math.gcd(SR,rate))
    return voice,rows,spec


def compact_pauses(voice,rows):
    """Remove only verified quiet samples between timed words, never spoken samples.
    A .5s gap is a target, not a reason to delete breaths or speech.
    """
    threshold=max(.0008,float(np.max(np.abs(voice)))*.012)
    cuts=[]
    def quiet_cut(lo,hi,wanted):
        # Analyze 10ms RMS blocks within the safe region. Retain 20ms at either end.
        lo=max(0,math.ceil(lo*SR));hi=min(len(voice),math.floor(hi*SR));block=480
        m=(hi-lo)//block
        if m<6 or wanted<=0:return
        e=np.sqrt(np.mean(voice[lo:lo+m*block].reshape(m,block)**2,axis=1))
        edge=np.diff(np.r_[False,e<=threshold,False].astype(np.int8))
        runs=list(zip(np.flatnonzero(edge==1),np.flatnonzero(edge==-1)))
        if not runs:return
        a,b=max(runs,key=lambda q:q[1]-q[0]);a=lo+(a+2)*block;b=lo+(b-2)*block
        k=min(max(0,b-a),round(wanted*SR))
        if k<.05*SR:return
        a+=(b-a-k)//2;cuts.append((a,a+k))
    # Keep a small natural lead and tail, with no artificially inserted scene padding.
    quiet_cut(0,max(0,rows[0][1]-.04),max(0,rows[0][1]-.10))
    for left,right in zip(rows,rows[1:]):
        gap=right[1]-left[2]
        if gap>.50:quiet_cut(left[2]+.06,right[1]-.06,gap-.36)
    end=len(voice)/SR
    quiet_cut(rows[-1][2]+.06,end,max(0,end-rows[-1][2]-.32))
    cuts.sort();parts=[];pos=0
    for a,b in cuts:
        if a<pos:raise RuntimeError('Overlapping pause edits')
        chunk=voice[pos:a].copy();f=min(len(chunk),240)
        if f:chunk[-f:]*=np.linspace(1,0,f)
        if parts and len(chunk):chunk[:min(len(chunk),240)]*=np.linspace(0,1,min(len(chunk),240))
        parts.append(chunk);pos=b
    chunk=voice[pos:].copy()
    if cuts and len(chunk):chunk[:min(len(chunk),240)]*=np.linspace(0,1,min(len(chunk),240))
    parts.append(chunk);edited=np.concatenate(parts)
    def shift(t):return float(t-sum(max(0,min(t*SR,b)-a) for a,b in cuts)/SR)
    mapped=[[w,shift(a),shift(b),src] for w,a,b,src in rows]
    return edited,mapped,float(sum(b-a for a,b in cuts)/SR)


def timeline(voice,rows):
    # Voice is the master clock. Cut on the actual words, not independent scene clips.
    lead=.06;tail=.42
    voiced=np.pad(voice,(round(lead*SR),0))
    rows=[[w,a+lead,b+lead,src] for w,a,b,src in rows]
    duration=math.ceil((len(voiced)/SR+tail)*FPS)/FPS
    voiced=np.pad(voiced,(0,round(duration*SR)-len(voiced)))
    shots=[];cues=[];groups=[];offset=0
    for line in LINES:
        n=len(line.split());groups.append(rows[offset:offset+n]);offset+=n
    cuts=[0]+[round(g[0][1]*FPS)/FPS for g in groups[1:]]+[duration]
    for i,g in enumerate(groups):
        st,en=cuts[i:i+2];d=en-st
        if d<1.5:raise RuntimeError(f'Scene {i+1} too short ({d:.2f}s)')
        def word(w,fallback):return next((r[1] for r in g if norm(r[0])==w),st+d*fallback)
        a=word(['knocked','fell','knocked','gauge','tilted','something','room','snow'][i],.35)
        h=word(['knocked','shattered','back','move','tracks','town','small','answered'][i],.8)
        a=float(np.clip(a,st+.12,en-.85));h=float(np.clip(h,a+.18,en-.20))
        if i==1:
            a=max(st+.12,min(a-.24,en-1.45));h=min(en-.38,max(a+.70,h))
        if i==4:
            a=min(a,en-1.35);h=min(en-.24,max(a+.80,h))
        if i==5:a=min(a,en-1.20)
        if i==7:a=min(a,en-1.65);h=min(en-.25,max(a+1.0,h))
        events=[.12,.37] if i==0 else ([min(en-.40,max(st+.43*d,a)),min(en-.13,max(st+.43*d,a)+.26)] if i==2 else [])
        shots.append(dict(index=i,start=st,end=en,voice_start=g[0][1],action=a,hit=h,events=events,text=LINES[i]))
        print(f'{i+1}/8 {st:.2f}-{en:.2f}: {LINES[i]}',flush=True)
        # Natural phrase groups; captions remain active through the brief inter-word pauses.
        part=[]
        for row in g:
            part.append(row)
            if len(part)>=7 or (len(part)>=3 and row[0].endswith((',', '.', '?', '!', ';'))):
                cues.append(dict(t0=part[0][1],words=[dict(text=w,a=x,b=y,native=s=='kokoro') for w,x,y,s in part]));part=[]
        if part:cues.append(dict(t0=part[0][1],words=[dict(text=w,a=x,b=y,native=s=='kokoro') for w,x,y,s in part]))
    for i,c in enumerate(cues):
        end=c['words'][-1]['b']+.25
        c['t1']=min(duration,end,cues[i+1]['t0'] if i+1<len(cues) else duration)
    gaps=[max(0,r[1]-l[2]) for l,r in zip(rows,rows[1:])]
    word_time=sum(max(0,b-a) for _,a,b,_ in rows)
    # Phrase occupancy includes natural <=250ms gaps, excludes longer pauses.
    phrase_time=word_time+sum(g for g in gaps if g<=.25)
    stats=dict(duration=duration,words=len(rows),native_words=sum(r[3]=='kokoro' for r in rows),word_coverage=round(word_time/duration,4),phrase_coverage=round(phrase_time/duration,4),max_internal_word_gap=round(max(gaps,default=0),3),gaps_over_half_second=int(sum(g>.5 for g in gaps)),speech_lead=round(rows[0][1],3),speech_tail=round(duration-rows[-1][2],3))
    return dict(duration=duration,shots=shots),cues,voiced,stats


def continuous_score(source,out,data):
    dur=data['duration'];n=round(dur*SR);music=out/'music';music.mkdir(exist_ok=True)
    save(out/'events.json',{'dur':dur,'ev':[]})
    original=(source/'music/score.py').read_text(encoding='utf8')
    pre=original.split('# ———————————————— riser: Vask raises the remote')[0]
    reverb='# ———————————————— reverb + bus'+original.split('# ———————————————— reverb + bus',1)[1].split('# Awkward silences')[0]
    # Avoid off-by-one sample truncation in the upstream duration conversion.
    pre=pre.replace('N = int(DUR * SR)','N = int(round(DUR * SR))')
    ns={'__file__':str(music/'score.py'),'shots':data['shots']}
    exec(compile(pre,'upstream instruments','exec'),ns)
    exec(compile('''
# Full-length dissonant bed: no scene-based restarts or hush.
H.add(pad(DUR,[M('D3'),M('A3'),M('Eb4')],1,750,.12),0,.29)
# Overlapping secondary textures evolve over longer musical phrases.
for k,st in enumerate(np.arange(0,DUR,6.0)):
    d=min(8.2,DUR-st+.2)
    if d<.3:continue
    chord=[['D3','F3','A3'],['D3','Eb3','A3'],['D3','Ab3','Eb4'],['D3','A3','Bb3']][k%4]
    H.add(pad(d,[M(x) for x in chord],1,680+100*(k%3),.85),float(st),.16,(-1)**k*.28)
# One accelerating heartbeat pattern across the entire video, never resets at cuts.
at=.15
while at<DUR-.2:
    p=at/DUR
    D.add(kick(.55),at,.12+.08*p)
    D.add(kick(.30),at+.19,.065+.035*p)
    at+=1.16-.46*p
# Long low pulse under the score; short notes avoid expensive full-length bass synthesis.
for k,st in enumerate(np.arange(0,DUR,2.8)):
    B.add(bass(0,min(3.1,DUR-st),M('D2'),1,390),float(st),.17)
# Same recurring motif, rising with the discovery, no hard reset between scenes.
for i in (1,3,5,7):
    s=shots[i];a=max(.1,s['action']-.30);b=min(DUR-.1,a+1.8)
    if b-a>.7:
        start,lead=theremin([(a,.55,M('A4')),(a+.50,.75,M('Bb4'))],glide=.22,vib=.12,bright=.07)
        L.add(lead,start,.085+.008*i,(-1)**i*.2)
for i in (1,4,5,7):
    s=shots[i];hit=s['hit'];d=min(1.3,max(.25,hit-.08))
    F.add(noise_riser(d,.5),hit-d,.10)
    H.add(strings_trem(min(1.8,max(.35,DUR-hit)),[M('D4'),M('Eb4'),M('A4')],.6),hit,.11)
''','continuous horror arrangement','exec'),ns)
    exec(compile(reverb,'upstream reverb','exec'),ns)
    score=np.asarray(ns['out'],dtype=np.float32)
    score=np.stack([ns['hp'](score[:,c],30) for c in range(2)],1).astype(np.float32)
    if len(score)!=n:score=np.pad(score[:n],((0,max(0,n-len(score))),(0,0)))
    t=np.arange(n,dtype=np.float32)/SR
    # A low sustained tonal layer prevents empty gaps even under the dynamic score.
    drone=(np.sin(2*np.pi*73.416*t)+.24*np.sin(2*np.pi*77.782*t))*.022
    score+=drone[:,None]
    score*= (np.clip(t/.08,0,1)*np.clip((dur-t)/.28,0,1))[:,None]
    return score


def mix_audio(source,out,data,voice):
    dur=data['duration'];shots=data['shots'];n=round(dur*SR)
    score=continuous_score(source,out,data)
    sys.path.insert(0,str(source.parents[2]/'core/audio'))
    from sfx import add, whoosh, thump, ding, clack, noise, bp, lp, brown, env_exp, norm, limit, creak, step, rumble, quindar
    foley=np.zeros((n,2),dtype=np.float32)
    for i,s in enumerate(shots):
        st,a,h=s['start'],s['action'],s['hit']
        for e in s['events']:add(foley,thump(.9,112),e,.23,.23);add(foley,clack(.72),e,.10,.23)
        if i==1:
            add(foley,whoosh(h-a),a,.11,.15);add(foley,thump(1,105),h,.26,.25)
            add(foley,norm(bp(noise(.26),1700,10500)*env_exp(.26,.035)),h,.22,.25)
            for j in range(6):add(foley,clack(1.4+j*.16),h+.04+j*.065,.07/(1+j*.13),(-1)**j*.25)
            add(foley,ding(.65),h,.095,.2)
        if i==2:
            for e in np.linspace(st+.28,st+.38*(s['end']-st),4):add(foley,step(.7),float(e),.10,-.12)
        if i==3:add(foley,quindar(.7,1250),a,.10,0);add(foley,clack(1.2),h,.12,0)
        if i==4:
            add(foley,rumble(max(.6,h-a)),a,.20,0);add(foley,creak(.7),a+.15,.11,-.2)
            for e in np.linspace(a,h,7):add(foley,clack(.95),float(e),.065,.25)
            add(foley,thump(.8,180),h,.16,.22)
        if i==5:add(foley,rumble(max(.7,s['end']-a-.15)),a,.23,0);add(foley,creak(.9),a,.11,.2)
        if i==6:add(foley,whoosh(1.2),a,.095,.17)
        if i==7:add(foley,whoosh(1.25),a,.10,0);add(foley,ding(.5),h,.07,0)
    t=np.arange(n,dtype=np.float32)/SR
    # Continuous environmental bed, subtly changing from the platform to the giant room.
    a=shots[6]['start'];blend=np.clip((t-(a-.9))/1.8,0,1)
    air=bp(noise(dur),85,650);air/=max(rms(air),1e-8)
    room=bp(noise(dur),45,280);room/=max(rms(room),1e-8)
    amb=(air*(1-blend)+room*blend)*.009 + .003*np.sin(2*np.pi*59.7*t)
    amb=np.column_stack((amb,amb*.93+bp(noise(dur),120,420)*.008)).astype(np.float32)
    amb*= (np.clip(t/.05,0,1)*np.clip((dur-t)/.22,0,1))[:,None]
    # Dry centered narration, with mild compression; no scene-shaped voice envelopes.
    voice=sosfilt(butter(2,65,'high',fs=SR,output='sos'),voice).astype(np.float32)
    active=np.abs(voice)>.014
    speech_rms=rms(voice[active]) if active.any() else rms(voice)
    if speech_rms<.005:raise RuntimeError('Narration is silent')
    voice*=.145/speech_rms
    voice=(.78*np.tanh(voice/.78)).astype(np.float32)
    vob=np.column_stack((voice,voice))
    # Smooth RMS envelope rather than a binary per-scene switch. Music stays audible.
    power=uniform_filter1d(voice*voice,size=int(.055*SR))
    act=np.clip((np.sqrt(np.maximum(power,0))-.008)/.07,0,1)
    act=uniform_filter1d(maximum_filter1d(act,size=int(.22*SR)),size=int(.20*SR))
    duck=1-.34*act
    score*=.047/max(rms(score),1e-8)
    score*=duck[:,None]
    foley*=.60*(1-.20*act[:,None])
    mix=vob+score+foley+amb
    mix=np.stack([limit(mix[:,c],.92) for c in range(2)],1)
    for name,stem in [('narration',vob),('score',score),('foley',foley),('ambience',amb),('mix',mix)]:
        if stem.shape!=(n,2) or not np.isfinite(stem).all():raise ValueError('Invalid '+name)
        sf.write(out/(name+'.wav'),stem,SR,subtype='PCM_24')
    # Verify the actual music bed has no silent interior 250ms window.
    k=SR//4;interior=score[k:-k];m=len(interior)//k
    floor=float(np.sqrt(np.mean(interior[:m*k].reshape(m,k,2)**2,axis=(1,2))).min())
    print(f'Continuous music minimum interior 250ms RMS: {20*np.log10(max(floor,1e-12)):.1f} dBFS',flush=True)
    if floor<.003:raise RuntimeError('Music bed unexpectedly silent')
    return out/'mix.wav',dict(minimum_music_250ms_rms_dbfs=round(float(20*np.log10(floor)),2),mixed_score_rms=round(rms(score),5),narration_active_rms=round(rms(voice[np.abs(voice)>.014]),5))


def loudnorm(path):
    m=measure(path)
    return 'loudnorm=I=-14:TP=-1.5:LRA=11:'+':'.join(k+'='+m[v] for k,v in [('measured_I','input_i'),('measured_TP','input_tp'),('measured_LRA','input_lra'),('measured_thresh','input_thresh'),('offset','target_offset')])+':linear=true'


def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--audio-only',action='store_true');p.add_argument('--preview',action='store_true');p.add_argument('--fresh',action='store_true');p.add_argument('--root',type=Path,default=Path(__file__).resolve().parent.parent);a=p.parse_args()
    root=a.root.resolve();out=root/'cache/v62_snow_globe';out.mkdir(parents=True,exist_ok=True);output=root/'output';output.mkdir(exist_ok=True)
    source=root/'runtime/lemo_style_reference/styles/scifi-toon/demo';bench=root/'runtime/lemo_style_benchmark/full';node=root/'runtime/lemo_full_pilot/node_modules/node-win-x64/bin/node.exe'
    os.environ.update(HF_HUB_OFFLINE='1',TRANSFORMERS_OFFLINE='1',LEMO_ANGLE='swiftshader',PYTHONUTF8='1')
    os.environ['PATH']=str(Path(sys.prefix)/'Library/bin')+os.pathsep+os.environ['PATH'];os.environ.setdefault('PLAYWRIGHT_CHROME',r'C:\Program Files\Google\Chrome\Application\chrome.exe')
    for f in [source/'toon.js',source/'chars.js',source/'music/score.py',source.parents[2]/'core/audio/sfx.py',root/'cache/v6_snow_globe/story_used.json']:
        if not f.is_file():raise FileNotFoundError(f)
    if not a.audio_only:
        for f in [bench/'core/render/video.mjs',bench/'node_modules/playwright-core/package.json',node]:
            if not f.is_file():raise FileNotFoundError(f)
    voice,rows,spec=speech(root,out);voice,rows,removed=compact_pauses(voice,rows)
    data,cues,voice,stats=timeline(voice,rows);dur=data['duration'];stats['silence_removed_seconds']=round(removed,3);stats['voice']=spec['voice']
    save(out/'timeline.json',data);save(out/'cues.json',cues);save(out/'story.json',{'text':TEXT,'lines':LINES,**spec})
    mix,metrics=mix_audio(source,out,data,voice);stats.update(metrics);ln=loudnorm(mix)
    pending=out/'audio.pending.m4a';final=output/'v62_audio.m4a'
    run(['ffmpeg','-nostdin','-hide_banner','-loglevel','error','-y','-i',mix,'-af',ln,'-c:a','aac','-b:a','320k','-ar','48000',pending],out);stats['audio_loudness']=measure(pending);pending.replace(final)
    save(out/'audio_report.json',stats);print(json.dumps(stats,indent=2),flush=True);print('LISTEN:',final,flush=True)
    if a.audio_only:return
    film=bench/'subject_zero_snow_globe_v62';film.mkdir(exist_ok=True)
    for name in ('toon.js','chars.js'):shutil.copyfile(source/name,film/name)
    js=film_js(data,cues);size='540x960' if a.preview else '1080x1920';html=HTML.replace('canvas{display:block}','canvas{display:block;width:540px;height:960px}') if a.preview else HTML
    (film/'main.js').write_text(js,encoding='utf8');(film/'index.html').write_text(html,encoding='utf8')
    key=hashlib.sha256(js.encode()+html.encode()+size.encode()+b''.join((film/name).read_bytes() for name in ('toon.js','chars.js'))).hexdigest()[:16];picture=out/('picture_'+key+'.mp4')
    if a.fresh or not picture.is_file():
        pending=out/'picture.pending.mp4';run([node,bench/'core/render/video.mjs',film,'--size',size,'--fps',str(FPS),'--workers','1','--out',pending],bench);pending.replace(picture)
    final=output/('v62_preview.mp4' if a.preview else 'v62_final.mp4');pending=out/'video.pending.mp4'
    run(['ffmpeg','-nostdin','-hide_banner','-loglevel','error','-y','-i',picture,'-i',mix,'-map','0:v:0','-map','1:a:0','-c:v','copy','-af',ln,'-c:a','aac','-b:a','320k','-ar','48000','-movflags','+faststart',pending],out)
    probe=json.loads(run(['ffprobe','-v','error','-show_streams','-show_format','-of','json',pending],out,True));v=next(x for x in probe['streams'] if x['codec_type']=='video');au=next(x for x in probe['streams'] if x['codec_type']=='audio')
    if int(v['nb_frames'])!=round(dur*FPS) or abs(float(au['duration'])-dur)>.065:raise RuntimeError('Video/audio duration mismatch')
    stats['video_loudness']=measure(pending);stats['frames']=int(v['nb_frames']);stats['resolution']=size;save(out/('preview_report.json' if a.preview else 'report.json'),stats);pending.replace(final)
    print('FINAL:',final,flush=True)

if __name__=='__main__':main()
