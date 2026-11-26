"""Build a V7.4 film from the approved Lemo drawing primitives and resolved clock."""
from __future__ import annotations
import json
import base64
from pathlib import Path
import shutil
import subprocess
from v74_contract import CATALOG, ContractError

ENGINE=Path(__file__).resolve().parent

def source_file(name):
    p=ENGINE/name
    if not p.is_file():p=ENGINE/(name+'.txt')
    if not p.is_file():raise FileNotFoundError(name)
    return p


def node_path(root):
    p=Path(root)/'runtime/lemo_full_pilot/node_modules/node-win-x64/bin/node.exe'
    if p.is_file():return str(p)
    import os
    if os.name!='nt' and shutil.which('node'):return shutil.which('node')
    raise FileNotFoundError(p)


def compile_pose(data,node):
    """Validate the entire timeline with the same JS module the browser imports."""
    script="""import fs from 'node:fs';
    const input=JSON.parse(fs.readFileSync(0,'utf8'));
    try{const m=await import(input.module);console.log(JSON.stringify({ok:true,trace:m.compileTimeline(input.data,input.catalog)}));}
    catch(e){console.log(JSON.stringify({ok:false,code:e.code??'POSE_FAILURE',pointer:e.pointer??'/',message:e.message,frame:e.frame,entities:e.entities}));}
    """
    p=source_file('v74_pose.mjs')
    # The text download is the same standalone ES module. Node uses a data URI
    # for the fallback, while prepare_film copies it under its real .mjs name.
    module=p.as_uri() if p.suffix=='.mjs' else 'data:text/javascript;base64,'+base64.b64encode(p.read_bytes()).decode('ascii')
    inp=json.dumps(dict(module=module,data=data,catalog=CATALOG),ensure_ascii=True,allow_nan=False)
    result=subprocess.run([str(node),'--input-type=module','-e',script],input=inp,text=True,encoding='utf-8',capture_output=True,timeout=90,check=True)
    try:r=json.loads(result.stdout)
    except ValueError as exc:raise RuntimeError('Invalid Node pose response: '+result.stderr[-1000:]) from exc
    if not r.get('ok'):
        raise ContractError(r['code'],r['pointer'],r['message'])
    trace=r['trace']
    if len(trace['shots'])!=len(data['shots']):raise RuntimeError('Pose shot count mismatch')
    for shot,tr in zip(data['shots'],trace['shots']):
        if (shot['id'],shot['start_frame'],shot['end_frame'])!=(tr['id'],tr['start_frame'],tr['end_frame']) or len(tr['frames'])!=shot['end_frame']-shot['start_frame']:
            raise RuntimeError('Pose frame count mismatch')
        shot['gait_contacts']=[x for x in tr['contacts'] if x['kind']=='gait']
        shot['pose_status']='validated'
    data['pose_status']='validated'
    return trace


def film_js(data,cues,story):
    from test_zero_scifi_scene import SCENE_JS,CANVAS
    marker='window.DUR=DUR;'
    if SCENE_JS.count(marker)!=1 or SCENE_JS.count('__DATA__')!=1:raise RuntimeError('Unexpected original rig markers')
    base=SCENE_JS.split(marker)[0].replace('__DATA__',json.dumps(data,ensure_ascii=True,allow_nan=False))
    old=source_file('v72_scene_engine.js').read_text(encoding='utf-8-sig')
    marker='function sceneActor('
    if old.count(marker)!=1 or 'const environments={station,bedroom,laboratory,city,bunker,forest,spaceship};' not in old:
        raise RuntimeError('Unexpected V7.2 scene source; restore approved file')
    old=old.split(marker)[0]
    for name in ('Clock','Board','Train','Phone','Door','Monitor','Vehicle','Window','Equipment'):
        if old.count('function scene'+name+'(')!=1:raise RuntimeError('Missing legacy prop '+name)
    captions=CANVAS.replace('__CUES__',json.dumps(cues,ensure_ascii=True,allow_nan=False))
    if '__CUES__' in captions:raise RuntimeError('Caption assembly failed')
    words=','.join(json.dumps(w.upper()) for w in story.get('impact_words',[]))
    captions=captions.replace("'NEVER','DOOR','SOMETHING','KNOCKING','STOPPED'",words)
    prefix="import {compileTimeline} from './v74_pose.mjs';\nconst CATALOG="+json.dumps(CATALOG,ensure_ascii=True,allow_nan=False)+';\n'
    return prefix+base+old+source_file('v74_scene_engine.js').read_text(encoding='utf-8-sig')+captions+'\nwindow.READY=true;\n'


def prepare_film(source,film,data,cues,story,preview):
    from render_snow_globe_v61 import HTML
    film=Path(film);film.mkdir(parents=True,exist_ok=False)
    for name in ('toon.js','chars.js'):shutil.copyfile(Path(source)/name,film/name)
    shutil.copyfile(source_file('v74_pose.mjs'),film/'v74_pose.mjs')
    (film/'main.js').write_text(film_js(data,cues,story),encoding='utf-8')
    html=HTML.replace('canvas{display:block}','canvas{display:block;width:540px;height:960px}') if preview else HTML
    (film/'index.html').write_text(html,encoding='utf-8')
    return film
