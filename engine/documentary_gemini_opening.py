"""Check or render a silent Gemini VIII opening study on a synthetic clock."""
import argparse
import json
import math
from pathlib import Path
import shutil
import subprocess
import sys
from time import monotonic

from documentary_prototype import FPS, PREVIEW, ROOT, synthetic_clock
from landscape_comparison import landscape_script, prepare_landscape_film
from production_queue import Deferred, check_media_host
from v4_cache import digest, exclusive, read, save
from v74_media import canonical, file_entry, preflight
from v74_picture import compile_pose, film_js, node_path
from v75_runner import (Run, picture_code_identity, render_chunk_command, runtime_identity, safe_retry,
                        signatures, verify_picture)
from v75_safety import SafetyStop, guarded_run, require_owned_worker
from v76_production import captions_srt


BRIEF = ROOT / 'stories/documentary/gemini8_development.json'
TREATMENT = Path(__file__).with_suffix('.mjs')
CAPTION_STYLE = TREATMENT.with_name('landscape_captions.mjs')
SIZE = f'{PREVIEW[0]}x{PREVIEW[1]}'


def cinematic_scenes():
    scenes = []
    for shot, text, action, hit, camera, actor, target in (
        ('correct', 'Armstrong slows the turn. Then it starts again.', 'slows', 'starts',
         [505, 970, 1.57], (430, 'determined', 1), 585),
        ('separate', 'The Agena pulls clear. Gemini keeps turning.', 'pulls', 'turning',
         [540, 925, 1.05], None, None),
        ('regain', 'Now the horizon swings past faster. The problem is still with them.', 'swings', 'faster',
         [555, 970, 1.68], (635, 'startled', -1), 487),
    ):
        scene = dict(id=shot, text=text, action_word=action, hit_word=hit, environment='spaceship',
                     camera={'mode': 'static', 'from': camera}, detail='sparse', actors=[], objects=[], events=[])
        if actor:
            x, reaction, look = actor
            scene['actors'].append(dict(id='armstrong', x=x, y=1200, look=look, reaction=reaction))
            scene['objects'].append(dict(id='control', type='console', x=target, y=1200))
            scene['events'].append(dict(id='correct_attitude', kind='interact', actor='armstrong', object='control',
                                        at={'word_index': 0}, until={'word_index': 2}))
        scenes.append(scene)
    return scenes


def inputs(node, cinematic=False):
    brief = read(BRIEF)
    opening = brief['chapters'][0]['narration'][0]
    cabin_text = 'The Agena drifts clear of the window.'
    exterior_text = 'Now the horizon swings past faster. The problem is still with them.'
    if not opening.startswith(cabin_text) or not opening.endswith(exterior_text):
        raise ValueError('Opening study text no longer matches the development draft')
    common = dict(environment='spaceship', camera={'mode': 'static', 'from': [540, 925, 1.05]},
                  objects=[], detail='sparse')
    story = dict(schema=2, id='gemini8_opening', title=brief['title'], scenes=[
        dict(**common, id='cabin', text=cabin_text, action_word='drifts', hit_word='clear', actors=[
            dict(id='armstrong', x=315, y=1180, scale=1.10, look=1, reaction='uneasy'),
            dict(id='scott', x=770, y=1180, scale=1.10, look=-1, reaction='uneasy'),
        ]),
        dict(**common, id='exterior', text=exterior_text, action_word='swings', hit_word='faster', actors=[]),
    ])
    if cinematic:
        story.update(id='gemini8_opening_cinematic', scenes=cinematic_scenes())
    data, cues = synthetic_clock(story, node)
    frames = data['duration_frames']
    if not 5 * FPS <= frames <= (13 if cinematic else 10) * FPS:
        raise ValueError('Opening study exceeds its preview length budget')
    data['openingCues'] = [dict(start_frame=math.ceil(cue['t0'] * FPS), end_frame=math.ceil(cue['t1'] * FPS),
                                words=[dict(text=word['text']) for word in cue['words']]) for cue in cues]
    report = dict(brief=file_entry(BRIEF, ROOT), clock='synthetic', audio='silent', fps=FPS, size=SIZE, frames=frames,
                  cut_frame=data['shots'][1]['start_frame'], caption_count=len(cues), status='visual_study')
    if cinematic:
        trace = compile_pose(data, node)
        contacts = {shot['id']: contact['frame'] for shot in trace['shots'] for contact in shot['contacts']
                    if contact['kind'] == 'interact' and contact['error'] <= 2 and contact['state']['active']}
        if set(contacts) != {'correct', 'regain'}:
            raise ValueError('Both control actions must make verifiable contact')
        data['openingContactFrames'] = contacts
        report.update(treatment='cinematic', story_sha256=canonical(story), contacts=contacts,
                      cut_frames=[shot['start_frame'] for shot in data['shots'][1:]])
    return story, data, captions_srt(cues), report


