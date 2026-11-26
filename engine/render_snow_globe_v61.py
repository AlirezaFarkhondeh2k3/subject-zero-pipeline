"""Subject Zero ep01: eight directed shots, original Lemo toon primitives, 24 fps.
Uses approved local rig and exact existing V6 narration caches. No model inference or network.
Run from voiceover. --preview for 540x960, --audio-only for stems. Non-destructive.
"""
import argparse, hashlib, json, math, os, shutil, sys
from pathlib import Path
import numpy as np
import soundfile as sf
from scipy.signal import resample_poly
from scipy.ndimage import maximum_filter1d, uniform_filter1d
from v4_cache import Asset, read
from v4_captions import timestamps, norm
from test_zero_scifi_scene import SCENE_JS, HTML, CANVAS, run, measure

EXPECTED=["You're alone. Who knocked?", "A piece of blue sky fell onto the empty platform.", "Six years since you saw another human. You knocked back anyway.", "For the first time in six years, the needle moved.", "The floor tipped. One bottle rolled all the way to the tracks.", "You held on. Someone was picking up your whole town.", "Through the glass, you saw a room bigger than the sky.", "Your town was a snow globe. A whole shelf of them, and only yours had answered."]
SR=48000; FPS=24

def timeline(root):
    story=read(root/'cache/v6_snow_globe/story_used.json'); lines=[s['text'] for s in story['scenes']]
    if [norm(x) for x in lines]!=[norm(x) for x in EXPECTED]:raise ValueError('This direction is for the approved eight-line snow globe story only; story differs.')
    voice=story.get('voice','am_michael');speed=float(story.get('speed',1));frame=0;shots=[];cues=[];clips=[]
    for i,line in enumerate(lines):
        asset=Asset(root/'cache/v6_snow_globe/cache','voice',dict(text=line,voice=voice,speed=speed,engine='kokoro_cpu_v6_1'),['voice.wav','tokens.json'])
        status,folder=asset.inspect()
        if status!='ready':raise RuntimeError(f'Scene {i+1} cache {status}; restore the existing V6 narration assets. No new inference attempted.')
        file=folder/'voice.wav'; length=sf.info(file).duration; rows=timestamps(line,read(folder/'tokens.json'),length)
        if not rows:raise ValueError('No timing rows')
        start=frame/FPS;lead=.40 if i!=0 else .50;vs=start+lead
        def word(w, fallback):return next((vs+r[1] for r in rows if norm(r[0])==w),vs+length*fallback)
        action=word(['knocked','fell','knocked','needle','tipped','picking','room','snow'][i],.45)
        hit=word(['knocked','platform','back','moved','tracks','town','sky','answered'][i],.85)
        if i==1:action=max(start+.35,action-.35);hit=max(action+1.05,hit)
        if i==4:hit=max(hit,action+.85)
        # Hold the shot long enough to read the action; never truncate speech.
        count=math.ceil(max(lead+length+.72,[3.5,6.5,5.2,4.1,4.7,4.2,4.6,6.4][i],hit-start+.8)*FPS);end=(frame+count)/FPS
        events=[]
        if i==0:events=[start+.12,start+.37]
        if i==2:events=[max(start+.50*(end-start),action),max(start+.50*(end-start),action)+.27]
        shots.append(dict(index=i,start=start,end=end,voice_start=vs,action=action,hit=hit,events=events,text=line));clips.append((file,vs));frame+=count
        # Keep complete phrases, not isolated two-word chunks; same approved kinetic styling.
        # Phrase boundaries authored for this exact script; preserve the natural pauses.
        breaks=[[],[5],[7],[7],[3],[3],[3],[6,11]][i]
        boundaries=[0]+[k for k in breaks if 0<k<len(rows)]+[len(rows)]
        groups=[rows[x:y] for x,y in zip(boundaries,boundaries[1:])]
        for j,group in enumerate(groups):
            words=[dict(text=w,a=vs+a,b=vs+b,native=src=='kokoro') for w,a,b,src in group]
            t1=vs+groups[j+1][0][1] if j+1<len(groups) else min(end,words[-1]['b']+.35)
            cues.append(dict(t0=words[0]['a'],t1=t1,words=words))
        print(f'{i+1}/8 {start:.2f}-{end:.2f}: {line}',flush=True)
    return dict(duration=frame/FPS,shots=shots),cues,clips

