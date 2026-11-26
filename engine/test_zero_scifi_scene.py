"""One-scene Sci-Fi Toon quality gate. Uses the unchanged upstream toon.js and chars.js.
Requires the already successful full Lemo benchmark and the V6 scene narration cache.
New station art and Zero rig, original Lemo music instruments and effects, clean narration.
"""
import argparse, hashlib, json, math, os, shutil, sys, subprocess, wave
from pathlib import Path
import numpy as np
import soundfile as sf
from scipy.signal import resample_poly
from scipy.ndimage import maximum_filter1d, uniform_filter1d
from v4_cache import Asset, read
from v4_captions import timestamps
from upgrade_lemo_pilot import CANVAS
from run_lemo_reference_fixed import run, measure

SCENE_JS = "import {init,frame,push,pop,translate,rotate,scale,shape,fillOnly,stroke,ell,rr,rect,spline,noodle,text,S,g} from './toon.js';\nimport {hand} from './chars.js';\nimport {clamp,lerp,ss,seg,hash} from '/core/lib.js';\nconst canvas=document.querySelector('canvas'); init(canvas);\nconst DATA=__DATA__, DUR=DATA.duration, HIT=DATA.hit, FALL=DATA.fall;\nconst col={hood:'#743449',shade:'#4a293d',light:'#995064',face:'#f2eee8',fs:'#c1c0ce',pants:'#3e4050',ps:'#262735',shoe:'#242432'};\nconst poly=(p,fill,lw=5)=>shape(p,{fill,lw});\nconst box=(x,y,w,h,fill,lw=4)=>shape(rect(x,y,w,h),{fill,lw});\nconst flat=(p,c)=>fillOnly(p,c,{boil:0});\nconst sm=(t,a,b)=>ss(seg(t,a,b));\n// New character artwork, using the Gary rig's feet-origin, noodle limbs, layered arms and hand primitive.\nfunction zero(P){\n push();translate(P.x,P.y);scale(P.s??1); const bob=P.bob??0;\n for(const [i,dx] of [[-1,-P.step],[1,P.step]]){\n   const hip=[i*25,-102+bob],ank=[i*31+dx,-18];\n   shape(noodle(hip,ank,i*5,39,30),{fill:col.pants,lw:6,shade:()=>flat(rect(ank[0],-140,85,150),col.ps)});\n   shape(spline([[ank[0]-23,-4],[ank[0]-19,-26],[ank[0]+12,-28],[ank[0]+39,-10],[ank[0]+37,0],[ank[0]-19,2]]),{fill:col.shoe,lw:6,shade:()=>flat(rect(ank[0]-45,-4,110,14),'#555363')});\n }\n push();translate(0,bob);rotate(P.lean);\n const arm=(sx,h)=>{const sh=[sx*55,-214],hp=[sh[0]+h[0],sh[1]+h[1]];shape(noodle(sh,hp,sx*17,37,28),{fill:col.hood,lw:6,shade:()=>flat(rect(hp[0]-2,-390,180,400),col.shade)});hand(hp[0],hp[1],Math.atan2(h[1],h[0]),16,col.face,{fist:P.fist,lw:5});};\n arm(-1,P.left);\n shape(spline([[0,-252],[53,-236],[69,-181],[58,-107],[0,-99],[-57,-107],[-72,-183],[-54,-235]]),{fill:col.hood,lw:7,shade:()=>flat([[15,-260],[88,-240],[100,-80],[20,-80],[40,-154]],col.shade)});\n shape(spline([[-46,-142],[-34,-126],[30,-126],[45,-142],[23,-154],[-23,-154]]),{fill:col.shade,lw:4});\n stroke([[-20,-238],[-17,-204]],4,{line:'#c0a8ae'});stroke([[19,-237],[15,-203]],4,{line:'#c0a8ae'});\n push();translate(0,-305);rotate(P.tilt);\n shape(ell(0,-2,88,103),{fill:col.hood,lw:7,shade:()=>flat([[18,-115],[108,-110],[110,120],[32,110],[52,-2]],col.shade)});\n shape(ell(0,-8,69,83),{fill:col.face,lw:6,shade:()=>flat([[30,-100],[85,-90],[88,90],[7,85],[44,35]],col.fs)});\n const lx=P.look*9,ly=P.up*-15;for(const x of [-25,25])shape(ell(x+lx,-14+ly,10+P.shock*2,19+P.shock*4,24),{fill:'#151421',stroke:false,boil:.2});\n pop();arm(1,P.right);pop();pop();\n}\nfunction station(){\n flat(rect(-1000,-1000,3100,3700),'#29394d');\n flat(rect(-350,-50,1900,720),'#6385a3');\n flat(rect(-350,-50,1900,200),'#7195af');flat(rect(-350,510,1900,170),'#9baeb6');\n // distant skyline visible beyond platform tracks\n for(let i=0;i<11;i++){let x=i*135-150, y=530-hash(i+12)*155;box(x,y,105,750-y,i%2?'#526475':'#43576b',3);for(let k=0;k<3;k++)flat(rect(x+15+k*28,y+30,11,18),'#a2adab');}\n flat(rect(-700,663,2600,820),'#48515e');\n poly([[-700,690],[1800,690],[1800,785],[-700,785]],'#2d3646',5);\n for(let j=0;j<2;j++){let y=750+j*85;for(let x=-500;x<1700;x+=95)poly([[x,y],[x+27,y],[x+57,y+48],[x+17,y+48]],'#5f5358',3);stroke([[-650,y+13],[1800,y+13]],9,{line:'#a9a2a0'});}\n poly([[-650,870],[1750,870],[1750,2200],[-650,2200]],'#83858a',5);\n flat(rect(-650,875,2400,31),'#d1ad58');stroke([[-650,920],[1750,920]],5,{line:'#474955'});\n for(let i=-4;i<10;i++)stroke([[i*180,925],[i*320-200,2200]],3,{line:'#656775',boil:.1});\n for(let y of [1010,1155,1370,1670,2050])stroke([[-650,y],[1750,y]],3,{line:'#686977',boil:.1});\n // station canopy, pillar, sign, bench: new environment using original toon primitives\n poly([[-650,-250],[1750,-250],[1750,140],[1240,230],[-650,280]],'#344252',7);\n poly([[-650,250],[1750,100],[1750,160],[-650,340]],'#64707c',6);\n for(const x of [65,995]){box(x,220,42,650,'#545e6c',6);flat(rect(x+7,225,9,635),'#9298a0');}\n shape(rr(118,370,420,90,9),{fill:'#223445',lw:6});text('PLATFORM  03',328,416,{font:'bold 35px Arial',fill:'#e8e0cd'});\n for(const x of [705,825])box(x,793,18,75,'#363e4a',4);shape(rr(668,753,220,45,10),{fill:'#6c514f',lw:5});shape(rr(668,705,220,39,8),{fill:'#82615b',lw:5});\n}\nfunction shard(x,y,sz,angle){push();translate(x,y);rotate(angle);scale(sz);const p=[[-68,-23],[-21,-72],[63,-43],[78,18],[12,66],[-62,39]];shape(p,{fill:'#439cdd',lw:6,shade:()=>{flat([[-75,-25],[-20,-69],[63,-43],[7,-13],[-36,13]],'#9ad9ee');flat([[8,0],[78,18],[12,66],[-10,34]],'#24639c');}});stroke([[-21,-72],[7,-13],[78,18]],3,{line:'#c9eef6'});pop();}\nfunction debris(t){const d=t-HIT;for(let k=0;k<15;k++){const angle=hash(k+20)*Math.PI,vel=65+hash(k+45)*260;let x=720+Math.cos(angle)*vel*Math.min(d,1.4),y=1115-Math.max(0,Math.sin(angle)*vel*d-190*d*d);let size=7+hash(k+77)*15;push();translate(x,y);rotate(k*.6+d*2*(k%2?1:-1));poly([[-size,-size*.5],[size*.7,-size],[size*.8,size*.5],[-size*.3,size]],k%3?'#62b3e9':'#b4e8f2',3);pop();}}\nwindow.DUR=DUR;\nwindow.render=function(t){\n frame(t,{amp:1.3});S.lwScale=1;g.fillStyle='#263449';g.fillRect(0,0,1080,1920);\n const q=Math.floor(t*12)/12, shock=sm(q,FALL-.25,FALL+.15),recoil=sm(q,HIT-.12,HIT+.16)*(1-.55*sm(q,HIT+.25,HIT+1));\n let cx=540,cy=910,z=1;\n if(t<FALL){z=1.04+.07*sm(t,0,FALL);cx=490;cy=825;}\n else if(t<HIT+.55){z=1.0;cx=lerp(510,595,sm(t,FALL,HIT));cy=lerp(680,930,sm(t,FALL,HIT));}\n else {z=1.15+.13*sm(t,HIT+.55,DUR);cx=540;cy=920;}\n const shake=t>=HIT?Math.sin((t-HIT)*52)*Math.exp(-(t-HIT)*12)*12:0;\n push();translate(540+shake,910);scale(z);translate(-cx,-cy);station();\n const look=shock*(1-.7*sm(q,HIT,HIT+.6));const step=22*recoil;\n // Pose changes: look up, arms lift, recoil, settle with gaze on debris.\n zero({x:330-63*recoil,y:1150,s:1.10,step,bob:5*Math.sin(q*3)-20*recoil,lean:-.09*shock-.22*recoil,tilt:-.19*look+.19*sm(q,HIT+.2,HIT+.8),look:1,up:look,shock:Math.max(shock*.55,recoil),left:[-10-45*recoil,86-62*recoil],right:[20+34*shock,85-83*shock+43*sm(q,HIT+.55,HIT+1.1)],fist:false});\n if(t>=FALL&&t<HIT){const p=seg(t,FALL,HIT),y=lerp(195,1095,p*p);const x=lerp(787,720,p);shard(x,y,.67+.30*p,p*.75-.35);}\n if(t>=HIT){debris(t);if(t<HIT+.21){let r=80+seg(t,HIT,HIT+.21)*130;for(let k=0;k<9;k++){let a=k*.67;stroke([[720+Math.cos(a)*r*.4,1115+Math.sin(a)*r*.18],[720+Math.cos(a)*r,1115+Math.sin(a)*r*.5]],5,{line:'#d7f1f4'});}}}\n pop();\n};\n"

