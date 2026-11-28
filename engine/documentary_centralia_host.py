"""Check or locally render the Centralia proofs and opening chapter slice."""
import argparse
import json
import math
from pathlib import Path
import shutil
import subprocess
import sys
from time import perf_counter

from documentary_explanation import explanation_clock, validate_explanation
from documentary_prototype import (AUDIO_FILES, FPS, PREVIEW, ROOT, chapter_clocks, chapter_story,
                                   synthetic_clock, validate_mux)
from landscape_comparison import landscape_script, prepare_landscape_film
from production_queue import Deferred, check_media_host
from release_qc import check_captions
from v4_cache import digest, exclusive, read, save
from v74_contract import norm, validate
from v74_media import canonical, file_entry, preflight
from v74_picture import film_js, node_path
from v75_mux import encode_mux
from v75_qc import POLICY_PATH
from v75_runner import (Run, hashes, join_pictures, picture_code_identity, render_chunk_command,
                        runtime_identity, safe_retry, signatures, verify_picture, voice_identity, wrap_chunk)
from v75_safety import SafetyStop, guarded_run, require_owned_worker
from v76_production import captions_srt

BRIEF = ROOT / 'stories/documentary/centralia_host_proof.json'
OPENING_SLICE = BRIEF.with_name('centralia_opening_slice.json')
SOURCE_LEDGER = BRIEF.with_name('centralia_documentary.json')
TREATMENT = Path(__file__).with_suffix('.mjs')
ART_TREATMENT = TREATMENT.with_name('documentary_centralia_art.mjs')
ART_SETS = TREATMENT.with_name('documentary_centralia_sets.mjs')
EXPLANATION = BRIEF.with_name('centralia_opening_explanation.json')
EXPLANATION_ART = TREATMENT.with_name('documentary_centralia_explanation.mjs')
EXPLANATION_SUPPORT = [ART_TREATMENT, TREATMENT.with_name('documentary_explanation.mjs')]
SUPPORT = [TREATMENT.with_name(name) for name in ('documentary_centralia_proof.mjs', 'landscape_captions.mjs')]
SIZE = f'{PREVIEW[0]}x{PREVIEW[1]}'
VISUAL_CUES = {'room': ['fire'], 'street': ['Centralia'], 'pit': ['spotted'], 'seam': ['reached'],
               'work': ['water', 'clay', 'burning'], 'move': ['give', 'leave'], 'lot': ['down']}
OPENING_SHOTS = ('room', 'stoop', 'street', 'block', 'roadside', 'window', 'pit')


def inputs(brief=BRIEF):
    doc = read(brief)
    chapter, = doc['chapters']
    story = chapter_story(doc, chapter)
    validate(story)
    beats = chapter['scenes']
    if brief == OPENING_SLICE:
        proof = read(BRIEF)
        ledger = read(SOURCE_LEDGER)
        sources = {shot['id'] for section in ledger['chapters'] for block in section['blocks']
                   for shot in block['shots'] if shot['evidence']}
        if (doc['selected_hook'] != proof['selected_hook']
                or story['scenes'][0]['text'] != proof['chapters'][0]['scenes'][0]['scene']['text']
                or tuple(s['id'] for s in story['scenes']) != OPENING_SHOTS
                or any(not beat['picture'] or not beat['sources'] or not set(beat['sources']) <= sources
                       for beat in beats)):
            raise ValueError('The opening slice needs the approved opening and sourced shot direction')
    elif (tuple(s['id'] for s in story['scenes']) != tuple(VISUAL_CUES)
          or not story['scenes'][0]['text'].startswith(doc['selected_hook'] + ' ')
          or any(not beat['sources'] or any(cite.split()[0] not in doc['sources'] for cite in beat['sources'])
                 for beat in beats)):
        raise ValueError('The seven-shot proof needs its exact hook and source keys')
    return doc, story


def picture_timeline(data, cues, visual_cues=VISUAL_CUES, duration=(32, 58)):
    low, high = duration
    if not low * FPS <= data['duration_frames'] <= high * FPS:
        raise ValueError(f"Preview duration {data['duration']:.2f}s is outside {low}–{high}s")
    marks, highlights = {}, set()
    for shot in data['shots']:
        marks[shot['id']] = frames = {}
        for word in visual_cues[shot['id']]:
            token = norm(word)
            rows = [(a, origin) for w, a, _, origin in shot['word_rows'] if norm(w) == token]
            if len(rows) != 1 or rows[0][1] != 'kokoro':
                raise ValueError(f"{shot['id']}: expected one native onset for {word}")
            onset = rows[0][0]
            frames[word] = frame = math.ceil(onset * FPS)
            if not shot['start_frame'] <= frame <= shot['end_frame'] - 8:
                raise ValueError(f"{shot['id']}: cue {word} needs eight visible frames")
            highlights.add((token, onset))
    captions = []
    for cue in cues:
        words = [dict(text=w['text'], **({'emphasis_frame': math.ceil(w['a'] * FPS)}
                 if (norm(w['text']), w['a']) in highlights else {})) for w in cue['words']]
        captions.append(dict(start_frame=math.ceil(cue['t0'] * FPS), end_frame=math.ceil(cue['t1'] * FPS), words=words))
    return {**data, 'hostMarks': marks, 'hostCues': captions}


