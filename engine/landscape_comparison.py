"""Bounded, silent landscape comparison using the V7.4 scene and media stages."""
from __future__ import annotations

import argparse
import json
import math
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import mkdtemp
from time import monotonic

from v4_cache import digest, exclusive, save
from v74_contract import load
from v74_media import canonical, preflight
from v74_picture import compile_pose, film_js, node_path, prepare_film
from v75_safety import guarded_run, require_owned_worker

ROOT = Path(__file__).resolve().parents[1]
STYLES = ('scifi-toon', 'visual-investigation', 'backrooms-crt')
CANVAS = (1920, 1080)
PREVIEW = (960, 540)
TREATMENTS = Path(__file__).with_suffix('.mjs')


def comparison_timeline():
    import numpy as np
    from render_v74 import SR, compile_timeline

    # Reuse a tested fictional beat and its existing acting/event vocabulary.
    story = load(ROOT / 'stories/fixtures/v74c_signal.json')
    story['id'] = 'landscape_second_signal'
    story['scenes'] = story['scenes'][:2]
    story['impact_words'] = ['two', 'only']
    for scene, center in zip(story['scenes'], ([610, 895, 1.06], [450, 880, 1.50])):
        scene['camera'] = {'mode': 'static', 'from': center}
        scene['objects'][0]['x'] = 805
    story['scenes'][0]['objects'][0].update(lines=['SCANNING'], after=['CREW: 2'])

    words = ' '.join(scene['text'] for scene in story['scenes']).split()
    # The compiler calls its native-clock field kokoro. These rows are synthetic
    # inputs for that contract and are identified as synthetic in the report.
    rows = [[word, .12 + i * .33, .40 + i * .33, 'kokoro'] for i, word in enumerate(words)]
    silence = np.zeros(math.ceil((rows[-1][2] + .30) * SR), dtype=np.float32)
    data, cues, _, _ = compile_timeline(story, silence, rows)
    node = node_path(ROOT)
    trace = compile_pose(data, node)
    return story, data, cues, trace, node


def landscape_script(js, *, actor_layer=False):
    """Adapt the existing scene assembly without changing the Shorts recipe."""
    install = 'installTreatment(canvas,DATA);'
    if actor_layer:
        install = """installTreatment(canvas,DATA,(f,drawShadow)=>{
          const s=SHOTS.find(v=>f>=v.start_frame&&f<v.end_frame);
          const p=RESOLVED.shots[s.index].frames[f-s.start_frame],c=p.camera;
          if(drawShadow)for(const a of p.actors)drawShadow(canvas.width/2+(a.x-c.x)*c.z,
              canvas.height/2+(a.y-c.y)*c.z,a.scale*c.z,a.look);
          frame(f/24,{amp:1.3});S.lwScale=1;
          push();translate(canvas.width/2,canvas.height/2);scale(c.z);translate(-c.x,-c.y);
          for(const actor of p.actors)zero74(actor,p.objects,f/24,s);
          pop();
        });"""
    replacements = [
        ('translate(540+c.shakeX,910+c.shakeY)', 'translate(canvas.width/2+c.shakeX,canvas.height/2+c.shakeY)', 1),
        ('g.fillRect(0,0,1080,1920)', 'g.fillRect(0,0,canvas.width,canvas.height)', 3),
        ('window.READY=true;', install+'\nwindow.READY=true;', 1),
    ]
    for old, new, count in replacements:
        if js.count(old) != count:
            raise ValueError(f'Landscape adapter expected {count} occurrences of {old!r}')
        js = js.replace(old, new)
    return "import {installTreatment} from './treatments.mjs';\n" + js


def describe(data, cues, trace):
    return dict(
        timing_source='synthetic', fps=data['fps'], frames=data['duration_frames'],
        canvas=list(CANVAS), preview=list(PREVIEW), styles=list(STYLES),
        clock_sha256=canonical(dict(timeline=data, captions=cues, pose=trace)),
        shots=[dict(id=shot['id'], start_frame=shot['start_frame'], end_frame=shot['end_frame'],
                    action_seconds=shot['action'], hit_seconds=shot['hit']) for shot in data['shots']],
    )


