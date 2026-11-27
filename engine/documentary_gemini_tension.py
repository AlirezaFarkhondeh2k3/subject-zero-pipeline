"""Prepare or render the bounded Gemini VIII documentary tension sequence."""
import argparse
import json
import math
from pathlib import Path
import shutil
import subprocess
import sys
from time import monotonic

from documentary_prototype import (AUDIO_FILES, FPS, PREVIEW, ROOT, chapter_clocks, chapter_story,
                                   master_clock, synthetic_clock, validate_mux)
from landscape_comparison import landscape_script, prepare_landscape_film
from production_queue import Deferred, check_media_host
from release_qc import check_captions
from v4_cache import digest, exclusive, read, save
from v74_contract import norm, validate
from v74_media import canonical, file_entry, preflight
from v74_picture import compile_pose, film_js, node_path
from v75_mux import encode_mux
from v75_qc import POLICY_PATH
from v75_runner import (Run, hashes, join_pictures, picture_code_identity, render_chunk_command,
                        runtime_identity, safe_retry, signatures, verify_picture, voice_identity, wrap_chunk)
from v75_safety import SafetyStop, guarded_run, require_owned_worker
from v76_production import captions_srt, verified


BRIEF = ROOT / 'stories/documentary/gemini8_tension_proof.json'
TREATMENT = Path(__file__).with_suffix('.mjs')
SUPPORT = [TREATMENT.with_name(name) for name in ('documentary_gemini_opening.mjs', 'landscape_captions.mjs')]
OPENING_REPORT_SHA = 'redacted_historical_evidence'
OPENING_MEDIA_SHA = 'redacted_historical_evidence'
SHOTS = ('approach', 'dock', 'quiet', 'drift', 'correct', 'return')
SIZE = f'{PREVIEW[0]}x{PREVIEW[1]}'


def inputs():
    doc = read(BRIEF)
    chapter, = doc['chapters']
    story = chapter_story(doc, chapter)
    validate(story)
    if tuple(scene['id'] for scene in story['scenes']) != SHOTS or any(
        not item['sources'] or any(s.split()[0] not in doc['sources'] for s in item['sources'])
        for item in chapter['scenes']
    ):
        raise ValueError('Expected the six sourced docking and correction shots')
    journals = (ROOT / 'cache/v75/runs/gemini8_opening_cinematic').glob('*/documentary-opening-proof/run.json')
    opening = next((entry['manifest'] for path in journals if (entry := read(path))['state'] == 'complete'
                    and entry['manifest']['sha256'] == OPENING_REPORT_SHA), None)
    if opening is None:
        raise ValueError('Accepted Gemini VIII opening report is missing')
    proof = read(verified(ROOT, opening))
    if proof['picture']['sha256'] != OPENING_MEDIA_SHA:
        raise ValueError('Opening media differs from the accepted proof')
    verified(ROOT, proof['picture'])
    return doc, chapter, story, opening


def picture_timeline(data, cues, trace):
    if not 45 * FPS <= data['duration_frames'] <= 60 * FPS:
        raise ValueError(f"Tension proof duration {data['duration']:.2f}s is outside 45–60s")
    correction = next(shot for shot in trace['shots'] if shot['id'] == 'correct')
    contacts = [c for c in correction['contacts'] if c['event'] == 'correct_attitude'
                and c['state']['active'] and c['error'] <= 2]
    if len(contacts) != 1 or correction['end_frame'] - contacts[0]['frame'] < FPS + 12:
        raise ValueError('Control must make contact and leave at least one second of stabilized picture')
    captions = []
    highlights = {'lock', 'again'}
    for cue in cues:
        start, end = (math.ceil(cue[key] * FPS) for key in ('t0', 't1'))
        words = []
        for word in cue['words']:
            entry = dict(text=word['text'])
            if word['native'] and norm(word['text']) in highlights:
                entry['emphasis_frame'] = math.ceil(word['a'] * FPS)
            words.append(entry)
        captions.append(dict(start_frame=start, end_frame=end, words=words))
    return {**data, 'tensionCues': captions, 'contactFrame': contacts[0]['frame']}