def opening_picture(doc, data, cues):
    marks = {beat['scene']['id']: beat['visual_cues'] for beat in doc['chapters'][0]['scenes']}
    expected = {'room': ['fire'], 'street': ['Centralia'], 'window': ['street'], 'pit': ['May']}
    if any(words != expected.get(shot, []) for shot, words in marks.items()):
        raise ValueError('The opening slice cues must match the art treatment')
    return picture_timeline(data, cues, marks, (45, 85))


def opening_explanation(doc):
    plan = read(EXPLANATION)
    beat = next(beat for beat in doc['chapters'][0]['scenes'] if beat['scene']['id'] == 'window')
    validate_explanation(plan, beat['scene'], beat['sources'])
    if plan['steps'].get('exit', {}).get('cue') != 'street':
        raise ValueError('The Centralia explanation must exit on the existing street cut')
    return plan


def render(art_pass=False, chapter_slice=False, explanation_pilot=False):
    import numpy as np
    from v74_audio import mix_audio

    require_owned_worker()
    brief = OPENING_SLICE if chapter_slice else BRIEF
    doc, story = inputs(brief)
    explanation = opening_explanation(doc) if explanation_pilot else None
    evidence = {'brief': file_entry(brief, ROOT)}
    if explanation_pilot:
        evidence['explanation'] = file_entry(EXPLANATION, ROOT)
    if chapter_slice:
        evidence['source_ledger'] = file_entry(SOURCE_LEDGER, ROOT)
    source, bench, node = preflight(ROOT, 'preview')
    treatment = ART_TREATMENT if art_pass or chapter_slice else TREATMENT
    support = [*SUPPORT, ART_SETS] if treatment == ART_TREATMENT else SUPPORT
    if explanation_pilot:
        profile, media_name = 'documentary-opening-explanation', 'centralia_opening_explanation.mp4'
    elif chapter_slice:
        profile, media_name = 'documentary-opening-slice', 'centralia_opening_slice.mp4'
    elif art_pass:
        profile, media_name = 'documentary-host-art', 'centralia_host_art.mp4'
    else:
        profile, media_name = 'documentary-host-proof', 'centralia_host_proof.mp4'
    run = Run(ROOT, doc, profile)
    model = voice_identity(story)
    (_, _, clock_dir, data, cues, trace), = chapter_clocks(doc, run, node, model)
    picture = opening_picture(doc, data, cues) if chapter_slice else picture_timeline(data, cues)
    explanation_marks = explanation_clock(explanation, data) if explanation else None
    runtime = runtime_identity(bench, node, ROOT, 'preview')
    code = signatures((Path(__file__).name, treatment.name, *(p.name for p in support), 'landscape_comparison.py'))
    common = dict(clock=canonical(picture), code=code, size=SIZE, runtime=runtime,
                  picture_code=picture_code_identity(), art=hashes(source, ('toon.js', 'chars.js')))
    parts, counts = [], []
    for shot in data['shots']:
        start, end = shot['start_frame'], shot['end_frame']
        use_explanation = explanation_marks and shot['id'] == explanation_marks['shot']
        shot_picture, shot_treatment, shot_support = picture, treatment, support
        shot_inputs = dict(common, start=start, end=end)
        if use_explanation:
            shot_picture = dict(picture, explanation=explanation_marks)
            shot_treatment = EXPLANATION_ART
            shot_support = [*support, *EXPLANATION_SUPPORT]
            shot_inputs.update(clock=canonical(shot_picture),
                               code={**code, **signatures((EXPLANATION_ART.name, EXPLANATION_SUPPORT[-1].name))})

        def build(path):
            film = prepare_landscape_film(source, path / 'film', shot_picture, story,
                                          treatments=shot_treatment, actor_layer=True)
            for module in shot_support:
                shutil.copyfile(module, film / module.name)
            wrap_chunk(film, start, end)
            render_chunk_command([node, bench / 'core/render/video.mjs', film, '--size', SIZE, '--fps', str(FPS),
                                  '--workers', '1', '--out', path / 'picture.mp4'], bench, path / 'render.stderr.log')

        label = 'shot:' + shot['id']
        started = perf_counter()
        folder = run.get('picture', label, shot_inputs,
                         ('picture.mp4',), build, lambda p: verify_picture(p / 'picture.mp4', end - start, SIZE),
                         retry=safe_retry)
        if chapter_slice:
            entry = run.j['stages'][label]
            entry['wall_seconds'] = round(perf_counter() - started, 2)
            run.flush()
            print(f"PICTURE {shot['id']}: {entry['status']}, {entry['wall_seconds']:.2f}s", flush=True)
        parts.append(folder / 'picture.mp4')
        counts.append(end - start)

    def mix(path):
        mix_audio(source, path, data, np.load(clock_dir / 'voice.npy', allow_pickle=False), trace)

    stems = run.get('mix', 'proof-mix', dict(clock=canonical(data), trace=canonical(trace),
                    voice=digest(clock_dir / 'voice.npy'), code=signatures(('v74_audio.py', 'render_v72.py')),
                    recipe=[digest(source / 'music/score.py'), digest(source.parents[2] / 'core/audio/sfx.py')],
                    packages=model['packages']), AUDIO_FILES, mix)
    policy, srt = read(POLICY_PATH), captions_srt(cues)

    def assemble(path):
        joined, media = path / 'picture.mp4', path / media_name
        join_pictures(parts, counts, joined, SIZE)
        encode_mux(path, media.name, joined, stems / 'mix.wav', policy)
        findings = validate_mux(media, data, trace, PREVIEW, policy)
        joined.unlink()
        subtitles = media.with_suffix('.srt')
        subtitles.write_text(srt, encoding='utf8', newline='\n')
        count = check_captions(subtitles, data['duration_frames'])
        save(path / 'review.json', dict(media=file_entry(media, ROOT), srt=file_entry(subtitles, ROOT),
             frames=data['duration_frames'], seconds=data['duration'], **evidence,
             **({'explanation_frames': explanation_marks} if explanation else {}),
             shots=[dict(id=s['id'], start_frame=s['start_frame'], end_frame=s['end_frame']) for s in data['shots']],
             visual_cues=picture['hostMarks'], caption_phrases=count, findings=findings, picture_code=code,
             loudness=file_entry(path / 'loudness.json', ROOT), playback='pending'))

    output = run.get('mux', 'host-proof', dict(parts=[digest(p) for p in parts], counts=counts,
                     audio=digest(stems / 'mix.wav'), trace=canonical(trace), srt=srt, policy=policy,
                     **evidence, **common, media_name=media_name,
                     mux_code=signatures(('v75_mux.py', 'v75_qc.py', 'run_lemo_reference_fixed.py'))),
                     (media_name, Path(media_name).with_suffix('.srt').name, 'review.json',
                      'loudness.json', 'normalization.json'), assemble)
    report = output / 'review.json'
    run.finish(report, report)
    print('PROOF:', output / media_name)
    print('REPORT:', report)
    if chapter_slice:
        print('RUN:', run.path)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument('--check', action='store_true')
    mode.add_argument('--render', action='store_true')
    mode.add_argument('--_worker', action='store_true', help=argparse.SUPPRESS)
    treatment = parser.add_mutually_exclusive_group()
    treatment.add_argument('--art-pass', action='store_true', help='Use the richer set artwork on the same proof clock')
    treatment.add_argument('--chapter-slice', action='store_true', help='Use the revised documentary opening')
    treatment.add_argument('--explanation-pilot', action='store_true', help='Use the gas path cutaway on the opening clock')
    args = parser.parse_args()
    chapter_slice = args.chapter_slice or args.explanation_pilot
    try:
        if args.check:
            doc, story = inputs(OPENING_SLICE if chapter_slice else BRIEF)
            explanation = opening_explanation(doc) if args.explanation_pilot else None
            node = node_path(ROOT)
            data, cues = synthetic_clock(story, node)
            picture = opening_picture(doc, data, cues) if chapter_slice else picture_timeline(data, cues)
            marks = explanation_clock(explanation, data) if explanation else None
            if marks:
                picture = dict(picture, explanation=marks)
            subprocess.run([node, '--input-type=module', '--check'],
                           input=landscape_script(film_js(picture, [], story), actor_layer=True), encoding='utf8', check=True)
            modules = [ART_TREATMENT, ART_SETS] if args.art_pass or chapter_slice else [TREATMENT]
            if explanation:
                modules.extend((EXPLANATION_ART, EXPLANATION_SUPPORT[-1]))
            for module in modules:
                subprocess.run([node, '--check', str(module)], check=True)
            print(json.dumps(dict(clock='synthetic', seconds=data['duration'], shots=len(data['shots']),
                                  captions=len(cues), visual_cues=picture['hostMarks'],
                                  **({'explanation_frames': marks} if explanation else {})), indent=2))
        elif args._worker:
            render(args.art_pass, chapter_slice, args.explanation_pilot)
        else:
            with exclusive(ROOT / 'cache/v74'):
                check_media_host()
                preflight(ROOT, 'preview')
                worker = [sys.executable, '-B', str(Path(__file__).resolve()), '--_worker']
                if args.explanation_pilot:
                    worker.append('--explanation-pilot')
                elif args.chapter_slice:
                    worker.append('--chapter-slice')
                elif args.art_pass:
                    worker.append('--art-pass')
                return guarded_run(worker, ROOT)
    except (Deferred, OSError, RuntimeError, ValueError, SafetyStop, subprocess.SubprocessError) as exc:
        print(f'Centralia host proof stopped: {exc}', file=sys.stderr)
        return 1
    return 0


if __name__ == '__main__':
    sys.exit(main())