def check():
    story, data, cues, trace, node = comparison_timeline()
    # No browser, media process or output file is needed for this check.
    js = landscape_script(film_js(data, [], story))
    subprocess.run([node, '--input-type=module', '--check'], input=js, encoding='utf-8', check=True)
    subprocess.run([node, '--check', str(TREATMENTS)], check=True)
    print(json.dumps(describe(data, cues, trace), indent=2))


def prepare_landscape_film(source, directory, data, story, *, size=PREVIEW, treatments=TREATMENTS,
                           actor_layer=False, canvas_size=CANVAS):
    film = prepare_film(source, directory, data, [], story, preview=False)
    main = film / 'main.js'
    main.write_text(landscape_script(main.read_text(encoding='utf-8'), actor_layer=actor_layer), encoding='utf-8')
    page = film / 'index.html'
    html = page.read_text(encoding='utf-8')
    marker = '<canvas width="1080" height="1920"></canvas>'
    if html.count(marker) != 1:
        raise ValueError('Unexpected production HTML canvas')
    width, height = canvas_size
    w, h = size
    canvas = f'<canvas width="{width}" height="{height}" style="width:{w}px;height:{h}px"></canvas>'
    page.write_text(html.replace(marker, canvas), encoding='utf-8')
    shutil.copyfile(treatments, film / 'treatments.mjs')
    return film


def render_worker():
    from v75_runner import render_chunk_command, verify_picture

    require_owned_worker()
    source, bench, node = preflight(ROOT, 'preview')
    story, data, cues, trace, _ = comparison_timeline()
    output = ROOT / 'output/landscape_comparison'
    output.mkdir(parents=True, exist_ok=True)
    run = Path(mkdtemp(prefix='second_signal_', dir=output))
    film = prepare_landscape_film(source, run / 'film', data, story)
    report = describe(data, cues, trace)
    report.update(status='incomplete', samples={})
    save(run / 'comparison.json', report)
    print(f'Comparison output: {run}', flush=True)
    size = f'{PREVIEW[0]}x{PREVIEW[1]}'
    # One browser worker and one treatment at a time. QC is the existing
    # frame/PTS/full-decode check. Record each successful sample before continuing.
    for style in STYLES:
        media = run / f'{style}.mp4'
        started = monotonic()
        render_chunk_command(
            [node, bench / 'core/render/video.mjs', film, '--size', size, '--fps', str(data['fps']),
             '--workers', '1', '--q', f'treatment={style}', '--out', media],
            bench, run / f'{style}.stderr.log',
        )
        verify_picture(media, data['duration_frames'], size)
        report['samples'][style] = dict(path=media.name, sha256=digest(media),
                                        render_and_qc_seconds=round(monotonic() - started, 3))
        save(run / 'comparison.json', report)
    report['status'] = 'complete'
    save(run / 'comparison.json', report)


def main():
    from production_queue import Deferred, check_media_host
    from v75_safety import SafetyStop

    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument('--check', action='store_true')
    mode.add_argument('--render', action='store_true')
    mode.add_argument('--_worker', action='store_true', help=argparse.SUPPRESS)
    args = parser.parse_args()
    try:
        if args.check:
            check()
        elif args._worker:
            render_worker()
        else:
            with exclusive(ROOT / 'cache/v74'):
                check_media_host()
                preflight(ROOT, 'preview')
                return guarded_run([sys.executable, '-B', str(Path(__file__).resolve()), '--_worker'], ROOT)
    except (Deferred, SafetyStop, RuntimeError, OSError, ValueError, subprocess.SubprocessError) as exc:
        print(f'Comparison stopped: {exc}', file=sys.stderr)
        return 1
    return 0


if __name__ == '__main__':
    sys.exit(main())
