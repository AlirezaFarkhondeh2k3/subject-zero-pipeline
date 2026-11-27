"""Check or render the bounded, silent Centralia road-to-mine proof."""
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
from v4_cache import exclusive, read, save
from v74_contract import norm
from v74_media import canonical, file_entry, preflight
from v74_picture import film_js, node_path
from v75_runner import (Run, hashes, picture_code_identity, render_chunk_command, runtime_identity,
                        safe_retry, signatures, verify_picture)
from v75_safety import SafetyStop, guarded_run, require_owned_worker
from v76_production import captions_srt


BRIEF = ROOT / 'stories/documentary/centralia_launch_development.json'
TREATMENT = Path(__file__).with_suffix('.mjs')
CAPTIONS = TREATMENT.with_name('landscape_captions.mjs')
SIZE = f'{PREVIEW[0]}x{PREVIEW[1]}'


def inputs(node, cinematic=False):
    brief = read(BRIEF)
    if brief['opening_sequence'][0]['narration'] != brief['opening']:
        raise ValueError('Opening draft and proof narration differ')
    road, separator, below = brief['opening'].partition('. ')
    if not separator or not below.startswith('The fire damaging it was underground.'):
        raise ValueError('Expected the sourced road-to-mine opening in the development brief')
    staging = dict(environment='city', actors=[], objects=[], detail='sparse',
                   camera={'mode': 'static', 'from': [540, 925, 1]})
    story = dict(schema=2, id='centralia_road_proof', title=brief['working_title'], scenes=[
        dict(**staging, id='road', text=road + '.', action_word='route', hit_word='sank'),
        dict(**staging, id='mine', text=below, action_word='damaging', hit_word='underground'),
    ])
    data, cues = synthetic_clock(story, node)
    frames = data['duration_frames']
    if not 6 * FPS <= frames <= 15 * FPS:
        raise ValueError('Road proof must fit the 6–15 second preview budget')
    data['centraliaCues'] = []
    for cue in cues:
        words = []
        for word in cue['words']:
            item = dict(text=word['text'])
            if norm(word['text']) in {'sank', 'underground'}:
                item['emphasis_frame'] = math.ceil(word['a'] * FPS)
            words.append(item)
        data['centraliaCues'].append(dict(start_frame=math.ceil(cue['t0'] * FPS),
                                          end_frame=math.ceil(cue['t1'] * FPS), words=words))
    report = dict(brief=file_entry(BRIEF, ROOT), source=brief['sources']['chronology'], clock='synthetic',
                  audio='silent', fps=FPS, size=SIZE, frames=frames,
                  reveal_frame=data['shots'][1]['start_frame'], caption_count=len(cues))
    if cinematic:
        onsets = {norm(word['text']): math.ceil(word['a'] * FPS) for cue in cues for word in cue['words']}
        marks = dict(reveal=report['reveal_frame'], below=onsets['in'], **{'return': onsets['road']},
                     homes=onsets['could'], end=frames - 1)
        anchors = [0, *marks.values()]
        if any(b - a < FPS for a, b in zip(anchors, anchors[1:])):
            raise ValueError('Cinematic opening needs distinct road, mine and return beats')
        data['centraliaMotion'] = marks
        report.update(treatment='cinematic', motion_frames=marks)
    return story, data, captions_srt(cues), report


def render(cinematic=False):
    require_owned_worker()
    source, bench, node = preflight(ROOT, 'preview')
    story, data, srt, report = inputs(node, cinematic)
    run = Run(ROOT, story, 'centralia-cinematic-preview' if cinematic else 'centralia-road-preview')
    key = dict(data=canonical(data), report=report, runtime=runtime_identity(bench, node, ROOT, 'preview'),
               code=signatures((Path(__file__).name, TREATMENT.name, CAPTIONS.name, 'landscape_comparison.py')),
               picture_code=picture_code_identity(), art=hashes(source, ('toon.js', 'chars.js')))

    def build(path):
        film = prepare_landscape_film(source, path / 'film', data, story, treatments=TREATMENT)
        shutil.copyfile(CAPTIONS, film / CAPTIONS.name)
        movie = path / 'centralia_road_proof.mp4'
        start = monotonic()
        render_chunk_command([node, bench / 'core/render/video.mjs', film, '--size', SIZE, '--fps', str(FPS),
                              '--workers', '1', '--out', movie], bench, path / 'render.stderr.log')
        verify_picture(movie, report['frames'], SIZE)
        subtitles = movie.with_suffix('.srt')
        subtitles.write_text(srt, encoding='utf8', newline='\n')
        save(path / 'review.json', {**report, 'media': file_entry(movie, ROOT), 'srt': file_entry(subtitles, ROOT),
                                    'render_and_picture_qc_seconds': round(monotonic() - start, 3), 'playback': 'pending'})

    result = run.get('picture', 'road-to-mine', key, ('centralia_road_proof.mp4', 'centralia_road_proof.srt', 'review.json'),
                     build, retry=safe_retry)
    review = result / 'review.json'
    run.finish(review, review)
    print('PROOF:', result / 'centralia_road_proof.mp4', flush=True)
    print('REPORT:', review, flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument('--check', action='store_true')
    mode.add_argument('--render', action='store_true')
    mode.add_argument('--_worker', action='store_true', help=argparse.SUPPRESS)
    parser.add_argument('--cinematic', action='store_true', help='Use the revised moving-camera treatment')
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
                invocation = [sys.executable, '-B', str(Path(__file__).resolve()), '--_worker']
                if args.cinematic:
                    invocation.append('--cinematic')
                return guarded_run(invocation, ROOT)
    except (Deferred, OSError, RuntimeError, ValueError, SafetyStop, subprocess.SubprocessError) as exc:
        print(f'Centralia proof stopped: {exc}', file=sys.stderr)
        return 1
    return 0


if __name__ == '__main__':
    sys.exit(main())
