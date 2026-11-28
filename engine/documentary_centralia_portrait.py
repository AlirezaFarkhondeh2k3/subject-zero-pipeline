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
                        runtime_identity, safe_retry, signatures, shorts_duration_ok, verify_picture, wrap_chunk)
from v75_safety import SafetyStop, guarded_run, require_owned_worker
from v76_production import Episode, captions_srt, verified

BRIEF = ROOT / 'stories/documentary/centralia_leave_short.brief.json'
ROAD_BRIEF = BRIEF.with_name('centralia_road_short.brief.json')
TREATMENT = Path(__file__).with_suffix('.mjs')
ROAD_TREATMENT = TREATMENT.with_name('documentary_centralia_road_portrait.mjs')
MODULES = (*SUPPORT, ART_SETS, ART_TREATMENT, TREATMENT.with_name('documentary_explanation.mjs'))
SIZE = (540, 960)
# The same browser assembly serves both profiles. Bump if picture generation changes.
PICTURE_ASSEMBLY = 'redacted_historical_evidence'
GAS = dict(shot='hidden_risk', source='control_invisible', question='How could gas reach the house?',
           claim='Gas from the mine fire could move through cracks in the ground.',
           baseline='Burning coal lies under a house and its basement.',
           answer='Gas can reach the basement through a break in the ground.',
           steps=dict(reveal=dict(cue='Gas', picture='Show the coal, fracture and basement in section.'),
                      action=dict(cue='cracks', picture='Trace the route upward through the rock.'),
                      result=dict(cue='basement', picture='Hold the completed route into the basement.')))
SUPPORT_LOSS = dict(shot='support_fails', source='fire_support', question='How can fire beneath a road make it sink?',
                    claim='A fire can consume coal pillars that help hold up the overlying rock.',
                    baseline='Coal pillars help support the rock beneath a continuous road.',
                    answer='When the support fails, the ground above can sink.',
                    steps=dict(reveal=dict(cue='pillars', picture='Show two intact supports in the mine.'),
                               action=dict(cue='burns', picture='Reduce a pillar while the other stays intact.'),
                               result=dict(cue='sink', picture='Show the ground above lowering and hold.')))


def audio_candidate(episode):
    episode.require_story(quality_required=True)
    production = episode.hashes['story_sha256']
    path = ROOT / 'cache/v75/runs' / episode.story['id'] / production / 'audio/run.json'
    journal = read(path)
    if journal['state'] != 'complete' or any(s['stage'] == 'picture' for s in journal['stages'].values()):
        raise ValueError('A completed audio-only render is required')
    ref, qc_ref = journal['manifest'], journal['qc']
    manifest, qc = (read(verified(ROOT, item)) for item in (ref, qc_ref))
    if (manifest['profile'] != 'audio' or manifest['production_sha256'] != production
            or canonical(read(verified(ROOT, manifest['artifacts']['story.json']))) != production
            or qc['profile'] != 'audio' or qc['overall'] not in ('pass', 'warn')
            or qc['build_sha256'] != ref['sha256'] or qc['policy_sha256'] != digest(POLICY_PATH)
            or qc['qc_source_sha256'] != signatures(('v75_qc.py',))['v75_qc.py']
            or not shorts_duration_ok(manifest['duration_frames'])):
        raise ValueError('Audio evidence must match the current Short, QC and duration')
    return dict(manifest=ref, qc=qc_ref, profile='audio', duration_frames=manifest['duration_frames'])


def inputs(node, from_audio=False, brief=BRIEF):
    episode = Episode(ROOT, read(brief))
    base = audio_candidate(episode) if from_audio else episode.candidate('preview')
    manifest = read(verified(ROOT, base['manifest']))
    artifacts = {name: verified(ROOT, manifest['artifacts'][name])
                 for name in ('timeline.json', 'cues.json', 'mix.wav')}
    data, cues = (read(artifacts[name]) for name in ('timeline.json', 'cues.json'))
    if data['duration_frames'] != base['duration_frames']:
        raise ValueError('Native clock and manifest have different durations')
    shots = {shot['id']: shot for shot in data['shots']}
    ledger = read(SOURCE_LEDGER)
    sources = {item['id'] for chapter in ledger['chapters'] for block in chapter['blocks']
               for item in block['shots'] if item['evidence']}
    if brief == ROAD_BRIEF:
        if tuple(shots) != ('surface_drop', 'support_fails', 'one_repair', 'road_closes'):
            raise ValueError('Road staging requires its exact four beats')
        validate_explanation(SUPPORT_LOSS, shots[SUPPORT_LOSS['shot']], sources)
        picture = dict(data, portrait=dict(support=explanation_clock(SUPPORT_LOSS, data)))
        return episode, base, artifacts['mix.wav'], picture, cues, compile_pose(picture, node)
    if tuple(shots) != ('the_house', 'hidden_risk', 'the_offer', 'one_car', 'room_left'):
        raise ValueError('Portrait staging requires the exact five Centralia Short beats')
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


def approved_preview(episode, base, expected, from_audio=False, brief=BRIEF):
    path = ROOT / 'cache/v75/runs' / episode.story['id'] / episode.hashes['story_sha256']
    profile = 'documentary-portrait-audio' if from_audio else 'documentary-portrait'
    journal = read(path / profile / 'run.json')
    if journal['state'] != 'complete':
        raise ValueError('A complete portrait preview is required before 1080p output')
    reference = journal['manifest']
    report = read(verified(ROOT, reference))
    if (report['media']['sha256'] != expected or report['preview_base'] != base
            or report['brief'] != file_entry(brief, ROOT)):
        raise ValueError('The supplied checksum must match this exact portrait preview')
    for name in ('media', 'srt', 'sources', 'mix'):
        verified(ROOT, report[name])
    return reference


