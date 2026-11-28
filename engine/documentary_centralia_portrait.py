"""Render the Centralia Short with original documentary artwork on its V7.6 clock."""
import argparse
from copy import deepcopy
from math import ceil
from pathlib import Path
import shutil
import subprocess
import sys
from time import perf_counter

from documentary_centralia_host import ART_SETS, ART_TREATMENT, SOURCE_LEDGER, SUPPORT
from documentary_explanation import explanation_clock, validate_explanation
from documentary_prototype import FPS, ROOT, validate_mux
from landscape_comparison import landscape_script
from production_queue import Deferred, check_media_host
from release_qc import check_captions
from v4_cache import digest, exclusive, read, save
from v74_contract import norm
from v74_media import canonical, file_entry, preflight
from v74_picture import compile_pose, node_path, prepare_film
from v75_mux import encode_mux
from v75_qc import POLICY_PATH
from v75_runner import (Run, hashes, join_pictures, picture_code_identity, render_chunk_command,
                        runtime_identity, safe_retry, signatures, verify_picture, wrap_chunk)
from v75_safety import SafetyStop, guarded_run, require_owned_worker
from v76_production import Episode, captions_srt, verified

BRIEF = ROOT / 'stories/documentary/centralia_leave_short.brief.json'
TREATMENT = Path(__file__).with_suffix('.mjs')
MODULES = (*SUPPORT, ART_SETS, ART_TREATMENT, TREATMENT.with_name('documentary_explanation.mjs'))
SIZE = (540, 960)
VIDEO_SIZE = '540x960'
GAS = dict(shot='hidden_risk', source='control_invisible', question='How could gas reach the house?',
           claim='Gas from the mine fire could move through cracks in the ground.',
           baseline='Burning coal lies under a house and its basement.',
           answer='Gas can reach the basement through a break in the ground.',
           steps=dict(reveal=dict(cue='Gas', picture='Show the coal, fracture and basement in section.'),
                      action=dict(cue='cracks', picture='Trace the route upward through the rock.'),
                      result=dict(cue='basement', picture='Hold the completed route into the basement.')))


def inputs(node):
    episode = Episode(ROOT, read(BRIEF))
    base = episode.candidate('preview')
    manifest = read(verified(ROOT, base['manifest']))
    artifacts = {name: verified(ROOT, manifest['artifacts'][name])
                 for name in ('timeline.json', 'cues.json', 'mix.wav')}
    data, cues = (read(artifacts[name]) for name in ('timeline.json', 'cues.json'))
    shots = {shot['id']: shot for shot in data['shots']}
    if tuple(shots) != ('the_house', 'hidden_risk', 'the_offer', 'one_car', 'room_left'):
        raise ValueError('Portrait staging requires the exact five Centralia Short beats')
    ledger = read(SOURCE_LEDGER)
    sources = {item['id'] for chapter in ledger['chapters'] for block in chapter['blocks']
               for item in block['shots'] if item['evidence']}
    validate_explanation(GAS, shots[GAS['shot']], sources)

    def onset(ident, word):
        shot = shots[ident]
        rows = [(ceil(t * FPS), origin) for text, t, _, origin in shot['word_rows'] if norm(text) == word]
        if len(rows) != 1 or rows[0][1] != 'kokoro' or not shot['start_frame'] <= rows[0][0] < shot['end_frame']:
            raise ValueError(f'{ident}: expected one native onset for {word}')
        return rows[0][0]

    marks = dict(gas=explanation_clock(GAS, data), fire=onset('the_house', 'fire'),
                 pull=onset('one_car', 'pull'), distance=onset('one_car', 'distance'))
    if marks['distance'] - marks['pull'] < FPS or shots['one_car']['end_frame'] - marks['distance'] < FPS:
        raise ValueError('The vehicle needs a visible departure and a result hold')
    picture = deepcopy(data)
    picture['portrait'] = marks
    picture['shots'][1]['camera']['from'][1] = 875
    trace = compile_pose(picture, node)
    return episode, base, artifacts['mix.wav'], picture, cues, trace


