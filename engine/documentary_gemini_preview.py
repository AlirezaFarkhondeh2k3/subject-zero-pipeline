"""Prepare a local, resumable five-chapter Gemini VIII preview."""
import argparse
from itertools import groupby
import json
import math
from pathlib import Path
import re
import shutil
import subprocess
import sys
import wave

from documentary_caption_comparison import MEDIA_SHA, REPORT_SHA
from documentary_explanation import explanation_clock, validate_explanation
from documentary_gemini_tension import BRIEF as PROOF, SHOTS as PROOF_SHOTS, SUPPORT
from documentary_prototype import (AUDIO_FILES, CLOCK_FILES, FPS, PREVIEW, ROOT, SR, chapter_clocks,
                                   chapter_story, chapter_text, master_clock, synthetic_clock, validate_mux)
from landscape_comparison import landscape_script, prepare_landscape_film
from production_queue import Deferred, check_media_host
from release_qc import check_captions
from v4_cache import Asset, digest, exclusive, read, save
from v74_contract import norm, validate
from v74_media import canonical, file_entry, preflight
from v74_picture import compile_pose, film_js, node_path
from v75_mux import encode_mux
from v75_qc import POLICY_PATH
from v75_runner import (Run, hashes, inspect_asset, join_pictures, picture_code_identity, render_chunk_command,
                        runtime_identity, safe_retry, signatures, verify_picture, voice_identity, wrap_chunk)
from v75_safety import SafetyStop, guarded_run, require_owned_worker
from v76_production import captions_srt, verified


PLAN = ROOT / 'stories/documentary/gemini8_preview_plan.json'
DIRECTION = PLAN.with_name('gemini8_full_direction.json')
TREATMENT = Path(__file__).with_suffix('.mjs')
EXPLANATION = PLAN.with_name('gemini8_thrust_explanation.json')
EXPLANATION_ART = TREATMENT.with_name('documentary_gemini_explanation.mjs')
EXPLANATION_SUPPORT = [TREATMENT, TREATMENT.with_name('documentary_explanation.mjs')]
SIZE = f'{PREVIEW[0]}x{PREVIEW[1]}'
EXTERIOR = {'approach', 'coupled', 'separate', 'separate_labeled'}
EVIDENCE = {'systems', 'reserve', 'recovery_map', 'water', 'radio_gap'}
CABIN = {'opening', 'correct', 'quiet', 'drift', 'roll', 'stabilize', 'trend'}
CONTROL = {'opening', 'correct', 'stabilize'}


def split_paragraph(text, count):
    if count == 1 and 8 <= len(text.split()) <= 50:
        return [text]
    if count == 2:
        sentences = re.split(r'(?<=[.!?])\s+', text)
        pairs = [(' '.join(sentences[:i]), ' '.join(sentences[i:])) for i in range(1, len(sentences))]
        options = [pair for pair in pairs if all(8 <= len(p.split()) <= 50 for p in pair)]
        if options:
            return min(options, key=lambda pair: abs(len(pair[0].split()) - len(pair[1].split())))
    raise ValueError(f'Paragraph cannot fill {count} shots within the narration contract: {text[:64]}')


def make_scene(ident, mode, text):
    words = [norm(word) for word in text.split()]
    unique = [word for word in words if word and words.count(word) == 1]
    if not unique or mode not in EXTERIOR | EVIDENCE | CABIN:
        raise ValueError(f'Invalid narration cues or treatment for {ident}')
    scene = dict(id=ident, text=text, environment='spaceship', detail='sparse', actors=[], objects=[], events=[],
                 action_word=unique[0], hit_word=unique[-1], tension=.54,
                 camera={'mode': 'static', 'from': [540, 970, 1.55]})
    if mode in CABIN:
        left = mode in {'quiet', 'drift', 'roll'}
        scene['actors'] = [dict(id='scott' if left else 'armstrong', x=635 if left else 430, y=1200,
                                look=-1 if left else 1, reaction='neutral' if mode == 'quiet' else 'uneasy')]
        scene['camera']['from'] = [555, 970, 1.68] if left else [505, 970, 1.57]
    if mode in CONTROL:
        scene['objects'] = [dict(id='control', type='console', x=585, y=1200)]
        begin, end = (2, 5) if mode == 'opening' else (0, 3)
        scene['events'] = [dict(id='control_contact', kind='interact', actor='armstrong', object='control',
                                at={'word_index': begin}, until={'word_index': end})]
    if mode == 'opening':
        scene['hit_word'] = 'starts'
    if mode in {'quiet', 'water', 'coupled', 'approach'}:
        scene['tension'] = .24
    if mode in {'drift', 'trend', 'roll'}:
        scene['tension'] = .71
    return scene


