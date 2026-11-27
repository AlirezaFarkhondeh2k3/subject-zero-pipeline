"""Coffee Run reference benchmark. Original Lemo source, no animation substitutions.
Default: original picture + original score, no speech/foley. --full: original mixer and local Kokoro dialogue.
Only network use: four exact upstream fonts if missing. No model downloads.
"""
import argparse, hashlib, importlib.util, json, os, re, shutil, subprocess, sys, urllib.request
from pathlib import Path

FONTS = {
    'baloo2.woff2': 'https://fonts.gstatic.com/s/baloo2/v23/wXKrE3kTposypRyd51jcAM4olXc.woff2',
    'titanone.woff2': 'https://fonts.gstatic.com/s/titanone/v17/mFTzWbsGxbbS_J5cQcjClDgm-khykw.woff2',
    'vt323.woff2': 'https://fonts.gstatic.com/s/vt323/v18/pxiKyp0ihIEF2isfFJXUdVNF.woff2',
    'bungee.woff2': 'https://fonts.gstatic.com/s/bungee/v17/N0bU2SZBIuF2PU_0DXR1C9zfmQ.woff2',
}

def run(args, cwd, capture=False):
    args = list(map(str, args))
    print('>', subprocess.list2cmdline(args), flush=True)
    p = subprocess.run(args, cwd=cwd, check=True, capture_output=capture, timeout=1800)
    return p.stdout if capture else None

def loudness_filter(true_peak):
    return f'loudnorm=I=-14:TP={true_peak}:LRA=11'

def measure(path, true_peak=-1.2):
    p = subprocess.run(['ffmpeg','-nostdin','-hide_banner','-nostats','-i',str(path),'-vn','-af',loudness_filter(true_peak)+':print_format=json','-f','null','-'],capture_output=True,check=True,timeout=180)
    return json.loads(re.findall(rb'\{[^{}]*"input_i"[^{}]*\}',p.stderr)[-1])