def render():
    require_owned_worker()
    started = monotonic()
    doc, chapter, story, opening = inputs()
    source, bench, node = preflight(ROOT, 'preview')
    run = Run(ROOT, doc, 'documentary-tension-proof')
    model = voice_identity(story)
    (_, _, clock_dir, data, cues, trace), = chapter_clocks(doc, run, node, model)
    picture = picture_timeline(data, cues, trace)
    master, _ = master_clock([(chapter, data, cues)])
    runtime = runtime_identity(bench, node, ROOT, 'preview')
    code = signatures((Path(__file__).name, TREATMENT.name, *(p.name for p in SUPPORT), 'landscape_comparison.py'))
    common = dict(data=canonical(picture), code=code, size=SIZE, runtime=runtime, picture_code=picture_code_identity(),
                  art=hashes(source, ('toon.js', 'chars.js')))
    parts, counts, picture_times = [], [], {}
    for shot in data['shots']:
        start, end = shot['start_frame'], shot['end_frame']

        def build(path):
            film = prepare_landscape_film(source, path / 'film', picture, story, treatments=TREATMENT)
            for module in SUPPORT:
                shutil.copyfile(module, film / module.name)
            wrap_chunk(film, start, end)
            media = path / 'picture.mp4'
            timer = monotonic()
            render_chunk_command([node, bench / 'core/render/video.mjs', film, '--size', SIZE, '--fps', str(FPS),
                                  '--workers', '1', '--out', media], bench, path / 'render.stderr.log')
            verify_picture(media, end - start, SIZE)
            save(path / 'timing.json', dict(seconds=round(monotonic() - timer, 3)))

        part = run.get('picture', 'gemini:' + shot['id'], dict(**common, start=start, end=end),
                       ('picture.mp4', 'timing.json'), build, retry=safe_retry)
        parts.append(part / 'picture.mp4')
        counts.append(end - start)
        picture_times[shot['id']] = read(part / 'timing.json')['seconds']

    from v74_audio import mix_audio
    import numpy as np

    def build_mix(path):
        voice = np.load(clock_dir / 'voice.npy', allow_pickle=False)
        mix_audio(source, path, data, voice, trace)

    stems = run.get('mix', 'gemini-mix', dict(clock=canonical(data), trace=canonical(trace),
                    voice=digest(clock_dir / 'voice.npy'), code=signatures(('v74_audio.py', 'render_v72.py')),
                    recipe=[digest(source / 'music/score.py'), digest(source.parents[2] / 'core/audio/sfx.py')],
                    packages=model['packages']), AUDIO_FILES, build_mix)
    srt = captions_srt(cues)
    policy = read(POLICY_PATH)

    def assemble(path):
        joined = path / 'picture.mp4'
        join_pictures(parts, counts, joined, SIZE)
        media = path / 'gemini_tension.mp4'
        encode_mux(path, media.name, joined, stems / 'mix.wav', policy)
        findings = validate_mux(media, master, trace, PREVIEW, policy)
        joined.unlink()
        subtitles = media.with_suffix('.srt')
        subtitles.write_text(srt, encoding='utf8', newline='\n')
        total = check_captions(subtitles, data['duration_frames'])
        save(path / 'gemini_tension.json', dict(brief=file_entry(BRIEF, ROOT), accepted_opening=opening,
             media=file_entry(media, ROOT), selectable_captions=file_entry(subtitles, ROOT),
             loudness=file_entry(path / 'loudness.json', ROOT), clock='local_narration',
             frames=data['duration_frames'], fps=FPS, duration_seconds=data['duration'],
             shots=[dict(id=shot['id'], start_frame=shot['start_frame'], end_frame=shot['end_frame'])
                    for shot in data['shots']], contact_frame=picture['contactFrame'],
             native_words=sum(w['native'] for cue in cues for w in cue['words']),
             words=sum(len(cue['words']) for cue in cues), captions=total,
             render_and_picture_qc_seconds=picture_times, findings=findings, playback='pending'))

    proof = run.get('mux', 'gemini-tension', dict(parts=[digest(p) for p in parts], mix=digest(stems / 'mix.wav'),
                    trace=canonical(trace), clock=canonical(data), srt=srt, opening=opening, times=picture_times,
                    runtime=runtime, code={**code, **signatures(('v75_mux.py', 'v75_qc.py', 'v75_qc_policy.json',
                                                               'run_lemo_reference_fixed.py'))}),
                    ('gemini_tension.mp4', 'gemini_tension.srt', 'gemini_tension.json',
                     'loudness.json', 'normalization.json'), assemble)
    report = proof / 'gemini_tension.json'
    run.finish(report, report)
    print('PROOF:', proof / 'gemini_tension.mp4', flush=True)
    print('REPORT:', report, flush=True)
    print(f'INVOCATION: {monotonic() - started:.1f} seconds', flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument('--check', action='store_true')
    mode.add_argument('--render', action='store_true')
    mode.add_argument('--_worker', action='store_true', help=argparse.SUPPRESS)
    args = parser.parse_args()
    try:
        if args.check:
            _, _, story, opening = inputs()
            node = node_path(ROOT)
            data, cues = synthetic_clock(story, node)
            picture = picture_timeline(data, cues, compile_pose(data, node))
            subprocess.run([node, '--input-type=module', '--check'],
                           input=landscape_script(film_js(picture, [], story)), encoding='utf8', check=True)
            subprocess.run([node, '--check', str(TREATMENT)], check=True)
            print(json.dumps(dict(clock='synthetic', duration_seconds=data['duration'], shots=len(SHOTS),
                                  captions=len(cues), contact_frame=picture['contactFrame'],
                                  opening_sha256=opening['sha256']), indent=2))
        elif args._worker:
            render()
        else:
            with exclusive(ROOT / 'cache/v74'):
                check_media_host()
                preflight(ROOT, 'preview')
                return guarded_run([sys.executable, '-B', str(Path(__file__).resolve()), '--_worker'], ROOT)
    except (Deferred, SafetyStop, RuntimeError, OSError, ValueError, subprocess.SubprocessError) as exc:
        print(f'Gemini tension proof stopped: {exc}', file=sys.stderr)
        return 1
    return 0


if __name__ == '__main__':
    sys.exit(main())