def load_plan():
    plan = read(PLAN)
    direction = read(DIRECTION)
    draft = read(ROOT / direction['development_brief'])
    override = direction['opening_replacement']
    if [ch['id'] for ch in plan['chapters']] != [ch['id'] for ch in draft['chapters']]:
        raise ValueError('Preview chapters differ from the development brief')
    proof_doc = read(PROOF)
    doc = dict(id=plan['id'], title=draft['title'], chapters=[])
    for chapter, original in zip(plan['chapters'], draft['chapters']):
        for block in chapter['blocks']:
            if block.get('reuse') == 'tension_proof':
                scenes = proof_doc['chapters'][0]['scenes']
            elif 'insert' in block:
                if block['source'] not in draft['sources']:
                    raise ValueError(f"Unknown source for {block['id']}")
                scenes = [dict(visual=mode, scene=make_scene(f"{block['id']}_{i}", mode, line))
                          for i, (mode, line) in enumerate(block['insert'], 1)]
            else:
                scenes = []
                for index, *modes in block['paragraphs']:
                    text = (override['text'] if (chapter['id'], index) == (override['chapter'], override['paragraph_index'])
                            else original['narration'][index])
                    if (chapter['id'], index) == ('separation', 0):
                        first, separator, second = text.partition(' They separate ')
                        if not separator:
                            raise ValueError('The opening separation cue changed')
                        spoken = [first, 'They separate ' + second]
                    else:
                        spoken = split_paragraph(text, len(modes))
                    for i, (mode, line) in enumerate(zip(modes, spoken), 1):
                        scene = make_scene(f"{chapter['id']}_{index + 1}_{i}", mode, line)
                        scenes.append(dict(visual=mode, scene=scene))
            doc['chapters'].append(dict(id=block['id'], title=original['title'], parent=chapter['id'], scenes=scenes,
                                        reuse=block.get('reuse')))
    for block in doc['chapters']:
        validate(chapter_story(doc, block))
    return doc, direction['opening_replacement']['first_exterior_labels']


def accepted_stage(journal, name):
    entry = journal['stages'][name]
    asset = Asset(ROOT / 'cache/v75/assets', entry['stage'], entry['inputs'], entry['names'])
    status, directory = inspect_asset(asset, entry['manifest'])
    if status != 'ready' or entry['key'] != asset.folder.name:
        raise ValueError(f'Accepted proof stage did not verify: {name}')
    return directory


def explanation_pilot(doc):
    plan = read(EXPLANATION)
    block = next(block for block in doc['chapters'] if block['id'] == 'recovery_b')
    entry = next((entry for entry in block['scenes'] if entry['scene']['id'] == plan.get('shot')), None)
    if entry is None or entry['visual'] not in EVIDENCE:
        raise ValueError('Gemini explanation must use an evidence shot in the recovery block')
    draft = read(ROOT / read(DIRECTION)['development_brief'])
    recovery = next(chapter for chapter in draft['chapters'] if chapter['id'] == block['parent'])
    validate_explanation(plan, entry['scene'],
                         {cite.split()[0] for cite in recovery['evidence']} & draft['sources'].keys())
    return dict(doc, chapters=[block]), plan


def accepted_block():
    proof = read(PROOF)
    journal = read(ROOT / 'cache/v75/runs' / proof['id'] / canonical(proof) / 'documentary-tension-proof/run.json')
    if journal['state'] != 'complete' or journal['manifest']['sha256'] != REPORT_SHA:
        raise ValueError('Expected the accepted docking proof report')
    report = read(verified(ROOT, journal['manifest']))
    if report['media']['sha256'] != MEDIA_SHA:
        raise ValueError('Accepted docking proof media identity changed')
    verified(ROOT, report['media'])
    path = accepted_stage(journal, 'timeline:docking')
    data, cues, trace = (read(path / name) for name in CLOCK_FILES[:3])
    if (data['duration_frames'] != report['frames'] or tuple(s['id'] for s in data['shots']) != PROOF_SHOTS
            or captions_srt(cues) != verified(ROOT, report['selectable_captions']).read_text(encoding='utf8')):
        raise ValueError('Accepted docking proof clock differs from its captioned picture')
    pictures = [accepted_stage(journal, 'gemini:' + ident) / 'picture.mp4' for ident in PROOF_SHOTS]
    return path, data, cues, trace, pictures, journal['manifest']


