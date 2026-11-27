"""A bounded alternate cut of the verified Apollo 12 preview."""
import argparse
from copy import deepcopy
import json
from pathlib import Path
import shutil
import subprocess
import sys

import numpy as np

from documentary_prototype import FPS, PREVIEW, ROOT, chapter_story, plan, verified_candidate
from landscape_comparison import landscape_script, prepare_landscape_film
from production_queue import Deferred, check_media_host
from render_v74 import compile_timeline
from v4_cache import Asset, digest, exclusive, read, save
from v74_contract import norm
from v74_media import canonical, command, file_entry, preflight
from v74_picture import compile_pose, film_js, node_path
from v75_qc import probe
from v75_runner import (
    Run, inspect_asset, picture_code_identity, render_chunk_command,
    runtime_identity, safe_retry, signatures, verify_picture, wrap_chunk,
)
from v75_safety import SafetyStop, guarded_run, require_owned_worker
from v76_production import verified

PREVIEW_SHA = 'redacted_historical_evidence'
TREATMENT = Path(__file__).with_suffix('.mjs')
SHOTS = ('aaron', 'bean')


def apply_direction(story):
    aaron, bean = (next(s for s in story['scenes'] if s['id'] == key) for key in SHOTS)
    aaron.update(
        environment='laboratory',
        camera={'mode': 'glide', 'from': [536, 955, 1.18], 'to': [557, 918, 1.38]},
        actors=[dict(id='aaron_standin', x=325, y=1200, look=1)],
        objects=[dict(id='ground_console', type='console', x=670, y=1200)],
        events=[dict(id='approach', kind='walk', actor='aaron_standin',
                     at={'word_index': 2}, until={'word_index': 10}, to=[465, 1200])],
    )
    bean_words = [norm(w) for w in bean['text'].split()]
    switch = bean_words.index('switch')
    change = bean_words.index('change')
    bean.update(
        camera={'mode': 'static', 'from': [510, 974, 1.82]},
        actors=[dict(id='bean_standin', x=445, y=1200, look=1)],
        objects=[dict(id='aux_console', type='console', x=600, y=1200)],
        events=[dict(id='select_aux', kind='interact', actor='bean_standin', object='aux_console',
                     at={'word_index': switch}, until={'word_index': change})],
    )


def inputs():
    doc = plan()
    pointer, manifest = verified_candidate(doc, 'preview')
    if manifest['artifacts']['media']['sha256'] != PREVIEW_SHA:
        raise ValueError('Cinematic proof requires the reviewed b243d69 preview')
    journal = ROOT / 'cache/v75/runs' / doc['id'] / canonical(doc) / 'documentary-preview/run.json'
    previous = read(journal)
    if previous.get('state') != 'complete' or previous.get('manifest') != pointer:
        raise ValueError('Completed preview journal no longer binds the reviewed manifest')
    stage = previous['stages']['voice:signal']
    asset = Asset(ROOT / 'cache/v75/assets', stage['stage'], stage['inputs'], stage['names'])
    status, raw = inspect_asset(asset, stage['manifest'])
    if status != 'ready' or asset.folder.name != stage['key']:
        raise ValueError('Recorded Signal chapter voice and rows did not verify')
    chapter = next(ch for ch in doc['chapters'] if ch['id'] == 'signal')
    story = chapter_story(doc, deepcopy(chapter))
    apply_direction(story)
    data, cues, _, _ = compile_timeline(story, np.load(raw / 'raw.npy', allow_pickle=False),
                                        read(raw / 'rows.json'))
    node = node_path(ROOT)
    trace = compile_pose(data, node)
    shots = [s for s in data['shots'] if s['id'] in SHOTS]
    actual = [s for s in manifest['clock']['shots'] if s['id'] in SHOTS]
    origin = next(c['start_frame'] for c in manifest['clock']['chapters'] if c['id'] == 'signal')
    if len(shots) != len(SHOTS) or any(
        local[k] + origin != master[k] for local, master in zip(shots, actual)
        for k in ('start_frame', 'end_frame')
    ):
        raise ValueError('The proof must use the exact reviewed shot boundaries')
    start, end = shots[0]['start_frame'], shots[-1]['end_frame']
    contacts = next(s['contacts'] for s in trace['shots'] if s['id'] == 'bean')
    if not any(c.get('event') == 'select_aux' and c['state']['active'] for c in contacts):
        raise ValueError('Console contact was not resolved')
    caption_cues = []
    for target in ('auxiliary', 'switch'):
        matches = [c for c in cues if start / FPS <= c['t0'] < end / FPS
                   and any(norm(w['text']) == target for w in c['words'])]
        if len(matches) != 1:
            raise ValueError(f'Expected one caption cue for {target}')
        caption_cues.extend(matches)
    story['impact_words'] = ['auxiliary', 'switch']
    report = dict(baseline=pointer, source_media=manifest['artifacts']['media'],
                  parent_start_frame=start + origin, parent_end_frame=end + origin,
                  frames=end-start, selective_cues=len(caption_cues), contacts=contacts)
    return doc, story, data, caption_cues, start, end, report


