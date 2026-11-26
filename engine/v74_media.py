"""V7.4 media worker. Only run via render_v74's Windows safety guard."""
from __future__ import annotations
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import uuid
from v4_cache import digest,save
from v74_picture import compile_pose,node_path,prepare_film,source_file
from v75_safety import SafetyStop,require_owned_worker
from v74_contract import ContractError


def canonical(value):
    return hashlib.sha256(json.dumps(value,sort_keys=True,separators=(',',':'),ensure_ascii=False,allow_nan=False).encode('utf-8')).hexdigest()


def configure_env():
    os.environ.update(HF_HUB_OFFLINE='1',TRANSFORMERS_OFFLINE='1',HF_DATASETS_OFFLINE='1',LEMO_ANGLE='swiftshader',PYTHONUTF8='1',RENDER_SLOTS='1')
    binpath=Path(sys.prefix)/'Library/bin'
    os.environ['PATH']=str(binpath)+os.pathsep+os.environ['PATH']
    os.environ.setdefault('PLAYWRIGHT_CHROME',r'C:\Program Files\Google\Chrome\Application\chrome.exe')


def preflight(root,profile):
    root=Path(root);configure_env();source=root/'runtime/lemo_style_reference/styles/scifi-toon/demo';bench=root/'runtime/lemo_style_benchmark/full'
    paths=[source/'toon.js',source/'chars.js',source/'music/score.py',source.parents[2]/'core/audio/sfx.py',source_file('v74_pose.mjs'),source_file('v74_scene_engine.js')]
    if profile!='audio':paths.extend([bench/'core/render/video.mjs',bench/'node_modules/playwright-core/package.json',Path(os.environ['PLAYWRIGHT_CHROME'])])
    for path in paths:
        if not path.is_file():raise SafetyStop('Missing existing runtime file: '+str(path))
    for name in ('ffmpeg','ffprobe'):
        if not shutil.which(name):raise SafetyStop('Activate voiceover; missing '+name)
    node=node_path(root)
    headroom={'audio':1,'preview':3,'final':6}[profile]*1024**3
    if shutil.disk_usage(root).free<headroom:raise SafetyStop(f'Insufficient disk headroom: need {headroom//1024**3} GiB')
    return source,bench,node


def command(cmd,cwd,timeout=1800,capture=False):
    p=subprocess.run([str(x) for x in cmd],cwd=cwd,timeout=timeout,check=True,capture_output=capture,text=True,encoding='utf-8' if capture else None)
    return p.stdout if capture else None


def file_entry(path,root):
    return dict(path=Path(path).resolve().relative_to(Path(root).resolve()).as_posix(),sha256=digest(Path(path)),size=Path(path).stat().st_size)


