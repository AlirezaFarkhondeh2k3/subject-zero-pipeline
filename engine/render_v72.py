"""V7.2: JSON-controlled multi-environment scenes; approved V6.2 audio architecture.
Install next to V6.2 in engine/. Does not modify approved outputs. Local inference only.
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
from render_snow_globe_v61 import HTML, run, measure

SR, FPS = 48000, 24
import re
from test_zero_scifi_scene import SCENE_JS, CANVAS
from render_snow_globe_v62 import compact_pauses

OBJECTS = {'clock': {'stopped','reverse'}, 'board': {'flicker','static'}, 'train': {'arrive','open','static'}}
OBJECTS.update({'phone': {'static','ring','message'}, 'door': {'static','open','lock'}, 'monitor': {'static','flicker','change'}, 'vehicle': {'static','arrive','depart'}, 'window': {'static','reveal','darken'}, 'equipment': {'static','activate','alarm'}})
ENVIRONMENTS = {'station','bedroom','laboratory','city','bunker','forest','spaceship'}
EFFECTS = {'none','darkness','rain','flicker','smoke','power_failure'}
MOTIONS = {'idle','walk','enter','recoil','look_up','raise','point','startle','run','sit','fall','hide','grab','interact'}
SOUNDS = {'none','announcement','electric','arrival','door','tension','reveal','phone','alarm','power','impact','footsteps'}

def validate(story):
    def require(test, message):
        if not test: raise ValueError(message)
    require(story.get('schema')==1, 'Expected schema 1')
    require(isinstance(story.get('id'),str) and re.fullmatch(r'[a-z][a-z0-9_]{0,47}',story['id']), 'Invalid story id')
    require(story.get('voice','am_michael')=='am_michael', 'Only approved am_michael voice supported in V7.2')
    require(.85 <= float(story.get('speed',1)) <= 1.15, 'Speed must be .85–1.15')
    scenes=story.get('scenes');require(isinstance(scenes,list) and 2<=len(scenes)<=12,'Expected 2–12 scenes')
    for i,s in enumerate(scenes):
        label=f'Scene {i+1}: '
        require(isinstance(s.get('text'),str) and 5<=len(s['text'].split())<=50,label+'Expected 5–50 narration words')
        words=[norm(w) for w in s['text'].split()]
        for key in ('action_word','hit_word'):
            require(isinstance(s.get(key),str) and norm(s[key]) in words,label+key+' must occur in narration')
        require(words.index(norm(s['action_word']))<=words.index(norm(s['hit_word'])),label+'action must precede hit')
        require(s.get('environment') in ENVIRONMENTS,label+'Unsupported environment')
        require(s.get('effect','none') in EFFECTS,label+'Unsupported environmental effect')
        require(s.get('sound','none') in SOUNDS,label+'Unsupported sound')
        require(0<=float(s.get('tension',.5))<=1,label+'Invalid tension')
        cam=s.get('camera',{});require('from' in cam,label+'Missing camera')
        require(0<=float(cam.get('shake',0))<=30,label+'Invalid camera shake')
        for c in [cam['from'],cam.get('to',cam['from'])]:
            require(isinstance(c,list) and len(c)==3 and all(isinstance(x,(int,float)) and math.isfinite(x) for x in c) and .65<=c[2]<=2.5,label+'Invalid camera')
        require(isinstance(s.get('objects'),list) and isinstance(s.get('actors'),list),label+'Missing objects/actors')
        require(len(s['objects'])<=8 and len(s['actors'])<=4,label+'Too many objects/actors')
        for obj in s['objects']+s['actors']:
            for k in ('x','y'):require(isinstance(obj.get(k),(int,float)) and math.isfinite(obj[k]) and -1000<=obj[k]<=2500,label+'Invalid '+k)
            require(.2<=float(obj.get('scale',1))<=3,label+'Invalid scale')
        for obj in s['objects']:
            ty=obj.get('type');require(ty in OBJECTS and obj.get('motion','static' if ty!='clock' else 'stopped') in OBJECTS[ty],label+'Unknown object or motion')
            if ty in ('board','monitor','phone'):
                for lines in [obj.get('lines'),obj.get('after',obj.get('lines'))]:require(isinstance(lines,list) and 1<=len(lines)<=3 and all(isinstance(x,str) and 1<=len(x)<=22 for x in lines),label+'Display needs 1–3 short lines')
        for actor in s['actors']:
            require(actor.get('motion','idle') in MOTIONS,label+'Unknown actor action')
            require(0<=float(actor.get('begin',.08))<float(actor.get('finish',.88))<=1,label+'Invalid motion range')
            require(-2<=float(actor.get('delay',0))<=2,label+'Invalid delay')
            for k in ('to_x','to_y','to_scale'):
                if k in actor:require(isinstance(actor[k],(int,float)) and math.isfinite(actor[k]) and (.2<=actor[k]<=3 if k=='to_scale' else -1000<=actor[k]<=2500),label+'Invalid '+k)
            if 'target' in actor:
                require(actor['motion'] in ('grab','interact') and isinstance(actor['target'],int) and 0<=actor['target']<len(s['objects']),label+'Invalid target object index')
            if actor.get('motion') in ('grab','interact'):
                require('target' in actor,label+'Interaction requires target index')
                obj=s['objects'][actor['target']];require(math.hypot(obj['x']-actor['x'],obj['y']-(actor['y']-214*actor.get('scale',1)))<=420*actor.get('scale',1),label+'Interaction target too far away')
    require(len(' '.join(s['text'] for s in scenes).split())<=220,'Story too long for initial short-form engine')
    return story


def rms(x):
    return float(np.sqrt(np.mean(np.square(x, dtype=np.float64))))


def speech(story, out):
    TEXT = " ".join(s["text"] for s in story["scenes"])
    old = story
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


def timeline(voice,rows,story):
    LINES = [s["text"] for s in story["scenes"]]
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
        scene=story['scenes'][i]
        a=word(norm(scene['action_word']),.35);h=word(norm(scene['hit_word']),.8)
        a=float(np.clip(a,st+.10,en-.85));h=float(np.clip(h,a+.25,en-.12))
        shots.append(dict(scene,index=i,start=st,end=en,voice_start=g[0][1],action=a,hit=h))
        print(f'{i+1}/{len(LINES)} {st:.2f}-{en:.2f}: {LINES[i]}',flush=True)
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
for i,s in enumerate(shots):
    if s.get('tension',.5)<.4:continue
    a=max(.1,s['action']-.30);b=min(DUR-.1,a+1.8)
    if b-a>.7:
        start,lead=theremin([(a,.55,M('A4')),(a+.50,.75,M('Bb4'))],glide=.22,vib=.12,bright=.07)
        L.add(lead,start,.075+.065*s.get('tension',.5),(-1)**i*.2)
for s in shots:
    if s.get('tension',.5)<.6:continue
    hit=s['hit'];d=min(1.3,max(.25,hit-.08))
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
    for s in shots:
        st,a,h=s['start'],s['action'],s['hit'];cue=s.get('sound','none')
        if cue=='announcement':add(foley,quindar(.65,840),a,.11,0);add(foley,quindar(.4,640),a+.25,.09,0)
        elif cue=='electric':add(foley,clack(.7),a,.12,0);add(foley,quindar(.6,1250),a,.10,0)
        elif cue=='arrival':add(foley,rumble(max(.6,h-a)),a,.23,0);add(foley,whoosh(max(.25,h-a)),a,.12,-.15);add(foley,thump(.8,100),h,.18,0)
        elif cue=='door':add(foley,creak(max(.3,h-a)),a,.13,0);add(foley,clack(.9),h,.14,0)
        elif cue=='tension':add(foley,whoosh(.6),a,.09,0);add(foley,thump(.6,95),h,.12,0)
        elif cue=='reveal':add(foley,quindar(.5,1050),a,.10,0);add(foley,ding(.6),h,.08,0)
        elif cue=='phone':add(foley,quindar(.45,860),a,.13,0);add(foley,quindar(.42,1050),a+.3,.11,0)
        elif cue=='alarm':add(foley,quindar(.55,620),a,.11,0);add(foley,quindar(.55,780),a+.6,.11,0)
        elif cue=='power':add(foley,rumble(.8),a,.15,0);add(foley,clack(.5),h,.11,0)
        elif cue=='impact':add(foley,whoosh(.45),a,.10,0);add(foley,thump(.75,85),h,.18,0)
        elif cue=='footsteps':add(foley,step(.7),a,.11,0)
        for actor in s['actors']:
            if actor.get('motion') in ('walk','enter','recoil','run'):
                length=s['end']-st;lo=st+length*actor.get('begin',.08);hi=st+length*actor.get('finish',.88)
                for at in np.arange(lo+.15,hi,.30 if actor.get('motion')=='run' else .45):add(foley,step(.7),float(at),.085,0)
    t=np.arange(n,dtype=np.float32)/SR
    # Continuous environmental bed with scene-dependent, crossfaded tone.
    levels={'station':.25,'bedroom':.45,'city':.15,'bunker':.8,'laboratory':.7,'forest':.08,'spaceship':.92}
    blend=np.full(n,levels[shots[0]['environment']],dtype=np.float32)
    for prev,nxt in zip(shots,shots[1:]):
        at=nxt['start'];blend+=(levels[nxt['environment']]-levels[prev['environment']])*np.clip((t-(at-.55))/1.1,0,1)
    blend=np.clip(blend,0,1)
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


def film_js(data,cues,story):
    base=SCENE_JS.split('window.DUR=DUR;')[0].replace('__DATA__',json.dumps(data,ensure_ascii=True))
    captions=CANVAS.replace('__CUES__',json.dumps(cues,ensure_ascii=True))
    words=','.join(json.dumps(w.upper()) for w in story.get('impact_words',[]))
    captions=captions.replace("'NEVER','DOOR','SOMETHING','KNOCKING','STOPPED'",words)
    # Keep the approved rig; allow bent legs for the seated pose.
    base=base.replace('ank=[i*31+dx,-18]', 'ank=[i*31+dx+(P.sit??0)*58,-18-(P.sit??0)*28]')
    path=Path(__file__).with_name('v72_scene_engine.js')
    if not path.is_file():path=path.with_suffix('.js.txt')
    return base+path.read_text(encoding='utf8')+captions+'\nwindow.READY=true;\n'

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('story',type=Path);p.add_argument('--validate-only',action='store_true');p.add_argument('--audio-only',action='store_true');p.add_argument('--preview',action='store_true');p.add_argument('--fresh',action='store_true');p.add_argument('--root',type=Path,default=Path(__file__).resolve().parent.parent);a=p.parse_args()
    story=validate(read(a.story));print('Validated story:',story['id'],flush=True)
    if a.validate_only:return
    root=a.root.resolve();out=root/'cache'/('v72_'+story['id']);out.mkdir(parents=True,exist_ok=True);output=root/'output';output.mkdir(exist_ok=True)
    source=root/'runtime/lemo_style_reference/styles/scifi-toon/demo';bench=root/'runtime/lemo_style_benchmark/full';node=root/'runtime/lemo_full_pilot/node_modules/node-win-x64/bin/node.exe'
    os.environ.update(HF_HUB_OFFLINE='1',TRANSFORMERS_OFFLINE='1',LEMO_ANGLE='swiftshader',PYTHONUTF8='1')
    os.environ['PATH']=str(Path(sys.prefix)/'Library/bin')+os.pathsep+os.environ['PATH'];os.environ.setdefault('PLAYWRIGHT_CHROME',r'C:\Program Files\Google\Chrome\Application\chrome.exe')
    for f in [source/'toon.js',source/'chars.js',source/'music/score.py',source.parents[2]/'core/audio/sfx.py']:
        if not f.is_file():raise FileNotFoundError(f)
    if not a.audio_only:
        for f in [bench/'core/render/video.mjs',bench/'node_modules/playwright-core/package.json',node]:
            if not f.is_file():raise FileNotFoundError(f)
    voice,rows,spec=speech(story,out);voice,rows,removed=compact_pauses(voice,rows)
    data,cues,voice,stats=timeline(voice,rows,story);dur=data['duration'];stats['silence_removed_seconds']=round(removed,3);stats['voice']=spec['voice']
    save(out/'timeline.json',data);save(out/'cues.json',cues);save(out/'story.json',story)
    mix,metrics=mix_audio(source,out,data,voice);stats.update(metrics);ln=loudnorm(mix)
    pending=out/'audio.pending.m4a';final=output/('v72_'+story['id']+'_audio.m4a')
    run(['ffmpeg','-nostdin','-hide_banner','-loglevel','error','-y','-i',mix,'-af',ln,'-c:a','aac','-b:a','320k','-ar','48000',pending],out);stats['audio_loudness']=measure(pending);pending.replace(final)
    save(out/'audio_report.json',stats);print(json.dumps(stats,indent=2),flush=True);print('LISTEN:',final,flush=True)
    if a.audio_only:return
    film=bench/('v72_'+story['id']);film.mkdir(exist_ok=True)
    for name in ('toon.js','chars.js'):shutil.copyfile(source/name,film/name)
    js=film_js(data,cues,story);size='540x960' if a.preview else '1080x1920';html=HTML.replace('canvas{display:block}','canvas{display:block;width:540px;height:960px}') if a.preview else HTML
    (film/'main.js').write_text(js,encoding='utf8');(film/'index.html').write_text(html,encoding='utf8')
    key=hashlib.sha256(js.encode()+html.encode()+size.encode()+b''.join((film/name).read_bytes() for name in ('toon.js','chars.js'))).hexdigest()[:16];picture=out/('picture_'+key+'.mp4')
    if a.fresh or not picture.is_file():
        pending=out/'picture.pending.mp4';run([node,bench/'core/render/video.mjs',film,'--size',size,'--fps',str(FPS),'--workers','1','--out',pending],bench);pending.replace(picture)
    final=output/('v72_'+story['id']+('_preview.mp4' if a.preview else '_final.mp4'));pending=out/'video.pending.mp4'
    run(['ffmpeg','-nostdin','-hide_banner','-loglevel','error','-y','-i',picture,'-i',mix,'-map','0:v:0','-map','1:a:0','-c:v','copy','-af',ln,'-c:a','aac','-b:a','320k','-ar','48000','-movflags','+faststart',pending],out)
    probe=json.loads(run(['ffprobe','-v','error','-show_streams','-show_format','-of','json',pending],out,True));v=next(x for x in probe['streams'] if x['codec_type']=='video');au=next(x for x in probe['streams'] if x['codec_type']=='audio')
    if int(v['nb_frames'])!=round(dur*FPS) or abs(float(au['duration'])-dur)>.065:raise RuntimeError('Video/audio duration mismatch')
    stats['video_loudness']=measure(pending);stats['frames']=int(v['nb_frames']);stats['resolution']=size;save(out/('preview_report.json' if a.preview else 'report.json'),stats);pending.replace(final)
    print('FINAL:',final,flush=True)

if __name__=='__main__':main()