def picture_clock(block, data, cues, trace, labels):
    visuals = {}
    for entry, shot, poses in zip(block['scenes'], data['shots'], trace['shots']):
        mode = entry['visual']
        kind = 'cabin' if mode in CABIN else 'exterior' if mode in EXTERIOR else 'evidence'
        row = dict(mode=mode, kind=kind, leftWindow=mode in {'quiet', 'drift', 'roll'})
        if mode in CONTROL:
            contacts = [c for c in poses['contacts'] if c['event'] == 'control_contact' and c['error'] <= 2
                        and c['state']['active']]
            settling = 72 if mode == 'stabilize' else 12
            if len(contacts) != 1 or shot['end_frame'] - contacts[0]['frame'] < settling + FPS:
                raise ValueError(f"No valid control contact and reaction hold in {shot['id']}")
            row['contact'] = contacts[0]['frame']
        visuals[shot['id']] = row
    display = []
    for cue in cues:
        words = []
        for word in cue['words']:
            item = dict(text=word['text'])
            if word['native'] and norm(word['text']) in {'again', 'uncrewed', 'reentry', 'fault'}:
                item['emphasis_frame'] = math.ceil(word['a'] * FPS)
            words.append(item)
        display.append(dict(start_frame=math.ceil(cue['t0'] * FPS), end_frame=math.ceil(cue['t1'] * FPS), words=words))
    return {**data, 'geminiVisuals': visuals, 'geminiCues': display, 'craftLabels': labels}


def production_clocks(doc, run, node, model, accepted):
    fresh = {row[0]['id']: row for row in chapter_clocks(
        {**doc, 'chapters': [b for b in doc['chapters'] if not b['reuse']]}, run, node, model)}
    return [((block, chapter_story(doc, block), *accepted[:4]) if block['reuse'] else fresh[block['id']])
            for block in doc['chapters']]


def whole_clock(clocks):
    master, cues = master_clock((block, data, captions) for block, _, _, data, captions, _ in clocks)
    actual = []
    for block, mark in zip((row[0] for row in clocks), master['chapters']):
        if not actual or actual[-1]['id'] != block['parent']:
            actual.append({**mark, 'id': block['parent']})
    master['chapters'] = actual
    return master, cues


def join_waves(inputs, destination, frames):
    count = 0
    with wave.open(str(destination), 'wb') as output:
        output.setparams((2, 3, SR, 0, 'NONE', 'not compressed'))
        for path in inputs:
            with wave.open(str(path), 'rb') as part:
                if (part.getnchannels(), part.getsampwidth(), part.getframerate()) != (2, 3, SR):
                    raise ValueError('Chapter mix streams differ from the master PCM profile')
                count += part.getnframes()
                while data := part.readframes(SR):
                    output.writeframesraw(data)
    if count != frames * SR // FPS:
        raise ValueError('Joined chapter mix is not frame exact')


def mix_chapters(clocks, run, source, model, code):
    import numpy as np
    from v74_audio import mix_audio

    mixes = []
    for parent, blocks in groupby(clocks, key=lambda row: row[0]['parent']):
        blocks = list(blocks)
        clock, _ = whole_clock(blocks)
        audio_trace = dict(shots=[dict(id=s['id'], contacts=[]) for s in clock['shots']])

        def mix(path):
            voice = np.concatenate([np.load(row[2] / 'voice.npy', allow_pickle=False) for row in blocks])
            mix_audio(source, path, clock, voice, audio_trace)

        stage = run.get('mix', 'chapter-mix:' + parent, dict(clock=clock,
                         voice=[digest(row[2] / 'voice.npy') for row in blocks], code=code, packages=model['packages'],
                         recipe=[digest(source / 'music/score.py'), digest(source.parents[2] / 'core/audio/sfx.py')]),
                        AUDIO_FILES, mix)
        mixes.append(stage / 'mix.wav')
    return mixes