def render(cinematic=False):
    require_owned_worker()
    source, bench, node = preflight(ROOT, 'preview')
    story, data, captions, report = inputs(node, cinematic)
    run = Run(ROOT, story, 'documentary-opening-proof')
    key = dict(data=canonical(data), captions=captions, report=report, picture_code=picture_code_identity(),
               code=signatures((Path(__file__).name, TREATMENT.name, CAPTION_STYLE.name, 'landscape_comparison.py')),
               runtime=runtime_identity(bench, node, ROOT, 'preview'),
               art={name: digest(source / name) for name in ('toon.js', 'chars.js')})

    def build(path):
        film = prepare_landscape_film(source, path / 'film', data, story, treatments=TREATMENT)
        shutil.copyfile(CAPTION_STYLE, film / CAPTION_STYLE.name)
        movie = path / 'gemini_opening.mp4'
        started = monotonic()
        render_chunk_command([node, bench / 'core/render/video.mjs', film, '--size', SIZE, '--fps', str(FPS),
                              '--workers', '1', '--out', movie], bench, path / 'render.stderr.log')
        verify_picture(movie, report['frames'], SIZE)
        sidecar = movie.with_suffix('.srt')
        sidecar.write_text(captions, encoding='utf8', newline='\n')
        save(path / 'gemini_opening.json', {**report, 'picture': file_entry(movie, ROOT),
                                           'selectable_captions': file_entry(sidecar, ROOT),
                                           'render_and_qc_seconds': round(monotonic() - started, 3)})

    result = run.get('picture', 'gemini-opening', key, ('gemini_opening.mp4', 'gemini_opening.srt', 'gemini_opening.json'),
                     build, retry=safe_retry)
    review = result / 'gemini_opening.json'
    run.finish(review, review)
    print('PROOF:', result / 'gemini_opening.mp4', flush=True)
    print('REPORT:', review, flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument('--check', action='store_true')
    mode.add_argument('--render', action='store_true')
    mode.add_argument('--_worker', action='store_true', help=argparse.SUPPRESS)
    parser.add_argument('--cinematic', action='store_true', help='Use the close-up and control-contact revision')
    args = parser.parse_args()
    try:
        if args.check:
            node = node_path(ROOT)
            story, data, _, report = inputs(node, args.cinematic)
            subprocess.run([node, '--input-type=module', '--check'], input=landscape_script(film_js(data, [], story)),
                           encoding='utf8', check=True)
            subprocess.run([node, '--check', str(TREATMENT)], check=True)
            print(json.dumps(report, indent=2))
        elif args._worker:
            render(args.cinematic)
        else:
            with exclusive(ROOT / 'cache/v74'):
                check_media_host()
                preflight(ROOT, 'preview')
                command = [sys.executable, '-B', str(Path(__file__).resolve()), '--_worker']
                if args.cinematic:
                    command.append('--cinematic')
                return guarded_run(command, ROOT)
    except (Deferred, SafetyStop, RuntimeError, OSError, ValueError, subprocess.SubprocessError) as exc:
        print(f'Gemini opening stopped: {exc}', file=sys.stderr)
        return 1
    return 0


if __name__ == '__main__':
    sys.exit(main())
