"""Offline caption and soundtrack experiment for the existing 10-second Lemo pilot.
Original procedural score presets, not copies of the upstream demo music.
"""
import argparse, hashlib, json, os, re, shutil, subprocess, sys, time, wave
from pathlib import Path
import numpy as np

RATE=48000
STYLES=('psychological','industrial','dark_ambient')

def score(style):
    t=np.arange(10*RATE,dtype=np.float64)/RATE
    rng=np.random.default_rng(2701)
    def smooth(a,b):
        x=np.clip((t-a)/(b-a),0,1); return x*x*(3-2*x)
    def tone(f,phase=0): return np.sin(2*np.pi*f*t+phase)
    def noise(lo,hi):
        f=np.fft.rfftfreq(len(t),1/RATE); z=np.fft.rfft(rng.normal(size=len(t)))
        z*= (1/(1+(lo/np.maximum(f,1))**8))*(1/(1+(f/hi)**8))
        y=np.fft.irfft(z,n=len(t)); return y/max(np.std(y),1e-9)
    def hit(at,f,decay=7):
        u=np.maximum(t-at,0); return (t>=at)*np.minimum(1,u*130)*np.exp(-decay*u)*np.sin(2*np.pi*(f*u-0.18*f*u*u))
    rise=smooth(1.5,8.15); pause=1-.96*smooth(8.12,8.45)
    air=noise(250,3000); rumble=noise(45,300); metal=noise(800,4200)
    if style=='psychological':
        bed=.16*tone(55)+.10*tone(58.27)+.065*tone(110)+.035*tone(165)+.04*rumble
        bed+=rise*(.045*tone(220,.3*tone(.65))+.040*tone(233,.25*tone(.7))+.027*air)
        for a in [.18,1.4,2.58,3.64,4.55,5.35,6.05,6.67,7.24,7.76]:
            bed+=.17*hit(a,73,12)+.09*hit(a+.16,65,13)
    elif style=='industrial':
        bed=.12*tone(65.4)+.075*tone(98)+.055*tone(130.8)+.04*rumble
        for a in np.arange(.15,8.15,.49):
            u=np.maximum(t-a,0); env=(t>=a)*np.exp(-13*u)*np.minimum(1,u*190)
            bed+=.09*hit(a,91,9)+.026*metal*env+.045*hit(a+.08,421,19)
        bed+=rise*(.035*tone(196,.8*tone(3))+.02*tone(207.65)+.025*air)
    elif style=='dark_ambient':
        bed=.12*tone(65.4)+.08*tone(98)+.06*tone(130.8,.18*tone(.5))+.035*tone(155.6,.4*tone(.3))
        bed+=.035*rumble+rise*(.05*tone(261.6,.3*tone(.42))+.045*tone(277.2,.2*tone(.67))+.018*air)
        for a,f in [(.25,392),(2.55,369.99),(5.12,311.13),(7.1,277.18)]:
            bed+=.045*hit(a,f,1.6)+.016*hit(a+.19,f*2.01,2.3)
    else: raise ValueError(style)
    # Leave a short silence before the reveal. Keep the final sting short.
    sting=.24*hit(8.61,82,4)+.09*hit(8.61,311,7)+.035*metal*np.exp(-7*np.maximum(t-8.61,0))*(t>=8.61)
    bed=bed*pause+sting
    stereo=np.column_stack([bed+.016*tone(146.8)*pause,bed+.016*tone(147.4)*pause])
    stereo*= (smooth(0,.035)*(1-smooth(9.70,10)))[:,None]
    return np.tanh(stereo)*.95

def write_score(path,style):
    data=score(style)
    with wave.open(str(path),'wb') as w:
        w.setparams((2,2,RATE,0,'NONE',''));w.writeframes(np.rint(data*32767).astype('<i2').tobytes())


def caption_cues(out):
    from v4_cache import Asset,read
    from v4_captions import timestamps
    story=read(out/'story.json'); cues=[];offset=0
    for scene in story['scenes']:
        duration=scene['seconds']
        spec=dict(text=scene['text'],voice=story['voice'],seconds=duration,revision=1)
        asset=Asset(out/'cache','voice',spec,['voice.wav','tokens.json','speed.json'])
        state,folder=asset.inspect()
        if state!='ready': raise RuntimeError(f'Existing voice cache unavailable: {state}. No new TTS will be launched.')
        with wave.open(str(folder/'voice.wav'),'rb') as w: d=w.getnframes()/w.getframerate()
        rows=timestamps(scene['text'],read(folder/'tokens.json'),d)
        if not rows or any(not 0<=r[1]<=r[2]<=duration+.001 for r in rows): raise ValueError('Invalid word timings')
        words=[dict(text=r[0],a=offset+r[1],b=offset+r[2],native=r[3]=='kokoro') for r in rows]
        cues.append(dict(t0=words[0]['a'],t1=min(offset+duration,words[-1]['b']+.27),words=words))
        offset+=duration
    if abs(offset-10)>.001: raise ValueError('Expected 10-second pilot')
    return cues