def audio(source,out,data,clips):
    dur=data['duration'];shots=data['shots'];n=round(dur*SR);music=out/'music';music.mkdir(exist_ok=True)
    (out/'events.json').write_text(json.dumps({'dur':dur,'ev':[]}),encoding='utf8')
    original=(source/'music/score.py').read_text(encoding='utf8')
    pre=original.split('# ———————————————— riser: Vask raises the remote')[0]
    reverb='# ———————————————— reverb + bus'+original.split('# ———————————————— reverb + bus',1)[1].split('# Awkward silences')[0]
    ns={'__file__':str(music/'score.py')};exec(compile(pre,'upstream instruments','exec'),ns)
    ns.update(shots=shots);exec(compile('''
for i,s in enumerate(shots):
    st=s['start']; d=s['end']-st; root=['D2','D2','D2','Eb2','D2','C2','Eb2','D2'][i]
    H.add(pad(max(.4,d-.45),[M(root)+12,M(root)+19,M(root)+25],1,780+i*40,.45),st,.23)
    B.add(bass(0,max(.4,d-.6),M(root),1,420),st+.06,.25)
    if i in (1,3,5,6):
        start,lead=theremin([(s['action']-.12,.46,M('A4')),(s['action']+.37,.68,M('Bb4'))],glide=.19,vib=.16,bright=.08)
        L.add(lead,start,.09)
    if i in (1,4,5,7):
        F.add(noise_riser(max(.3,min(1.1,s['hit']-st)),.6),max(st,s['hit']-1.1),.15)
        H.add(strings_trem(min(1.8,max(.35,s['end']-s['hit'])),[M('D4'),M('Eb4'),M('A4')],.7),s['hit'],.2)
    for at in np.arange(st+.2,s['end']-.32,max(.56,1.20-i*.085)):
        D.add(kick(.45),float(at),.105)
''','horror arrangement','exec'),ns);exec(compile(reverb,'upstream reverb','exec'),ns)
    score=np.asarray(ns['out']);score=np.stack([ns['hp'](score[:,c],30) for c in range(2)],1)
    if len(score)!=n:score=np.pad(score[:n],((0,max(0,n-len(score))),(0,0)))
    score*=.72/max(np.abs(score).max(),1e-8)
    # Brief hush before the actual globe reveal, then score returns smoothly.
    t=np.arange(n)/SR;rev=shots[-1]['action'];dip=np.clip(1-np.abs(t-(rev-.2))/.48,0,1);score*= (1-.85*dip[:,None]);fade=np.minimum(1,t/.10)*np.clip((dur-t)/.45,0,1);score*=fade[:,None]
    sys.path.insert(0,str(source.parents[2]/'core/audio'))
    from sfx import add, whoosh, thump, ding, clack, noise, bp, lp, brown, env_exp, norm, limit, creak, step, rumble, quindar
    foley=np.zeros((n,2));amb=np.zeros_like(foley);vob=np.zeros_like(foley)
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
    add(amb,lp(brown(dur),600)*fade,0,.035)
    for file,at in clips:
        voice,rate=sf.read(file,dtype='float32');assert voice.ndim==1
        voice=resample_poly(voice,SR//math.gcd(SR,rate),rate//math.gcd(SR,rate));voice=voice*.78/max(float(np.abs(voice).max()),.78);add(vob,voice,at,1,0)
    act=(np.abs(vob).max(1)>.01).astype(float)
    duck=1-.55*np.clip(uniform_filter1d(maximum_filter1d(act,int(.3*SR)),int(.15*SR)),0,1)
    mixed=vob+score*.32*duck[:,None]+foley*.8+amb*.9
    mixed=np.stack([limit(mixed[:,c],.95) for c in range(2)],1)
    for name,stem in [('narration',vob),('score',score),('foley',foley),('ambience',amb),('mix',mixed)]:
        if stem.shape!=(n,2) or not np.isfinite(stem).all():raise ValueError('Invalid '+name)
        sf.write(out/(name+'.wav'),stem,SR,subtype='PCM_24')
    return out/'mix.wav'

def film_js(data,cues):
    base=SCENE_JS.split('window.DUR=DUR;')[0].replace('__DATA__',json.dumps(data,ensure_ascii=True))
    # The pilot has no separate fall/hit now; per-shot values are in DATA.shots.
    return base+Path(__file__).with_name('snow_globe_scenes.js').read_text(encoding='utf8')+CANVAS.replace('__CUES__',json.dumps(cues,ensure_ascii=True)).replace("'NEVER','DOOR','SOMETHING','KNOCKING','STOPPED'","'ALONE','KNOCKED','SKY','FELL','NEEDLE','MOVED','TIPPED','TRACKS','TOWN','GLASS','SNOW','GLOBE','ANSWERED'")+'\nwindow.READY=true;\n'

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--root',type=Path,default=Path(__file__).resolve().parent.parent);p.add_argument('--preview',action='store_true');p.add_argument('--audio-only',action='store_true');p.add_argument('--fresh',action='store_true',help='Render picture again instead of using cache');a=p.parse_args()
    root=a.root.resolve();source=root/'runtime/lemo_style_reference/styles/scifi-toon/demo';bench=root/'runtime/lemo_style_benchmark/full';out=root/'cache/v61_snow_globe';out.mkdir(exist_ok=True)
    os.environ.update(HF_HUB_OFFLINE='1',TRANSFORMERS_OFFLINE='1',LEMO_ANGLE='swiftshader',PYTHONUTF8='1');os.environ['PATH']=str(Path(sys.prefix)/'Library/bin')+os.pathsep+os.environ['PATH'];os.environ.setdefault('PLAYWRIGHT_CHROME',r'C:\Program Files\Google\Chrome\Application\chrome.exe')
    node=root/'runtime/lemo_full_pilot/node_modules/node-win-x64/bin/node.exe'
    for f in [source/'toon.js',source/'chars.js',source/'music/score.py',bench/'core/render/video.mjs',bench/'node_modules/playwright-core/package.json',node]:
        if not f.is_file():raise FileNotFoundError(f)
    data,cues,clips=timeline(root);duration=data['duration'];print(f'Timeline {duration:.2f}s; {round(duration*FPS)} frames',flush=True)
    (out/'timeline.json').write_text(json.dumps(data,indent=2),encoding='utf8');(out/'cues.json').write_text(json.dumps(cues,indent=2),encoding='utf8')
    mix=audio(source,out,data,clips);print('Audio stems:',out,flush=True)
    if a.audio_only:return
    film=bench/'subject_zero_snow_globe_v61';film.mkdir(exist_ok=True)
    for name in ('toon.js','chars.js'):shutil.copyfile(source/name,film/name)
    js=film_js(data,cues);size='540x960' if a.preview else '1080x1920';html=HTML.replace('canvas{display:block}','canvas{display:block;width:540px;height:960px}') if a.preview else HTML
    (film/'main.js').write_text(js,encoding='utf8');(film/'index.html').write_text(html,encoding='utf8')
    key=hashlib.sha256(js.encode()+html.encode()+size.encode()+b''.join((film/name).read_bytes() for name in ('toon.js','chars.js'))).hexdigest()[:16];picture=out/('picture_'+key+'.mp4')
    if a.fresh or not picture.is_file():
        pending=out/'picture.pending.mp4';run([node,bench/'core/render/video.mjs',film,'--size',size,'--fps',str(FPS),'--workers','1','--out',pending],bench);pending.replace(picture)
    else:print('Reusing picture:',picture,flush=True)
    before=measure(mix);ln='loudnorm=I=-14:TP=-1.5:LRA=11:'+':'.join(k+'='+before[v] for k,v in [('measured_I','input_i'),('measured_TP','input_tp'),('measured_LRA','input_lra'),('measured_thresh','input_thresh'),('offset','target_offset')])+':linear=true'
    final=root/'output'/('preview.mp4' if a.preview else 'final.mp4');final.parent.mkdir(parents=True,exist_ok=True);pending=out/('preview.pending.mp4' if a.preview else 'final.pending.mp4')
    run(['ffmpeg','-nostdin','-hide_banner','-loglevel','error','-y','-i',picture,'-i',mix,'-map','0:v:0','-map','1:a:0','-c:v','copy','-af',ln,'-c:a','aac','-b:a','320k','-ar','48000','-movflags','+faststart',pending],out)
    result=json.loads(run(['ffprobe','-v','error','-show_streams','-show_format','-of','json',pending],out,True));v=next(x for x in result['streams'] if x['codec_type']=='video');au=next(x for x in result['streams'] if x['codec_type']=='audio')
    if int(v['nb_frames'])!=round(duration*FPS) or abs(float(au['duration'])-duration)>.065:raise RuntimeError('Duration check failed')
    m=measure(pending);pending.replace(final);(out/('report_preview.json' if a.preview else 'report.json')).write_text(json.dumps(dict(data,frames=int(v['nb_frames']),loudness=m,native_words=sum(w['native'] for c in cues for w in c['words']),visual_review='pending'),indent=2),encoding='utf8');print('FINAL:',final,'LUFS',m['input_i'],'TP',m['input_tp'])
if __name__=='__main__':main()