def render():
    require_owned_worker()
    source, bench, node = preflight(ROOT, 'preview')
    episode, base, mix, picture, cues, trace = inputs(node)
    run = Run(ROOT, episode.story, 'documentary-portrait')
    code = signatures((Path(__file__).name, TREATMENT.name, *(p.name for p in MODULES), 'landscape_comparison.py'))
    common = dict(code=code, runtime=runtime_identity(bench, node, ROOT, 'preview'), size=VIDEO_SIZE,
                  engine=picture_code_identity(), art=hashes(source, ('toon.js', 'chars.js')),
                  picture=canonical(picture), captions=canonical(cues), production=episode.hashes['story_sha256'])
    parts, counts = [], []
    for shot in picture['shots']:
        start, end = shot['start_frame'], shot['end_frame']

        def build(path):
            film = prepare_film(source, path / 'film', picture, cues, episode.story, preview=True)
            module = film / 'main.js'
            script = landscape_script(module.read_text(encoding='utf8'), actor_layer=True)
            module.write_text(script + '\nconst portraitBase=window.render;\n'
                              'window.render=t=>{portraitBase(t);kinoCaption(t);};\n', encoding='utf8')
            shutil.copyfile(TREATMENT, film / 'treatments.mjs')
            for support in MODULES:
                shutil.copyfile(support, film / support.name)
            wrap_chunk(film, start, end)
            render_chunk_command([node, bench / 'core/render/video.mjs', film, '--size', VIDEO_SIZE,
                                  '--fps', str(FPS), '--workers', '1', '--out', path / 'picture.mp4'],
                                 bench, path / 'render.stderr.log')

        label = 'shot:' + shot['id']
        started = perf_counter()
        folder = run.get('picture', label, dict(common, start=start, end=end), ('picture.mp4',), build,
                         lambda path: verify_picture(path / 'picture.mp4', end - start, VIDEO_SIZE), retry=safe_retry)
        run.j['stages'][label]['wall_seconds'] = round(perf_counter() - started, 2)
        run.flush()
        parts.append(folder / 'picture.mp4')
        counts.append(end - start)

    srt, policy = captions_srt(cues), read(POLICY_PATH)
    name = 'centralia_leave_portrait_preview.mp4'
    evidence = dict(brief=file_entry(BRIEF, ROOT), preview_base=base, mix=file_entry(mix, ROOT),
                    sources=file_entry(SOURCE_LEDGER, ROOT), marks=picture['portrait'],
                    frames=picture['duration_frames'], seconds=picture['duration'])

    def assemble(path):
        joined = path / 'picture.mp4'
        join_pictures(parts, counts, joined, VIDEO_SIZE)
        media = path / name
        encode_mux(path, name, joined, mix, policy)
        findings = validate_mux(media, picture, trace, SIZE, policy)
        joined.unlink()
        captions = media.with_suffix('.srt')
        captions.write_text(srt, encoding='utf8', newline='\n')
        save(path / 'review.json', dict(**evidence, media=file_entry(media, ROOT), srt=file_entry(captions, ROOT),
             caption_phrases=check_captions(captions, picture['duration_frames']), findings=findings,
             loudness=file_entry(path / 'loudness.json', ROOT), playback='pending'))

    result = run.get('mux', 'documentary-portrait', dict(common, evidence=evidence, policy=policy,
                     parts=[digest(part) for part in parts], mux=signatures(('v75_mux.py', 'v75_qc.py'))),
                     (name, Path(name).with_suffix('.srt').name, 'review.json', 'loudness.json',
                      'normalization.json'), assemble)
    report = result / 'review.json'
    run.finish(report, report)
    print('PREVIEW:', result / name, '\nREPORT:', report, '\nRUN:', run.path, flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    command = parser.add_mutually_exclusive_group(required=True)
    command.add_argument('--check', action='store_true')
    command.add_argument('--render', action='store_true')
    command.add_argument('--_worker', action='store_true', help=argparse.SUPPRESS)
    args = parser.parse_args()
    try:
        if args.check:
            node = node_path(ROOT)
            *_, picture, _, _ = inputs(node)
            subprocess.run([node, '--check', TREATMENT], check=True)
            print(f"CHECKED: {picture['duration_frames']} native frames, {picture['portrait']}")
        elif args._worker:
            render()
        else:
            with exclusive(ROOT / 'cache/v74'):
                check_media_host()
                preflight(ROOT, 'preview')
                return guarded_run([sys.executable, '-B', str(Path(__file__).resolve()), '--_worker'], ROOT)
    except (Deferred, KeyError, OSError, ValueError, RuntimeError, SafetyStop, subprocess.SubprocessError) as exc:
        print(f'Centralia portrait stopped: {exc}', file=sys.stderr)
        return 1
    return 0


if __name__ == '__main__':
    sys.exit(main())