CANVAS=r'''
// Original full-sentence karaoke component for the installed Lemo renderer.
const kinoCues=__CUES__;
const kinoBase=window.render;
const kinoEmphasis=new Set(['NEVER','DOOR','SOMETHING','KNOCKING','STOPPED']);
function kinoCaption(t){
 const cue=kinoCues.find(q=>t>=q.t0 && t<q.t1);if(!cue)return;
 const ctx=document.querySelector('canvas').getContext('2d');ctx.save();ctx.setTransform(1,0,0,1,0,0);
 ctx.globalAlpha=1;ctx.globalCompositeOperation='source-over';ctx.textBaseline='middle';ctx.textAlign='center';ctx.lineJoin='round';
 const font='"Arial Black", Arial, sans-serif';
 const plain=s=>s.toUpperCase().replace(/[^A-Z]/g,'');
 const items=cue.words.map(w=>({...w,label:w.text.toUpperCase(),em:kinoEmphasis.has(plain(w.text))}));
 let size=78,lines=[];
 function layout(){lines=[];let row=[],width=0;for(const w of items){ctx.font=`900 ${size*(w.em?1.12:1)}px ${font}`;w.width=ctx.measureText(w.label).width*1.12+6;const gap=size*.22;if(row.length&&width+gap+w.width>820){lines.push(row);row=[];width=0;}width+=w.width+(row.length?gap:0);row.push(w);}if(row.length)lines.push(row);}
 layout();while(lines.length>2&&size>48){size-=3;layout();}if(lines.length>3)throw Error('caption layout too tall');
 const enter=Math.min(1,(t-cue.t0)/.10),exit=Math.min(1,(cue.t1-t)/.08);ctx.globalAlpha=Math.max(0,Math.min(enter,exit));
 const gap=size*.22, step=size*1.24;
 const active=items.findIndex(w=>t>=w.a&&t<w.b);
 lines.forEach((row,j)=>{
   let x=520-(row.reduce((a,w)=>a+w.width,0)+gap*(row.length-1))/2;
   const y=1450+(j-(lines.length-1)/2)*step+10*(1-enter);
   row.forEach(w=>{const idx=items.indexOf(w),spoken=t>=w.b,now=idx===active;
     const impact=w.em&&now;const pop=impact?1+.10*Math.exp(-Math.max(0,t-w.a)*13):1;
     ctx.save();ctx.translate(x+w.width/2,y);ctx.scale(pop,pop);
     ctx.font=`900 ${size*(w.em?1.12:1)}px ${font}`;ctx.lineWidth=12;ctx.strokeStyle='#10121c';ctx.strokeText(w.label,0,0);
     ctx.fillStyle=now?(impact?'#ff6664':'#ffdc61'):(spoken?'#fff9ef':'#c6cbd3');ctx.fillText(w.label,0,0);ctx.restore();x+=w.width+gap;
   });
 });ctx.restore();
}
window.render=function(t){kinoBase(t);kinoCaption(t);};window.render(0);
'''

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--style',choices=STYLES,default='psychological');p.add_argument('--previews-only',action='store_true');p.add_argument('--root',type=Path,default=Path(__file__).resolve().parent);p.add_argument('--music-volume',type=float,default=.34);a=p.parse_args()
    if not 0<=a.music_volume<=1:p.error('music volume must be 0..1')
    root=a.root.resolve();out=root/'lemo_full_pilot';work=out/'cinematic_upgrade';work.mkdir(parents=True,exist_ok=True)
    if not shutil.which('ffmpeg'):os.environ['PATH']=str(Path(sys.prefix)/'Library/bin')+os.pathsep+os.environ['PATH']
    for style in STYLES:write_score(work/(style+'.wav'),style)
    print('Music previews:',work,flush=True)
    if a.previews_only:return
    from v4_media import ff,info,measure
    required=['voice.wav','effects.wav','film/film.js','film/index.html','upstream/core/render/video.mjs','node_modules/node-win-x64/bin/node.exe']
    for name in required:
        if not (out/name).is_file():raise FileNotFoundError(out/name)
    cues=caption_cues(out); print('Word timings:',sum(w['native'] for c in cues for w in c['words']),'native,',sum(not w['native'] for c in cues for w in c['words']),'estimated',flush=True)
    film=out/'film_cinematic_upgrade';film.mkdir(exist_ok=True)
    html=(out/'film/index.html').read_bytes();js=(out/'film/film.js').read_text(encoding='utf-8')+'\n'+CANVAS.replace('__CUES__',json.dumps(cues,ensure_ascii=True))
    (film/'index.html').write_bytes(html);(film/'film.js').write_text(js,encoding='utf-8');(work/'cues.json').write_text(json.dumps(cues,indent=2),encoding='utf-8')
    key=hashlib.sha256(js.encode()+html+(out/'upstream/core/render/video.mjs').read_bytes()).hexdigest()[:20]
    picture=work/('picture_'+key+'.mp4')
    def valid_video(path):
        v=next(s for s in info(path)['streams'] if s['codec_type']=='video')
        return (v['width'],v['height'],int(v['nb_frames']),v['r_frame_rate'])==(1080,1920,300,'30/1')
    try: ready=picture.is_file() and valid_video(picture)
    except Exception:ready=False
    started=time.monotonic()
    if not ready:
        os.environ['LEMO_ANGLE']='swiftshader';os.environ.setdefault('PLAYWRIGHT_CHROME',r'C:\Program Files\Google\Chrome\Application\chrome.exe')
        pending=work/'picture.pending.mp4'
        subprocess.run([str(out/'node_modules/node-win-x64/bin/node.exe'),'upstream/core/render/video.mjs','film_cinematic_upgrade','--size','1080x1920','--fps','30','--workers','1','--out',str(pending)],cwd=out,check=True,timeout=900)
        if not valid_video(pending):raise ValueError('Picture format invalid')
        os.replace(pending,picture)
    print('Captioned picture:', 'cached' if ready else 'rendered',flush=True)
    mix=('[0:a]aresample=48000,aformat=channel_layouts=stereo,asplit[v][key];'
         f'[1:a]aresample=48000,aformat=channel_layouts=stereo,volume={a.music_volume:.4f}[m];'
         '[m][key]sidechaincompress=threshold=0.035:ratio=5:attack=20:release=300[bg];'
         '[2:a]aresample=48000,aformat=channel_layouts=stereo,volume=0.42[fx];'
         '[v][bg][fx]amix=inputs=3:duration=first:normalize=0[a]')
    # FFmpeg 4.2 may lack amix normalize; fallback uses default normalization + equivalent gain.
    args=['-i',out/'voice.wav','-i',work/(a.style+'.wav'),'-i',out/'effects.wav','-filter_complex']
    tail=['-map','[a]','-t','10','-c:a','pcm_f32le',work/'mix.wav']
    try:ff(*args,mix,*tail)
    except RuntimeError as e:
        if 'normalize' not in str(e).lower():raise
        ff(*args,mix.replace(':normalize=0[a]','[sum];[sum]volume=3[a]'),*tail)
    before=measure(work/'mix.wav');gain=-14-before['lufs'];ceiling=-1.35;pending=work/'final.pending.mp4'
    for _ in range(5):
        filt=f'volume={gain:.4f}dB'
        if before['dbtp']+gain>ceiling:filt+=f',aresample=192000,alimiter=limit={10**(ceiling/20):.7f}:level=0:attack=1:release=50'
        ff('-i',picture,'-i',work/'mix.wav','-map','0:v','-map','1:a','-af',filt,'-ar','48000','-t','10','-c:v','copy','-c:a','aac','-b:a','192k','-movflags','+faststart',pending)
        final=measure(pending)
        if final['dbtp']<=-1 and abs(final['lufs']+14)<=.5:break
        if final['dbtp']>-1:ceiling-=final['dbtp']+1+.25
        if abs(final['lufs']+14)>.5:gain+=-14-final['lufs']
    else:raise RuntimeError(f'Mastering target not met: {final}')
    if not valid_video(pending):raise ValueError('Final video format invalid')
    audio=next(s for s in info(pending)['streams'] if s['codec_type']=='audio')
    if abs(float(audio['duration'])-10)>.04:raise ValueError('Audio duration invalid')
    ff('-i',pending,'-map','0:v','-map','0:a','-f','null','-')
    dest=out/('final_cinematic_'+a.style+'.mp4');os.replace(pending,dest)
    print('Audio:',final,'Elapsed:',round(time.monotonic()-started,2),'s\nFINAL:',dest,flush=True)

if __name__=='__main__':main()