def worker(story,root,profile):
    require_owned_worker()
    from render_v74 import compile_timeline
    from render_v72 import speech,loudnorm,measure
    from v74_audio import mix_audio
    source,bench,node=preflight(root,profile)
    production=canonical(story);base=root/'cache/v74'/story['id']/production
    attempt=uuid.uuid4().hex;work=base/attempt;work.mkdir(parents=True,exist_ok=False)
    print('Attempt:',work,flush=True)
    try:
        save(work/'story.json',story)
        raw,rows,spec=speech(story,base)
        data,cues,voice,stats=compile_timeline(story,raw,rows)
        trace=compile_pose(data,node);stats['pose_status']='validated'
        save(work/'timeline.json',data);save(work/'cues.json',cues);save(work/'trace.json',trace)
        mix,metrics=mix_audio(source,work,data,voice,trace);stats.update(metrics)
        ln=loudnorm(mix)
        if profile=='audio':
            candidate=work/'audio.m4a'
            command(['ffmpeg','-nostdin','-y','-hide_banner','-loglevel','error','-i',mix,'-af',ln,'-c:a','aac','-b:a','320k','-ar','48000',candidate],work)
        else:
            size='540x960' if profile=='preview' else '1080x1920'
            film=prepare_film(source,work/'film',data,cues,story,profile=='preview')
            picture=work/'picture.mp4'
            command([node,bench/'core/render/video.mjs',film,'--size',size,'--fps','24','--workers','1','--out',picture],bench)
            candidate=work/(profile+'.mp4')
            command(['ffmpeg','-nostdin','-hide_banner','-loglevel','error','-y','-i',picture,'-i',mix,'-map','0:v:0','-map','1:a:0','-c:v','copy','-af',ln,'-c:a','aac','-b:a','320k','-ar','48000','-movflags','+faststart',candidate],work)
        probe=json.loads(command(['ffprobe','-v','error','-show_streams','-show_format','-of','json',candidate],work,timeout=90,capture=True))
        audio=[x for x in probe['streams'] if x['codec_type']=='audio'];video=[x for x in probe['streams'] if x['codec_type']=='video']
        if len(audio)!=1 or audio[0]['codec_name']!='aac' or int(audio[0]['sample_rate'])!=48000 or int(audio[0]['channels'])!=2 or abs(float(audio[0]['duration'])-data['duration'])>.065:raise RuntimeError('Audio stream/duration mismatch')
        if profile!='audio':
            if len(video)!=1:raise RuntimeError('Unexpected picture stream count')
            v=video[0];w,h=(540,960) if profile=='preview' else (1080,1920)
            if (int(v['width']),int(v['height']),int(v['nb_frames']))!=(w,h,data['duration_frames']) or v['avg_frame_rate']!='24/1' or v['codec_name']!='h264' or v['pix_fmt']!='yuv420p':raise RuntimeError('Picture geometry/clock/codec mismatch')
            if abs(float(v['duration'])-data['duration'])>.065:raise RuntimeError('Video duration mismatch')
        stats['decoded_loudness']=measure(candidate);stats['profile']=profile;stats['visual_review']='pending';save(work/'report.json',stats)
        # Candidate, not final release. V7.5 supplies stronger decoded QC and immutable release gates.
        out=root/'output/v74'/story['id']/production/profile/attempt;out.mkdir(parents=True,exist_ok=False)
        media=out/candidate.name;shutil.copy2(candidate,media)
        if digest(media)!=digest(candidate):raise RuntimeError('Candidate copy digest mismatch')
        artifacts={name:file_entry(work/name,root) for name in ('story.json','timeline.json','cues.json','trace.json','sfx_events.json','narration.wav','score.wav','foley.wav','ambience.wav','mix.wav','report.json')}
        artifacts['media']=file_entry(media,root)
        if profile!='audio':artifacts['picture']=file_entry(picture,root)
        dependencies={str(f.relative_to(root)):digest(f) for f in (source/'toon.js',source/'chars.js',source/'music/score.py',source.parents[2]/'core/audio/sfx.py')}
        for name in ('v74_catalog.json','v74_pose.mjs','v74_scene_engine.js','v74_picture.py','v74_audio.py','v74_media.py','render_v74.py','v74_contract.py','render_v72.py','v75_safety.py','test_zero_scifi_scene.py','render_snow_globe_v62.py','v4_captions.py','upgrade_lemo_pilot.py','v75_qc.py','v75_qc_policy.json'):
            f=source_file(name);dependencies[str(f.relative_to(root))]=digest(f)
        if profile!='audio':
            for name in ('video.mjs','page.mjs','browser.mjs','serve.mjs','slot.mjs'):
                f=bench/'core/render'/name
                if f.is_file():dependencies[str(f.relative_to(root))]=digest(f)
        manifest=dict(schema=1,status='candidate',profile=profile,production_sha256=production,attempt=attempt,path_base='workspace',duration_frames=data['duration_frames'],recipe='v75a_1',dependencies=dependencies,artifacts=artifacts,visual_review='pending')
        save(out/'manifest.json',manifest)
        from v75_qc import audit_manifest
        qc=audit_manifest(out/'manifest.json',root)
        print(json.dumps(stats,indent=2),flush=True);print('CANDIDATE:',media,flush=True);print('MANIFEST:',out/'manifest.json',flush=True)
        print('QC:',qc['overall'].upper(), '| REPORT:',out/'qc.json',flush=True)
        if qc['overall']=='fail':
            save(work/'failure.json',dict(type='QC_FAILURE',message='Deterministic quality control failed; inspect qc.json'))
            return 5
        save(out.parent/'latest.json',dict(attempt=attempt,manifest=file_entry(out/'manifest.json',root),qc=file_entry(out/'qc.json',root),qc_status=qc['overall']))
        return 0
    except BaseException as e:
        save(work/'failure.json',dict(type=type(e).__name__,message=str(e)))
        raise