def worker(prepare_only, pilot=False):
    require_owned_worker()
    doc, labels = load_plan()
    if pilot:
        doc, plan = explanation_pilot(doc)
    else:
        plan = None
    accepted = None if pilot else accepted_block()
    source, bench, node = preflight(ROOT, 'audio' if prepare_only else 'preview')
    run = Run(ROOT, doc, 'gemini-thrust-explanation' if pilot else 'gemini-full-preview')
    model = voice_identity({})
    clocks = production_clocks(doc, run, node, model, accepted)
    master, cues = whole_clock(clocks)
    low, high = (20, 75) if pilot else (7 * 60, 12 * 60)
    if not low * FPS <= master['duration_frames'] <= high * FPS:
        raise ValueError(f"Actual narration duration {master['duration']:.2f}s is outside {low}–{high}s")
    authored = [None if block['reuse'] else picture_clock(block, data, words, trace, labels)
                for block, _, _, data, words, trace in clocks]
    marks = explanation_clock(plan, authored[0]) if plan else None
    if marks:
        print('EXPLANATION:', json.dumps(marks), flush=True)
    print(f"MEASURED: {master['duration']:.2f}s, {len(master['shots'])} shots, {len(cues)} caption phrases", flush=True)
    if prepare_only:
        return

    runtime = runtime_identity(bench, node, ROOT, 'preview')
    code = signatures((Path(__file__).name, TREATMENT.name, *(p.name for p in SUPPORT),
                       'landscape_comparison.py', 'v74_audio.py', 'render_v72.py'))
    common = dict(code=code, size=SIZE, runtime=runtime, picture_code=picture_code_identity(),
                  art=hashes(source, ('toon.js', 'chars.js')))
    parts, counts = [], []
    for (block, story, _, data, _, _), picture in zip(clocks, authored):
        counts.extend(shot['end_frame'] - shot['start_frame'] for shot in data['shots'])
        if block['reuse']:
            parts.extend(accepted[4])
            continue
        identity = canonical(picture)
        for shot in data['shots']:
            start, end = shot['start_frame'], shot['end_frame']
            shot_picture, treatment, support = picture, TREATMENT, SUPPORT
            shot_inputs = dict(common, clock=identity, start=start, end=end)
            if marks and shot['id'] == marks['shot']:
                shot_picture = dict(picture, explanation=marks)
                treatment, support = EXPLANATION_ART, [*SUPPORT, *EXPLANATION_SUPPORT]
                shot_inputs.update(clock=canonical(shot_picture),
                                   code={**code, **signatures((treatment.name, support[-1].name))})

            def build(path):
                film = prepare_landscape_film(source, path / 'film', shot_picture, story, treatments=treatment)
                for module in support:
                    shutil.copyfile(module, film / module.name)
                wrap_chunk(film, start, end)
                render_chunk_command([node, bench / 'core/render/video.mjs', film, '--size', SIZE, '--fps', str(FPS),
                                      '--workers', '1', '--out', path / 'picture.mp4'], bench, path / 'render.stderr.log')

            folder = run.get('picture', 'shot:' + shot['id'], shot_inputs,
                             ('picture.mp4',), build, lambda p: verify_picture(p / 'picture.mp4', end - start, SIZE),
                             retry=safe_retry)
            parts.append(folder / 'picture.mp4')

    mixes = mix_chapters(clocks, run, source, model, code)

    def join(path):
        join_pictures(parts, counts, path / 'picture.mp4', SIZE)
        join_waves(mixes, path / 'mix.wav', master['duration_frames'])

    merge = run.get('join', 'master-join', dict(parts=[digest(p) for p in parts], counts=counts,
                    audio=[digest(p) for p in mixes], code=code, runtime=runtime), ('picture.mp4', 'mix.wav'), join)
    policy = read(POLICY_PATH)
    trace = dict(shots=[s for row in clocks for s in row[-1]['shots']])
    srt = captions_srt(cues)
    inputs = dict(plan=file_entry(PLAN, ROOT), direction=file_entry(DIRECTION, ROOT),
                  development=file_entry(ROOT / read(DIRECTION)['development_brief'], ROOT))
    media_name = 'gemini8_thrust_explanation.mp4' if pilot else 'gemini8_preview.mp4'
    if pilot:
        inputs['explanation'] = file_entry(EXPLANATION, ROOT)
    review = dict(explanation_frames=marks) if pilot else dict(accepted_docking=accepted[5])

    def assemble(path):
        media = path / media_name
        encode_mux(path, media.name, merge / 'picture.mp4', merge / 'mix.wav', policy)
        findings = validate_mux(media, master, trace, PREVIEW, policy)
        subtitles = media.with_suffix('.srt')
        subtitles.write_text(srt, encoding='utf8', newline='\n')
        total = check_captions(subtitles, master['duration_frames'])
        chapters = path / 'chapters.txt'
        chapters.write_text(chapter_text(master), encoding='utf8')
        save(path / 'review.json', dict(media=file_entry(media, ROOT), srt=file_entry(subtitles, ROOT),
             **review, inputs=inputs, clock=master,
             chapters=file_entry(chapters, ROOT), frames=master['duration_frames'], duration=master['duration'],
             visual_captions='burned_in_selective', caption_phrases=total, findings=findings,
             loudness=file_entry(path / 'loudness.json', ROOT), playback='pending'))

    completed = run.get('mux', 'local-preview', dict(join=hashes(merge, ('picture.mp4', 'mix.wav')),
                        clock=master, srt=srt, policy=policy, runtime=runtime, inputs=inputs,
                        review=review, media_name=media_name, code={**code, **signatures(('v75_mux.py', 'v75_qc.py',
                                                     'run_lemo_reference_fixed.py'))}),
                        (media_name, Path(media_name).with_suffix('.srt').name, 'chapters.txt', 'review.json',
                         'loudness.json', 'normalization.json'), assemble)
    report = completed / 'review.json'
    run.finish(report, report)
    print('PREVIEW:', completed / media_name, flush=True)
    print('REPORT:', report, flush=True)