def voices(demo, src):
    raw=demo/'out/raw';raw.mkdir(parents=True,exist_ok=True)
    lines=json.loads((demo/'lines.json').read_text(encoding='utf-8'))
    if all((raw/(l['id']+'.wav')).is_file() for l in lines):
        print('Reusing raw dialogue.');return
    # Use the original ONNX backend only if already installed, otherwise use the existing CPU PyTorch Kokoro.
    tts=src/'core/tts'
    if all((tts/n).is_file() for n in ('kokoro-v1.0.onnx','voices-v1.0.bin')) and importlib.util.find_spec('kokoro_onnx'):
        run([sys.executable,tts/'tts.py',demo/'lines.json',raw],demo);return
    print('Using existing CPU Kokoro PyTorch backend, not the demo ONNX backend.',flush=True)
    import numpy as np, soundfile as sf
    from kokoro import KPipeline
    pipe=KPipeline(lang_code='a',device='cpu',repo_id='hexgrad/Kokoro-82M')
    for l in lines:
        out=raw/(l['id']+'.wav')
        if out.is_file():continue
        print('Voice:',l['id'],l['voice'],l['text'],flush=True)
        try:
            chunks=[np.asarray(r.audio,dtype=np.float32).reshape(-1) for r in pipe(l['text'],voice=l['voice'],speed=l['speed'])]
        except Exception as e:
            raise RuntimeError('Offline Kokoro could not generate '+l['voice']+'. The original demo voice embedding may not be cached. No substitute voice or model download was attempted.') from e
        if not chunks:raise RuntimeError('Empty narration: '+l['id'])
        y=np.concatenate(chunks); nz=np.flatnonzero(np.abs(y)>np.max(np.abs(y))*.02)
        if not len(nz) or not np.isfinite(y).all():raise RuntimeError('Invalid narration: '+l['id'])
        y=y[max(0,nz[0]-720):nz[-1]+1920]
        pending=out.with_suffix('.pending.wav');sf.write(pending,y,24000);pending.replace(out)

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--root',type=Path,default=Path(__file__).resolve().parent);p.add_argument('--full',action='store_true');a=p.parse_args()
    root=a.root.resolve();src=root/'lemo_style_reference';runtime=root/'lemo_full_pilot';node=runtime/'node_modules/node-win-x64/bin/node.exe';playwright=runtime/'node_modules/playwright-core'
    for path in (src/'styles/scifi-toon/demo/main.js',src/'core/render/video.mjs',node,playwright/'package.json'):
        if not path.is_file():raise FileNotFoundError(path)
    os.environ['LEMO_ANGLE']='swiftshader';os.environ['HF_HUB_OFFLINE']='1';os.environ['TRANSFORMERS_OFFLINE']='1';os.environ['PYTHONUTF8']='1'
    os.environ['PATH']=str(Path(sys.prefix)/'Library/bin')+os.pathsep+os.environ['PATH']
    chrome=Path(os.environ.get('PLAYWRIGHT_CHROME',r'C:\Program Files\Google\Chrome\Application\chrome.exe'))
    if not chrome.is_file():raise FileNotFoundError('Set PLAYWRIGHT_CHROME to your installed Chrome: '+str(chrome))
    os.environ['PLAYWRIGHT_CHROME']=str(chrome)
    for tool in ('ffmpeg','ffprobe'):
        if not shutil.which(tool):raise RuntimeError('Activate voiceover environment: missing '+tool)
    for pkg in ['numpy','scipy','soundfile']+(['librosa'] if a.full else []):
        if importlib.util.find_spec(pkg) is None:raise RuntimeError('Missing existing Python dependency: '+pkg)
    work=root/'lemo_style_benchmark'/('full' if a.full else 'picture_score');demo=work/'styles/scifi-toon/demo';work.mkdir(parents=True,exist_ok=True)
    # Copy once into isolated workspace; leave the reference checkout and V6 untouched.
    if not (work/'core/render/video.mjs').is_file():shutil.copytree(src/'core',work/'core',dirs_exist_ok=True)
    if not (demo/'main.js').is_file():shutil.copytree(src/'styles/scifi-toon',demo.parent,dirs_exist_ok=True)
    for name in ('toon.js','chars.js','worlds.js','main.js','story.js','index.html','music/score.py','mix.py','voice.py'):
        if (demo/name).read_bytes()!=(src/'styles/scifi-toon/demo'/name).read_bytes():raise RuntimeError('Benchmark source differs from reference: '+name)
    if not (work/'node_modules/playwright-core/package.json').is_file():shutil.copytree(playwright,work/'node_modules/playwright-core',dirs_exist_ok=True)
    for name,url in FONTS.items():
        f=demo/'fonts'/name
        if f.is_file() and f.read_bytes()[:4]==b'wOF2':continue
        # Exact upstream fonts; a missing font is fatal to main.js READY.
        print('Fetching original font:',name,flush=True)
        with urllib.request.urlopen(url,timeout=30) as r:data=r.read(1000000)
        if data[:4]!=b'wOF2':raise RuntimeError('Invalid font: '+name)
        f.write_bytes(data)
    if a.full:
        voices(demo,src)
        run([sys.executable,demo/'voice.py'],work)
        run([node,work/'core/render/events.mjs',demo],work)
    score=demo/'music/score.wav'
    if not score.is_file():run([sys.executable,demo/'music/score.py'],work)
    if a.full:
        # Keep the checked-out mixer pristine; apply only the sample-count fix in a sibling copy.
        original=(demo/'mix.py').read_text(encoding='utf-8')
        old='return rng.standard_normal(int(d * SR))'
        new='return rng.standard_normal(int(round(d * SR)))'
        if original.count(old)!=1:raise RuntimeError('Unexpected upstream mixer; inspect nz() before patching.')
        compatible=demo/'mix_compatible.py'
        compatible.write_text(original.replace(old,new),encoding='utf-8')
        print('Mixer compatibility: rounded sample counts to match t_().',flush=True)
        run([sys.executable,compatible],work)
    audio=demo/'mix.wav' if a.full else score
    # Content key prevents reusing stale picture after regenerated dialogue timings.
    h=hashlib.sha256()
    for f in (demo/'main.js',demo/'story.js',demo/'toon.js',demo/'chars.js',demo/'worlds.js',demo/'voices/dur.json',demo/'voices/lips.json'):
        h.update(f.read_bytes())
    picture=work/('picture_'+h.hexdigest()[:12]+'.mp4')
    if not picture.is_file():
        pending=work/'picture.pending.mp4';run([node,work/'core/render/video.mjs',demo,'--size','1920x1080','--fps','24','--workers','1','--out',pending],work);pending.replace(picture)
    before=measure(audio)
    ln='loudnorm=I=-14:TP=-1.2:LRA=11:'+':'.join(k+'='+before[v] for k,v in [('measured_I','input_i'),('measured_TP','input_tp'),('measured_LRA','input_lra'),('measured_thresh','input_thresh'),('offset','target_offset')])+':linear=true'
    final=work/'coffee_run_reference.mp4';pending=work/'coffee_run_reference.pending.mp4'
    run(['ffmpeg','-nostdin','-hide_banner','-loglevel','error','-y','-i',picture,'-i',audio,'-map','0:v:0','-map','1:a:0','-c:v','copy','-af',ln,'-c:a','aac','-b:a','320k','-ar','48000','-movflags','+faststart',pending],work)
    result=json.loads(run(['ffprobe','-v','error','-show_streams','-show_format','-of','json',pending],work,True));video=next(s for s in result['streams'] if s['codec_type']=='video');au=next(s for s in result['streams'] if s['codec_type']=='audio')
    if (video['width'],video['height'],int(video['nb_frames']))!=(1920,1080,1380) or abs(float(au['duration'])-57.5)>.06:raise RuntimeError('Unexpected benchmark duration or geometry.')
    measured=measure(pending);pending.replace(final)
    (work/'report.json').write_text(json.dumps({'full':a.full,'duration':57.5,'frames':1380,'loudness':measured,'original_visual_source':True,'note':'Windows mux adaptation; default score-only has no voices or foley.'},indent=2),encoding='utf-8')
    print('FINAL:',final,'\nLoudness:',measured['input_i'],'LUFS; true peak:',measured['input_tp'],'dBTP',flush=True)
    if not a.full:print('REFERENCE: original visuals and score only. Dialogue/foley are intentionally excluded; use --full for the original mixer.')

if __name__=='__main__':main()