HTML='''<!doctype html><html><head><meta charset="utf-8"><style>html,body{margin:0;background:#000;overflow:hidden}canvas{display:block}</style></head><body><canvas width="1080" height="1920"></canvas><script type="module" src="main.js"></script></body></html>'''
TEXT='A piece of blue sky fell onto the empty platform.'

def soundtrack(source,out,voice_path,data):
    """Reuse exact upstream synthesizers, reverb and SFX. Replace the demo's comedic arrangement."""
    duration,hit,fall=data['duration'],data['hit'],data['fall']; sr=48000;n=round(duration*sr)
    music=out/'music';music.mkdir(exist_ok=True)
    (out/'events.json').write_text(json.dumps({'dur':duration,'ev':[]}),encoding='utf8')
    original=(source/'music/score.py').read_text(encoding='utf8')
    # Keep instruments and reverb implementation; skip the Coffee Run cue arrangement.
    pre=original.split('# ———————————————— riser: Vask raises the remote')[0]
    reverb='# ———————————————— reverb + bus'+original.split('# ———————————————— reverb + bus',1)[1].split('# Awkward silences')[0]
    ns={'__file__':str(music/'score.py')};exec(compile(pre,'upstream instruments','exec'),ns)
    arrangement='''
H.add(pad(DUR-.5,[M('D3'),M('A3'),M('Eb4')],1,850,.45),0,.26)
B.add(bass(0,DUR-.6,M('D2'),1,450),.05,.32)
start,lead=theremin([(max(.15,FALL-.45),.65,M('A4')),(FALL+.25,.8,M('Bb4')),(HIT-.3,.4,M('Eb5'))],glide=.19,vib=.16,bright=.08)
L.add(lead,start,.13)
for at in np.arange(.3,HIT-.18,.86): D.add(kick(.45),float(at),.12)
F.add(noise_riser(max(.3,HIT-FALL),.5),FALL,.18)
H.add(strings_trem(min(2.0,DUR-HIT-.15),[M('D4'),M('Eb4'),M('A4')],.7),HIT,.27)
'''
    ns.update(HIT=hit,FALL=fall);exec(compile(arrangement,'new horror arrangement','exec'),ns);exec(compile(reverb,'upstream reverb','exec'),ns)
    score=np.asarray(ns['out']);score=np.stack([ns['hp'](score[:,c],30) for c in range(2)],1);score*=.72/max(np.abs(score).max(),1e-8)
    fade=np.minimum(1,np.arange(n)/(.10*sr))*np.minimum(1,np.arange(n)[::-1]/(.35*sr));score*=fade[:,None]
    sys.path.insert(0,str(source.parents[2]/'core/audio'))
    from sfx import add, whoosh, thump, ding, clack, noise, bp, lp, brown, t_, env_exp, norm, limit
    foley=np.zeros((n,2));amb=np.zeros_like(foley);vob=np.zeros_like(foley)
    add(foley,whoosh(hit-fall),fall,.11,.15);add(foley,thump(1,105),hit,.26,.25)
    # Glass: original resonant ding + clack primitives and custom bandpassed fracture transient.
    crack=norm(bp(noise(.26),1700,10500)*env_exp(.26,.035));add(foley,crack,hit,.22,.25)
    for i in range(6):add(foley,clack(1.4+i*.16),hit+.04+i*.065,.07/(1+i*.13),(-1)**i*.25)
    add(foley,ding(.65),hit,.095,.2)
    add(amb,lp(brown(duration),600)*fade,0,.035)
    voice,rate=sf.read(voice_path,dtype='float32');assert voice.ndim==1
    voice=resample_poly(voice,sr//math.gcd(sr,rate),rate//math.gcd(sr,rate));voice=voice*.78/max(float(np.abs(voice).max()),.78)
    add(vob,voice,data['voice_start'],1,0)
    act=(np.abs(vob).max(1)>.01).astype(float)
    duck=1-.55*np.clip(uniform_filter1d(maximum_filter1d(act,int(.3*sr)),int(.15*sr)),0,1)
    # Original mixer ducking and limiter, but preserve narrator dry/centered without sitcom EQ or room reflections.
    mixed=vob+score*.32*duck[:,None]+foley*.8+amb*.9
    mixed=np.stack([limit(mixed[:,c],.95) for c in range(2)],1)
    if not np.isfinite(mixed).all():raise ValueError('Invalid mixed samples')
    for name,a in [('narration',vob),('score',score),('foley',foley),('ambience',amb),('mix',mixed)]:sf.write(out/(name+'.wav'),a,sr,subtype='PCM_24')
    return out/'mix.wav'

def main():
    p=argparse.ArgumentParser();p.add_argument('--root',type=Path,default=Path(__file__).resolve().parent);p.add_argument('--audio-only',action='store_true');p.add_argument('--preview',action='store_true',help='540x960 fast draft');a=p.parse_args()
    root=a.root.resolve();source=root/'lemo_style_reference/styles/scifi-toon/demo';bench=root/'lemo_style_benchmark/full';out=root/'v6_scifi_scene';out.mkdir(exist_ok=True)
    os.environ.update(HF_HUB_OFFLINE='1',TRANSFORMERS_OFFLINE='1',LEMO_ANGLE='swiftshader',PYTHONUTF8='1');os.environ['PATH']=str(Path(sys.prefix)/'Library/bin')+os.pathsep+os.environ['PATH'];os.environ.setdefault('PLAYWRIGHT_CHROME',r'C:\Program Files\Google\Chrome\Application\chrome.exe')
    node=root/'lemo_full_pilot/node_modules/node-win-x64/bin/node.exe'
    for f in [source/'toon.js',source/'chars.js',source/'music/score.py',bench/'core/render/video.mjs',bench/'node_modules/playwright-core/package.json',node]:
        if not f.is_file():raise FileNotFoundError(f)
    story=read(root/'v6_snow_globe/story_used.json');s=story['scenes'][1];assert s['text']==TEXT, 'Scene 2 narration differs; inspect before rendering.'
    spec=dict(text=TEXT,voice=story.get('voice','am_michael'),speed=float(story.get('speed',1)),engine='kokoro_cpu_v6_1')
    asset=Asset(root/'v6_snow_globe/cache','voice',spec,['voice.wav','tokens.json']);state,folder=asset.inspect()
    if state!='ready':raise RuntimeError('Expected existing V6 scene voice cache: '+state)
    voice=folder/'voice.wav';length=sf.info(voice).duration;rows=timestamps(TEXT,read(folder/'tokens.json'),length)
    start=.5; falling=next((start+r[1] for r in rows if r[0].lower()=='fell'),2.0); fall=max(.8,falling-.35);hit=max(fall+1.05,next((start+r[1] for r in rows if r[0].lower().startswith('platform')),3.6));duration=math.ceil(max(8,hit+2.4,start+length+1)*24)/24
    data=dict(duration=duration,fall=fall,hit=hit,voice_start=start)
    # Full sentence displayed in two readable clauses, active word emphasis.
    groups=[rows[:5],rows[5:]];cues=[]
    for i,group in enumerate(groups):
        words=[dict(text=w,a=start+aa,b=start+bb,native=src=='kokoro') for w,aa,bb,src in group];cues.append(dict(t0=words[0]['a'],t1=start+groups[i+1][0][1] if i+1<len(groups) else min(duration,words[-1]['b']+.32),words=words))
    print('Narration: cached',spec['voice'],'duration',length,'fall',fall,'impact',hit,flush=True)
    audio=soundtrack(source,out,voice,data);print('Audio stems:',out,flush=True)
    if a.audio_only:return
    film=bench/'subject_zero_sky_test';film.mkdir(exist_ok=True)
    for name in ('toon.js','chars.js'):shutil.copyfile(source/name,film/name)
    js=SCENE_JS.replace('__DATA__',json.dumps(data))+CANVAS.replace('__CUES__',json.dumps(cues)).replace("'NEVER','DOOR','SOMETHING','KNOCKING','STOPPED'","'SKY','FELL','EMPTY','PLATFORM'").replace('1450+','1450+')+'\nwindow.READY=true;\n'
    (film/'index.html').write_text(HTML,encoding='utf8');(film/'main.js').write_text(js,encoding='utf8')
    size='540x960' if a.preview else '1080x1920'
    # Canvas is fixed at 1080x1920; scale its CSS dimensions only for preview.
    if a.preview:(film/'index.html').write_text(HTML.replace('canvas{display:block}','canvas{display:block;width:540px;height:960px}'),encoding='utf8')
    key=hashlib.sha256(js.encode()+size.encode()+b''.join((film/name).read_bytes() for name in ('toon.js','chars.js'))).hexdigest()[:16];picture=out/('picture_'+key+'.mp4')
    if not picture.is_file():
        pending=out/'picture.pending.mp4';run([node,bench/'core/render/video.mjs',film,'--size',size,'--fps','24','--workers','1','--out',pending],bench);pending.replace(picture)
    before=measure(audio);ln='loudnorm=I=-14:TP=-1.5:LRA=11:'+':'.join(k+'='+before[v] for k,v in [('measured_I','input_i'),('measured_TP','input_tp'),('measured_LRA','input_lra'),('measured_thresh','input_thresh'),('offset','target_offset')])+':linear=true'
    final=out/('preview.mp4' if a.preview else 'final.mp4');pending=out/'final.pending.mp4'
    run(['ffmpeg','-nostdin','-hide_banner','-loglevel','error','-y','-i',picture,'-i',audio,'-map','0:v:0','-map','1:a:0','-c:v','copy','-af',ln,'-c:a','aac','-b:a','320k','-ar','48000','-movflags','+faststart',pending],out)
    result=json.loads(run(['ffprobe','-v','error','-show_streams','-show_format','-of','json',pending],out,True));v=next(x for x in result['streams'] if x['codec_type']=='video');au=next(x for x in result['streams'] if x['codec_type']=='audio')
    if int(v['nb_frames'])!=round(duration*24) or abs(float(au['duration'])-duration)>.065:raise RuntimeError('Duration check failed')
    m=measure(pending);pending.replace(final);(out/'report.json').write_text(json.dumps(dict(data,frames=int(v['nb_frames']),loudness=m,native_words=sum(w['native'] for c in cues for w in c['words']),visual_review='pending'),indent=2),encoding='utf8');print('FINAL:',final,'LUFS',m['input_i'],'TP',m['input_tp'])
if __name__=='__main__':main()