def render(final_sha=None, from_audio=False, brief=BRIEF):
    require_owned_worker()
    profile = 'final' if final_sha else 'preview'
    dimensions = (1080, 1920) if final_sha else SIZE
    size = f'{dimensions[0]}x{dimensions[1]}'
    source, bench, node = preflight(ROOT, profile)
    episode, base, mix, picture, cues, trace = inputs(node, from_audio, brief)
    reference = approved_preview(episode, base, final_sha, from_audio, brief) if final_sha else None
    journal_profile = 'documentary-portrait' + ('-audio' if from_audio else '') + ('-final' if final_sha else '')
    run = Run(ROOT, episode.story, journal_profile)
    road = brief == ROAD_BRIEF
    treatment = ROAD_TREATMENT if road else TREATMENT
    modules = (*SUPPORT, TREATMENT.with_name('documentary_explanation.mjs')) if road else MODULES
    code = {Path(__file__).name: PICTURE_ASSEMBLY, **signatures(
        (treatment.name, *(p.name for p in modules), 'landscape_comparison.py'))}
    common = dict(code=code, runtime=runtime_identity(bench, node, ROOT, profile), size=size,
                  engine=picture_code_identity(), art=hashes(source, ('toon.js', 'chars.js')),
                  picture=canonical(picture), captions=canonical(cues), production=episode.hashes['story_sha256'])
    parts, counts = [], []
    for shot in picture['shots']:
        start, end = shot['start_frame'], shot['end_frame']

        def build(path):
            film = prepare_film(source, path / 'film', picture, cues, episode.story, preview=not final_sha)
            module = film / 'main.js'
            script = landscape_script(module.read_text(encoding='utf8'), actor_layer=True)
            module.write_text(script + '\nconst portraitBase=window.render;\n'
                              'window.render=t=>{portraitBase(t);kinoCaption(t);};\n', encoding='utf8')
            shutil.copyfile(treatment, film / 'treatments.mjs')
            for support in modules:
                shutil.copyfile(support, film / support.name)
            wrap_chunk(film, start, end)
            render_chunk_command([node, bench / 'core/render/video.mjs', film, '--size', size,
                                  '--fps', str(FPS), '--workers', '1', '--out', path / 'picture.mp4'],
                                 bench, path / 'render.stderr.log')

        label = 'shot:' + shot['id']
        started = perf_counter()
        folder = run.get('picture', label, dict(common, start=start, end=end), ('picture.mp4',), build,
                         lambda path: verify_picture(path / 'picture.mp4', end - start, size), retry=safe_retry)
        run.j['stages'][label]['wall_seconds'] = round(perf_counter() - started, 2)
        run.flush()
        parts.append(folder / 'picture.mp4')
        counts.append(end - start)

    srt, policy = captions_srt(cues), read(POLICY_PATH)
    name = f'centralia_{"road" if road else "leave"}_portrait_{profile}.mp4'
    evidence = dict(brief=file_entry(brief, ROOT), preview_base=base, mix=file_entry(mix, ROOT),
                    sources=file_entry(SOURCE_LEDGER, ROOT), marks=picture['portrait'],
                    frames=picture['duration_frames'], seconds=picture['duration'])
    if reference:
        evidence['reviewed_preview'] = reference

    def assemble(path):
        joined = path / 'picture.mp4'
        join_pictures(parts, counts, joined, size)
        media = path / name
        encode_mux(path, name, joined, mix, policy)
        findings = validate_mux(media, picture, trace, dimensions, policy)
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
    print('FINAL:' if final_sha else 'PREVIEW:', result / name,
          '\nREPORT:', report, '\nRUN:', run.path, flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    command = parser.add_mutually_exclusive_group(required=True)
    command.add_argument('--check', action='store_true')
    command.add_argument('--render', action='store_true')
    command.add_argument('--final', metavar='PREVIEW_SHA256', help='Render 1080×1920 from the reviewed portrait preview')
    command.add_argument('--_worker', action='store_true', help=argparse.SUPPRESS)
    parser.add_argument('--_final-sha', help=argparse.SUPPRESS)
    parser.add_argument('--from-audio', action='store_true', help='Use verified V7.6 audio-only stages')
    parser.add_argument('--road', action='store_true', help='Use the Route 61 documentary Short')
    args = parser.parse_args()
    brief = ROAD_BRIEF if args.road else BRIEF
    from_audio = args.from_audio or args.road
    try:
        if args.check:
            node = node_path(ROOT)
            *_, picture, _, _ = inputs(node, from_audio, brief)
            subprocess.run([node, '--check', ROAD_TREATMENT if args.road else TREATMENT], check=True)
            print(f"CHECKED: {picture['duration_frames']} native frames, {picture['portrait']}")
        elif args._worker:
            render(args._final_sha, from_audio, brief)
        else:
            if args.final:
                episode = Episode(ROOT, read(brief))
                base = audio_candidate(episode) if from_audio else episode.candidate('preview')
                approved_preview(episode, base, args.final, from_audio, brief)
            with exclusive(ROOT / 'cache/v74'):
                check_media_host()
                preflight(ROOT, 'final' if args.final else 'preview')
                worker = [sys.executable, '-B', str(Path(__file__).resolve()), '--_worker']
                if args.final:
                    worker.extend(('--_final-sha', args.final))
                if args.from_audio:
                    worker.append('--from-audio')
                if args.road:
                    worker.append('--road')
                return guarded_run(worker, ROOT)
    except (Deferred, KeyError, OSError, ValueError, RuntimeError, SafetyStop, subprocess.SubprocessError) as exc:
        print(f'Centralia portrait stopped: {exc}', file=sys.stderr)
        return 1
    return 0


if __name__ == '__main__':
    sys.exit(main())
