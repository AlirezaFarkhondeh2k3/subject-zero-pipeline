"""Local Windows Shorts generator; run from the voiceover Conda environment."""
import argparse, contextlib, copy, hashlib, json, math, os, random, re, shutil, subprocess, sys, time, uuid
from pathlib import Path
from urllib.request import Request, urlopen
from urllib.parse import urlsplit
from urllib.error import URLError

ROOT = Path(__file__).resolve().parent
ACE = 'http://127.0.0.1:8001'
WAN = 'http://127.0.0.1:8188'

def log(*args): print(*args, flush=True)
def req(base, path, payload=None, raw=False, timeout=60):
    with urlopen(Request(base+path, data=None if payload is None else json.dumps(payload).encode(), headers={'Content-Type':'application/json'}), timeout=timeout) as r:
        return r.read() if raw else json.load(r)
def ace(path, payload=None):
    obj=req(ACE,path,payload,timeout=180)
    if obj.get('error') or obj.get('code',200)!=200: raise RuntimeError(obj)
    return obj.get('data',obj)
def alive(base,path):
    try: req(base,path,timeout=2); return True
    except Exception: return False

def run(*args, cwd=None): subprocess.run([str(x) for x in args],cwd=cwd,check=True)
def ff(*args,cwd=None): run('ffmpeg','-hide_banner','-loglevel','error','-y',*args,cwd=cwd)
def probe(path, kind=None):
    j=json.loads(subprocess.check_output(['ffprobe','-v','error','-show_streams','-show_format','-of','json',str(path)]))
    if kind and not any(s['codec_type']==kind for s in j['streams']): raise ValueError(f'No {kind} in {path}')
    d=float(j['format']['duration']); assert math.isfinite(d) and d>0
    return d

def valid(path,kind):
    try: return path.is_file() and probe(path,kind)>0
    except Exception: return False

def save_json(path,data):
    tmp=path.with_suffix('.tmp'); tmp.write_text(json.dumps(data,indent=2),encoding='utf-8'); tmp.replace(path)