def check(pilot=False):
    doc, labels = load_plan()
    if pilot:
        doc, plan = explanation_pilot(doc)
    else:
        plan = None
    accepted = None if pilot else accepted_block()
    node = node_path(ROOT)
    clocks = []
    marks = None
    for block in doc['chapters']:
        story = chapter_story(doc, block)
        if block['reuse']:
            _, data, cues, _ = accepted[:4]
        else:
            data, cues = synthetic_clock(story, node)
            picture = picture_clock(block, data, cues, compile_pose(data, node), labels)
            if plan:
                marks = explanation_clock(plan, picture)
                picture = dict(picture, explanation=marks)
            subprocess.run([node, '--input-type=module', '--check'],
                           input=landscape_script(film_js(picture, [], story)), encoding='utf8', check=True)
        clocks.append((block, story, None, data, cues, None))
    subprocess.run([node, '--check', str(TREATMENT)], check=True)
    if pilot:
        for module in (EXPLANATION_ART, EXPLANATION_SUPPORT[-1]):
            subprocess.run([node, '--check', str(module)], check=True)
    clock, cues = whole_clock(clocks)
    evidence = dict(explanation_frames=marks) if pilot else dict(reused_docking_frames=accepted[1]['duration_frames'])
    print(json.dumps(dict(clock='synthetic' if pilot else 'synthetic_except_verified_docking', seconds=clock['duration'],
                          shots=len(clock['shots']), chapters=len(clock['chapters']),
                          words=sum(len(cue['words']) for cue in cues), **evidence), indent=2))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    modes = parser.add_mutually_exclusive_group(required=True)
    for mode in ('check', 'prepare', 'render'):
        modes.add_argument('--' + mode, action='store_true')
    modes.add_argument('--_worker', choices=('prepare', 'render'), help=argparse.SUPPRESS)
    parser.add_argument('--explanation-pilot', action='store_true', help='Use only the thrust explanation recovery slice')
    args = parser.parse_args()
    try:
        if args.check:
            check(args.explanation_pilot)
        elif args._worker:
            worker(args._worker == 'prepare', args.explanation_pilot)
        else:
            with exclusive(ROOT / 'cache/v74'):
                check_media_host()
                preflight(ROOT, 'audio' if args.prepare else 'preview')
                worker_args = [sys.executable, '-B', str(Path(__file__).resolve()), '--_worker',
                               'prepare' if args.prepare else 'render']
                if args.explanation_pilot:
                    worker_args.append('--explanation-pilot')
                return guarded_run(worker_args, ROOT)
    except (Deferred, OSError, RuntimeError, ValueError, SafetyStop, subprocess.SubprocessError) as exc:
        print(f'Gemini preview stopped: {exc}', file=sys.stderr)
        return 1
    return 0


if __name__ == '__main__':
    sys.exit(main())