def sample_script(data, cues, story):
    js = film_js(data, cues, story)
    for old, new in (
        ('let size=78,lines=[];', 'let size=50,lines=[];'),
        ('w.width>820', 'w.width>1250'),
        ('let x=520-', 'let x=canvas.width/2-'),
        ('const y=1450+', 'const y=canvas.height-126+'),
    ):
        if js.count(old) != 1:
            raise ValueError('Unexpected V7.6 caption layout source')
        js = js.replace(old, new)
    return landscape_script(js)


def render():
    require_owned_worker()
    doc, story, data, cues, start, end, report = inputs()
    source, bench, node = preflight(ROOT, 'preview')
    rt = runtime_identity(bench, node, ROOT, 'preview')
    size = f'{PREVIEW[0]}x{PREVIEW[1]}'
    source_audio = verified(ROOT, report['source_media'])
    js = sample_script(data, cues, story)
    run = Run(ROOT, doc, 'cinematic-proof')
    key = dict(js=canonical(js), code=signatures((Path(__file__).name, TREATMENT.name)),
               picture_code=picture_code_identity(), runtime=rt,
               art={name: digest(source / name) for name in ('toon.js', 'chars.js')},
               source_media=report['source_media']['sha256'], start=start, end=end, size=size)

    def build(path):
        film = prepare_landscape_film(source, path / 'film', data, story, treatments=TREATMENT)
        (film / 'main.js').write_text(js, encoding='utf8')
        wrap_chunk(film, start, end)
        picture = path / 'picture.mp4'
        render_chunk_command([node, bench / 'core/render/video.mjs', film, '--size', size,
                              '--fps', str(FPS), '--workers', '1', '--out', picture],
                             bench, path / 'render.stderr.log')
        verify_picture(picture, end - start, size)
        result = path / 'cinematic_sample.mp4'
        duration = (end - start) / FPS
        command(['ffmpeg', '-nostdin', '-v', 'error', '-i', picture, '-ss',
                 f"{report['parent_start_frame']/FPS:.9f}", '-i', source_audio, '-map', '0:v:0',
                 '-map', '1:a:0', '-t', f'{duration:.9f}', '-c:v', 'copy', '-c:a', 'aac',
                 '-b:a', '256k', '-movflags', '+faststart', result], path)
        streams = probe(result, '-show_streams')['streams']
        audio = next(s for s in streams if s['codec_type'] == 'audio')
        video = next(s for s in streams if s['codec_type'] == 'video')
        if (int(video['nb_frames']) != end - start
                or abs(float(audio['duration']) - duration) > .065
                or abs(float(video['duration']) - duration) > .065):
            raise ValueError('Proof mux differs from the exact sample clock')
        save(path / 'comparison.json', {**report, 'proof': file_entry(result, ROOT)})

    result = run.get('picture', 'alternate-scene-pair', key,
                     ('cinematic_sample.mp4', 'comparison.json'), build, retry=safe_retry)
    verification = result / 'comparison.json'
    run.finish(verification, verification)
    print('PROOF:', result / 'cinematic_sample.mp4', flush=True)
    print('COMPARISON:', verification, flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    options = parser.add_mutually_exclusive_group(required=True)
    options.add_argument('--check', action='store_true')
    options.add_argument('--render', action='store_true')
    options.add_argument('--_worker', action='store_true', help=argparse.SUPPRESS)
    args = parser.parse_args()
    try:
        if args.check:
            _, story, data, cues, _, _, report = inputs()
            node = node_path(ROOT)
            subprocess.run([node, '--input-type=module', '--check'], input=sample_script(data, cues, story),
                           encoding='utf8', check=True)
            subprocess.run([node, '--check', str(TREATMENT)], check=True)
            print(json.dumps(report, indent=2))
        elif args._worker:
            render()
        else:
            with exclusive(ROOT / 'cache/v74'):
                check_media_host()
                preflight(ROOT, 'preview')
                return guarded_run([sys.executable, '-B', str(Path(__file__).resolve()), '--_worker'], ROOT)
    except (Deferred, SafetyStop, ValueError, RuntimeError, OSError, subprocess.SubprocessError) as exc:
        print(f'Cinematic proof stopped: {exc}', file=sys.stderr)
        return 1
    return 0


if __name__ == '__main__':
    sys.exit(main())