@contextlib.contextmanager
def server(which, folder):
    if os.name!='nt': raise RuntimeError('Automatic server startup is configured for Windows only.')
    base,health=(ACE,'/health') if which=='music' else (WAN,'/system_stats')
    if alive(base,health): raise RuntimeError(f'{which} server is already running. Stop existing server with Ctrl+C before running this script.')
    env=os.environ.copy(); env['HF_HOME']=str(ROOT/'models'/'huggingface')
    if which=='music':
        cwd=ROOT/'ACE-Step-1.5'; launcher=cwd/'start_api_server.bat'
        cmd=['cmd.exe','/d','/c','call',str(launcher)]
    else:
        cwd=ROOT/'ComfyUI'
        # Conda run supplies the animation environment's DLL paths on Windows.
        conda=os.environ.get('CONDA_EXE') or shutil.which('conda.exe') or shutil.which('conda')
        if not conda: raise RuntimeError('Conda executable not found. Use Anaconda Prompt.')
        cmd=[conda,'run','--no-capture-output','-n','animation','python','main.py','--lowvram']
    logfile=folder/f'{which}_server.log'
    log('Starting',which,'server. Log:',logfile)
    with logfile.open('w',encoding='utf-8') as out:
        p=subprocess.Popen(cmd,cwd=cwd,env=env,stdin=subprocess.DEVNULL,stdout=out,stderr=subprocess.STDOUT,creationflags=subprocess.CREATE_NEW_PROCESS_GROUP)
        try:
            deadline=time.monotonic()+300
            while not alive(base,health):
                if p.poll() is not None: raise RuntimeError(f'{which} server exited. Read {logfile}')
                if time.monotonic()>deadline: raise TimeoutError(f'{which} startup timed out. Read {logfile}')
                time.sleep(3)
            yield
        finally:
            # Only terminate the process tree started by this script.
            if p.poll() is None:
                subprocess.run(['taskkill','/PID',str(p.pid),'/T','/F'],stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
                try: p.wait(timeout=20)
                except subprocess.TimeoutExpired: p.kill()
            time.sleep(3)

def narration(scenes,folder,voice,speed):
    import numpy as np
    import soundfile as sf
    from kokoro import KPipeline
    pipe=None; times=[]; audio=[]
    for i,scene in enumerate(scenes,1):
        path=folder/f'voice_{i:02d}.wav'
        if not valid(path,'audio'):
            if pipe is None: pipe=KPipeline(lang_code='a',device='cpu')
            log('Narrating scene',i)
            parts=[np.asarray(a,dtype=np.float32) for _,_,a in pipe(scene['text'],voice=voice,speed=speed) if a is not None]
            if not parts: raise RuntimeError('No narration for scene '+str(i))
            a=np.concatenate(parts); sf.write(path,a,24000)
        a,sr=sf.read(path,dtype='float32'); assert sr==24000 and a.ndim==1
        # Natural short pause between scenes. Captions are timed to each phrase, not individual words.
        a=np.concatenate([a,np.zeros(round(.20*sr),dtype=np.float32)])
        times.append(len(a)/sr); audio.append(a)
    sf.write(folder/'narration.wav',np.concatenate(audio),24000)
    return times

def music(cfg,duration,folder):
    out=folder/'music.mp3'
    if valid(out,'audio'): return out
    state=folder/'music_task.json'
    if state.exists():
        task=json.loads(state.read_text())['task_id']; log('Checking previous music task:',task)
    else:
        payload=dict(prompt=cfg['music_prompt'],lyrics='[inst]',audio_duration=max(10,math.ceil(duration)),bpm=85,key_scale='D Minor',time_signature='4',vocal_language='unknown',batch_size=1,inference_steps=8,thinking=True,audio_format='mp3')
        task=ace('/release_task',payload)['task_id']; save_json(state,{'task_id':task}); log('Music task:',task)
    start=time.monotonic()
    while time.monotonic()-start<1800:
        rows=ace('/query_result',{'task_id_list':[task]}); row=next((r for r in rows if r.get('task_id')==task),None)
        if row and row['status']==2: raise RuntimeError(f'Music task failed: {row}. Remove {state.name} to retry.')
        if row and row['status']==1:
            result=row['result']; result=json.loads(result) if isinstance(result,str) else result
            parts=urlsplit(result[0]['file'])
            if (parts.scheme or parts.netloc) and (parts.hostname not in ('localhost','127.0.0.1') or parts.port!=8001): raise RuntimeError('Unexpected music server URL')
            if parts.path!='/v1/audio' and not parts.path.startswith('/v1/audio/'): raise RuntimeError('Unexpected music path')
            audio=req(ACE,parts.path+('?' + parts.query if parts.query else ''),raw=True,timeout=180)
            tmp=out.with_suffix('.part.mp3'); tmp.write_bytes(audio); probe(tmp,'audio'); tmp.replace(out); return out
        log('Music generating...',int(time.monotonic()-start),'s'); time.sleep(10)
    raise TimeoutError(f'Music task {task} did not finish. If server restarted and task was lost, remove {state} before retry.')

def motion_report(path):
    """Heuristic for near-static video, not a measure of believable motion."""
    import numpy as np
    raw=subprocess.check_output(['ffmpeg','-v','error','-i',str(path),'-an','-vf','fps=4,scale=96:96,format=gray','-f','rawvideo','-pix_fmt','gray','pipe:1'])
    frames=np.frombuffer(raw,dtype=np.uint8).reshape(-1,96,96).astype(np.int16)
    if len(frames)<2: return {'frames':len(frames),'mean_change':0.0,'moving_fraction':0.0,'active_pairs':0.0,'passed':False}
    delta=np.abs(np.diff(frames,axis=0))
    changes=delta.mean(axis=(1,2)); fractions=(delta>=8).mean(axis=(1,2))
    active=float(((changes>=0.75)&(fractions>=0.018)).mean())
    # Tolerate subtle motion, but require it to occur across multiple sampled intervals.
    return {'frames':len(frames),'mean_change':round(float(changes.mean()),4),'moving_fraction':round(float(fractions.mean()),4),'active_pairs':round(active,4),'passed':bool(active>=0.25 and changes.mean()>=0.65)}

def usable_motion(path):
    try: return valid(path,'video') and motion_report(path)['passed']
    except Exception: return False

def animate(cfg,folder,workflow):
    attempts=int(cfg.get('motion_attempts',3))
    if not 1<=attempts<=5: raise ValueError('motion_attempts must be 1–5')
    for i,scene in enumerate(cfg['scenes'],1):
        out=folder/f'scene_{i:02d}.mp4'
        if usable_motion(out): log('Reusing moving clip',out.name); continue
        # Use deterministic per-attempt prefixes and reuse outputs after interruptions.
        for attempt in range(attempts):
            prefix=f'shorts_{folder.name}_{i:02d}_a{attempt+1}'
            report_path=folder/f'motion_{i:02d}_a{attempt+1}.json'
            candidate=folder/f'candidate_{i:02d}_a{attempt+1}.mp4'
            if report_path.exists() and valid(candidate,'video'):
                report=json.loads(report_path.read_text())
                if report.get('passed'):
                    shutil.copy2(candidate,out); break
                continue
            def outputs():
                return sorted(f for f in (ROOT/'ComfyUI'/'output').rglob(prefix+'*') if f.suffix.lower() in ('.mp4','.webm','.mov','.mkv') and valid(f,'video'))
            files=outputs()
            if not files and not valid(candidate,'video'):
                w=copy.deepcopy(workflow)
                prompt=scene['prompt'] if attempt==0 else scene.get('retry_prompt',scene['prompt'])
                w['6']['inputs']['text']=cfg['visual_style']+', '+prompt
                w['3']['inputs']['seed']=cfg.get('seed',32178)+i+attempt*100003
                w['50']['inputs']['filename_prefix']=prefix
                job=req(WAN,'/prompt',{'prompt':w,'client_id':str(uuid.uuid4())})['prompt_id']
                log(f'Scene {i}/{len(cfg["scenes"])} attempt {attempt+1}/{attempts}:',job)
                start=time.monotonic()
                while time.monotonic()-start<1800:
                    rec=req(WAN,'/history/'+job).get(job,{})
                    status=rec.get('status',{})
                    if status.get('status_str')=='error': raise RuntimeError(status)
                    if status.get('completed'):
                        files=outputs()
                        if not files: raise RuntimeError('Completed animation missing: '+prefix)
                        break
                    log('Animating...',int(time.monotonic()-start),'s'); time.sleep(10)
                else: raise TimeoutError('Animation timeout: '+job)
            if not valid(candidate,'video'):
                ff('-i',files[-1],'-an','-c:v','libx264','-pix_fmt','yuv420p',candidate)
            report=motion_report(candidate); save_json(report_path,report); log('Motion check:',report)
            if report['passed']:
                shutil.copy2(candidate,out); break
            log('Near-static clip rejected; trying another seed and simpler action.')
        else:
            raise RuntimeError(f'Scene {i} remained near-static after {attempts} attempts. Other assets are saved in {folder}. Change its prompt or review the candidates before continuing.')

def ass_time(t):
    n=round(t*100); return f'{n//360000}:{n//6000%60:02d}:{n//100%60:02d}.{n%100:02d}'
def srt_time(t):
    n=round(t*1000); return f'{n//3600000:02d}:{n//60000%60:02d}:{n//1000%60:02d},{n%1000:03d}'

def assemble(cfg,folder,times):
    # Match each clip to the actual recorded phrase length, using speed adjustment instead of freezing.
    concat=[]; cues=[]; start=0; index=1
    ass=['[Script Info]','ScriptType: v4.00+','PlayResX: 1080','PlayResY: 1920','WrapStyle: 0','[V4+ Styles]','Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding','Style: Default,Arial Black,88,&H00FFFFFF,&H0000D7FF,&H00000000,&H78000000,-1,0,0,0,100,100,0,0,1,8,2,2,120,150,430,1','[Events]','Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text']
    for i,(scene,d) in enumerate(zip(cfg['scenes'],times),1):
        src=folder/f'scene_{i:02d}.mp4'; target=folder/f'edit_{i:02d}.mp4'; factor=d/probe(src,'video')
        ff('-i',src,'-an','-vf',f'setpts={factor:.8f}*PTS,fps=30,scale=1080:1920:force_original_aspect_ratio=increase,crop=1080:1920,setsar=1,tpad=stop_mode=clone:stop_duration=0.15','-t',f'{d:.6f}','-c:v','libx264','-preset','fast','-crf','19','-pix_fmt','yuv420p',target)
        concat.append(f"file '{target.name}'")
        words=scene['text'].split()
        # Short caption beats. Timing is an estimate weighted by word length,
        # anchored to actual scene narration duration (not forced alignment).
        chunks=[words[j:j+3] for j in range(0,len(words),3)]
        weights=[max(2,len(re.sub(r'[^\w]','',w)))**0.65 for w in words]
        total=sum(weights); pos=0; spoken=max(.05,d-.20)
        keywords={re.sub(r'[^a-z0-9]','',w.lower()) for w in scene.get('keywords',[])}
        danger={'vanished','gone','alone','dark','dead','forever'}
        for chunk in chunks:
            a=start+spoken*sum(weights[:pos])/total; pos+=len(chunk); b=start+spoken*sum(weights[:pos])/total
            clean=[w.replace('{','(').replace('}',')').replace('\\','/') for w in chunk]
            keys=[re.sub(r'[^a-z0-9]','',w.lower()) for w in clean]
            emph=next((j for j,k in enumerate(keys) if k in keywords),max(range(len(clean)),key=lambda j:len(clean[j])))
            color='&H005050FF&' if keys[emph] in danger else '&H0000D7FF&'
            styled=' '.join((r'{\c'+color+'}'+w.upper()+r'{\c&H00FFFFFF&}') if j==emph else w.upper() for j,w in enumerate(clean))
            text=' '.join(clean)
            pop=r'{\fscx94\fscy94\t(0,100,\fscx100\fscy100)}'
            ass.append(f'Dialogue: 0,{ass_time(a)},{ass_time(b)},Default,,0,0,0,,{pop}{styled}')
            cues.append(f'{index}\n{srt_time(a)} --> {srt_time(b)}\n{text}\n'); index+=1
        start+=d
    (folder/'concat.txt').write_text('\n'.join(concat)+'\n'); (folder/'captions.ass').write_text('\n'.join(ass)+'\n',encoding='utf-8'); (folder/'captions.srt').write_text('\n'.join(cues),encoding='utf-8')
    ff('-f','concat','-safe','0','-i','concat.txt','-c','copy','assembled.mp4',cwd=folder)
    # Voice normalization, sidechain ducking, fade music and limit final peak.
    filt=f'[1:a]aresample=48000,aformat=channel_layouts=stereo,volume=1.2,asplit=2[v][key];[2:a]aresample=48000,aformat=channel_layouts=stereo,volume=0.22,afade=t=in:d=0.25,afade=t=out:st={max(0,start-1):.4f}:d=1[m];[m][key]sidechaincompress=threshold=0.035:ratio=5:attack=20:release=350[bg];[v][bg]amix=inputs=2:duration=first,alimiter=limit=0.92[a]'
    ff('-i','assembled.mp4','-i','narration.wav','-stream_loop','-1','-i','music.mp3','-vf','ass=captions.ass','-filter_complex',filt,'-map','0:v:0','-map','[a]','-t',f'{start:.6f}','-c:v','libx264','-preset','fast','-crf','18','-pix_fmt','yuv420p','-c:a','aac','-b:a','192k','-movflags','+faststart','final.tmp.mp4',cwd=folder)
    final=folder/'final.mp4'; probe(folder/'final.tmp.mp4','video'); probe(folder/'final.tmp.mp4','audio'); (folder/'final.tmp.mp4').replace(final); log('SUCCESS:',final)

def main():
    p=argparse.ArgumentParser(); p.add_argument('story',nargs='?',default='last_human_story.json'); p.add_argument('--preview',action='store_true',help='Generate only first, middle and last scenes in a separate project'); args=p.parse_args()
    cfg=json.loads(Path(args.story).read_text(encoding='utf-8-sig'))
    if args.preview:
        scenes=cfg['scenes']; cfg['scenes']=[scenes[i] for i in sorted({0,len(scenes)//2,len(scenes)-1})]
    assert cfg['scenes'] and all(s['text'].strip() and s['prompt'].strip() for s in cfg['scenes'])
    workflow=json.loads((ROOT/'wan_workflow_api.json').read_text(encoding='utf-8-sig'))
    for node,typ in [('6','CLIPTextEncode'),('3','KSampler'),('50','SaveVideo')]: assert workflow[node]['class_type']==typ
    for x in ('ffmpeg','ffprobe'): assert shutil.which(x),x+' missing from PATH'
    digest=hashlib.sha256(json.dumps(['motion-v3',cfg,workflow],sort_keys=True).encode()).hexdigest()[:10]
    folder=ROOT/'generated_shorts'/('preview_' if args.preview else 'short_'); folder=folder.with_name(folder.name+digest); folder.mkdir(parents=True,exist_ok=True); save_json(folder/'story.json',cfg)
    if alive(ACE,'/health') or alive(WAN,'/system_stats'): raise RuntimeError('Stop existing ACE-Step and ComfyUI servers with Ctrl+C first. This script starts its own servers.')
    times=narration(cfg['scenes'],folder,cfg.get('voice','am_michael'),cfg.get('speed',1.0)); log('Narration duration:',round(sum(times),2),'seconds')
    if not valid(folder/'music.mp3','audio'):
        with server('music',folder): music(cfg,sum(times),folder)
    if not all(usable_motion(folder/f'scene_{i:02d}.mp4') for i in range(1,len(times)+1)):
        with server('animation',folder): animate(cfg,folder,workflow)
    assemble(cfg,folder,times)

if __name__=='__main__': main()
