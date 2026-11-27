"""Build the local Centralia picture preview from a verified narration run."""
import argparse
import json
import math
from pathlib import Path
import shutil
import subprocess
import sys

from documentary_centralia_plan import PLAN, load_story, opening_evidence
from documentary_centralia_proof import CAPTIONS, TREATMENT as OPENING_TREATMENT
from documentary_gemini_preview import accepted_stage, join_waves, mix_chapters, whole_clock
from documentary_prototype import FPS, PREVIEW, ROOT, chapter_story, chapter_text, validate_mux
from landscape_comparison import landscape_script, prepare_landscape_film
from production_queue import Deferred, check_media_host
from release_qc import check_captions
from v4_cache import digest, exclusive, read, save
from v74_contract import norm
from v74_media import canonical, file_entry, preflight
from v74_picture import film_js, node_path
from v75_mux import encode_mux
from v75_qc import POLICY_PATH
from v75_runner import (Run, hashes, join_pictures, picture_code_identity, render_chunk_command,
                        runtime_identity, safe_retry, signatures, verify_picture, wrap_chunk)
from v75_safety import SafetyStop, guarded_run, require_owned_worker
from v76_production import captions_srt, verified


TREATMENT = Path(__file__).with_suffix('.mjs')
SUPPORT = (OPENING_TREATMENT, CAPTIONS)
SIZE = f'{PREVIEW[0]}x{PREVIEW[1]}'


def prepared_clocks(plan, doc):
    path = ROOT / 'cache/v75/runs' / doc['id'] / canonical(doc) / 'centralia-narration/run.json'
    journal = read(path)
    if journal['state'] != 'complete':
        raise ValueError('The current script needs a completed narration preparation')
    report = read(verified(ROOT, journal['manifest']))
    if (report['source'] != file_entry(PLAN, ROOT) or report['clock'] != 'local_narration'
            or not report['within_target'] or report['accepted_opening'] != opening_evidence(plan)):
        raise ValueError('Prepared narration does not bind the current script, duration and opening')
    if [block['id'] for block in report['blocks']] != [block['id'] for block in doc['chapters']]:
        raise ValueError('Prepared narration block order differs from the script')
    clocks, model = [], None
    for block, recorded in zip(doc['chapters'], report['blocks']):
        ident = block['id']
        story = chapter_story(doc, block)
        directory = accepted_stage(journal, 'timeline:' + ident)
        spoken = journal['stages']['voice:' + ident]['inputs']
        if (spoken['text'] != ' '.join(s['text'] for s in story['scenes'])
                or journal['stages']['timeline:' + ident]['inputs']['story'] != story
                or any(file_entry(directory / name, ROOT) != recorded[key]
                       for key, name in (('timeline', 'timeline.json'), ('cues', 'cues.json')))):
            raise ValueError(f'Prepared narration or timeline changed in {ident}')
        if model is not None and model != spoken['model']:
            raise ValueError('Narration model changed between blocks')
        model = spoken['model']
        data, cues, trace = (read(directory / name) for name in ('timeline.json', 'cues.json', 'trace.json'))
        if data['duration_frames'] != recorded['frames']:
            raise ValueError(f'Prepared duration changed in {ident}')
        clocks.append((block, story, directory, data, cues, trace))
    master, cues = whole_clock(clocks)
    if master['duration_frames'] != report['frames'] or master['chapters'] != report['chapters']:
        raise ValueError('Prepared film clock differs from the narration report')
    return clocks, master, cues, model, journal['manifest']


def picture_timeline(block, data, cues):
    visuals, marks, focus_words = {}, None, []
    if [s['id'] for s in data['shots']] != [entry['scene']['id'] for entry in block['scenes']]:
        raise ValueError('Picture shot order differs from prepared narration')
    for entry, shot in zip(block['scenes'], data['shots']):
        word = entry['scene']['hit_word']
        rows = {norm(w): (a, origin) for w, a, _, origin in shot['word_rows']}
        onset, origin = rows[word]
        frame = min(shot['end_frame'] - 1, max(shot['start_frame'], math.ceil(onset * FPS)))
        visuals[shot['id']] = dict(layout=entry['layout'], focus=frame)
        if origin == 'kokoro':
            focus_words.append((word, onset))
        if shot['id'] == 'road_reveal':
            anchors = [rows[w] for w in ('fire', 'centralia', 'road', 'could')]
            if any(source != 'kokoro' for _, source in anchors):
                raise ValueError('Centralia opening camera cues need native narration timing')
            reveal, below, returning, homes = [math.ceil(t * FPS) for t, _ in anchors]
            end = shot['end_frame'] - 1
            keys = [shot['start_frame'], reveal, below, returning, homes, end]
            if shot['start_frame'] != 0 or any(b - a < FPS for a, b in zip(keys, keys[1:])):
                raise ValueError('Centralia opening camera cues leave too little time for one of the moves')
            marks = {'reveal': reveal, 'below': below, 'return': returning, 'homes': homes, 'end': end}
    focus_words = set(focus_words)
    display = []
    for cue in cues:
        words = []
        for word in cue['words']:
            item = dict(text=word['text'])
            if (norm(word['text']), word['a']) in focus_words:
                item['emphasis_frame'] = math.ceil(word['a'] * FPS)
            words.append(item)
        display.append(dict(start_frame=math.ceil(cue['t0'] * FPS), end_frame=math.ceil(cue['t1'] * FPS), words=words))
    return {**data, 'centraliaVisuals': visuals, 'centraliaCues': display, 'centraliaMotion': marks}


def render():
    require_owned_worker()
    plan, doc = load_story()
    clocks, master, cues, model, narration = prepared_clocks(plan, doc)
    source, bench, node = preflight(ROOT, 'preview')
    run = Run(ROOT, doc, 'centralia-local-preview')
    runtime = runtime_identity(bench, node, ROOT, 'preview')
    code = signatures((Path(__file__).name, TREATMENT.name, *(p.name for p in SUPPORT), 'landscape_comparison.py',
                       'documentary_gemini_preview.py', 'v74_audio.py', 'render_v72.py'))
    common = dict(code=code, size=SIZE, runtime=runtime, picture_code=picture_code_identity(),
                  art=hashes(source, ('toon.js', 'chars.js')))
    parts, counts = [], []
    for block, story, _, data, local, _ in clocks:
        picture = picture_timeline(block, data, local)
        identity = canonical(picture)
        for shot in data['shots']:
            start, end = shot['start_frame'], shot['end_frame']

            def build(path):
                film = prepare_landscape_film(source, path / 'film', picture, story, treatments=TREATMENT)
                for module in SUPPORT:
                    shutil.copyfile(module, film / module.name)
                wrap_chunk(film, start, end)
                render_chunk_command([node, bench / 'core/render/video.mjs', film, '--size', SIZE, '--fps', str(FPS),
                                      '--workers', '1', '--out', path / 'picture.mp4'], bench,
                                     path / 'render.stderr.log')

            folder = run.get('picture', 'shot:' + shot['id'], dict(**common, clock=identity, start=start, end=end),
                             ('picture.mp4',), build, lambda p: verify_picture(p / 'picture.mp4', end - start, SIZE),
                             retry=safe_retry)
            parts.append(folder / 'picture.mp4')
            counts.append(end - start)

    mixes = mix_chapters(clocks, run, source, model, code)

    def join(path):
        join_pictures(parts, counts, path / 'picture.mp4', SIZE)
        join_waves(mixes, path / 'mix.wav', master['duration_frames'])

    merged = run.get('join', 'master-join', dict(parts=[digest(p) for p in parts], counts=counts,
                     audio=[digest(p) for p in mixes], code=code, runtime=runtime), ('picture.mp4', 'mix.wav'), join)
    policy = read(POLICY_PATH)
    trace = dict(shots=[shot for row in clocks for shot in row[-1]['shots']])
    srt = captions_srt(cues)
    script = file_entry(PLAN, ROOT)

    def assemble(path):
        media = path / 'centralia_preview.mp4'
        encode_mux(path, media.name, merged / 'picture.mp4', merged / 'mix.wav', policy)
        findings = validate_mux(media, master, trace, PREVIEW, policy)
        subtitles = media.with_suffix('.srt')
        subtitles.write_text(srt, encoding='utf8', newline='\n')
        count = check_captions(subtitles, master['duration_frames'])
        chapters = path / 'chapters.txt'
        chapters.write_text(chapter_text(master), encoding='utf8')
        save(path / 'review.json', dict(media=file_entry(media, ROOT), srt=file_entry(subtitles, ROOT),
             chapters=file_entry(chapters, ROOT), script=script, narration=narration, clock=master,
             visual_captions='burned_in_selective', caption_phrases=count, findings=findings,
             loudness=file_entry(path / 'loudness.json', ROOT), playback='pending'))

    output = run.get('mux', 'local-preview', dict(join=hashes(merged, ('picture.mp4', 'mix.wav')), clock=master,
                     srt=srt, policy=policy, narration=narration, script=script, runtime=runtime,
                     code={**code, **signatures(('v75_mux.py', 'v75_qc.py', 'run_lemo_reference_fixed.py'))}),
                     ('centralia_preview.mp4', 'centralia_preview.srt', 'chapters.txt', 'review.json',
                      'loudness.json', 'normalization.json'), assemble)
    review = output / 'review.json'
    run.finish(review, review)
    print('PREVIEW:', output / 'centralia_preview.mp4', flush=True)
    print('REPORT:', review, flush=True)


def check():
    plan, doc = load_story()
    clocks, master, cues, _, narration = prepared_clocks(plan, doc)
    node = node_path(ROOT)
    opening = None
    for block, story, _, data, local, _ in clocks:
        picture = picture_timeline(block, data, local)
        opening = opening or picture['centraliaMotion']
        subprocess.run([node, '--input-type=module', '--check'],
                       input=landscape_script(film_js(picture, [], story)), encoding='utf8', check=True)
    subprocess.run([node, '--check', str(TREATMENT)], check=True)
    print(json.dumps(dict(seconds=master['duration'], frames=master['duration_frames'], shots=len(master['shots']),
                          captions=len(cues), cached_blocks=len(clocks), opening=opening, narration=narration['sha256']),
                     indent=2))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    modes = parser.add_mutually_exclusive_group(required=True)
    modes.add_argument('--check', action='store_true')
    modes.add_argument('--render', action='store_true')
    modes.add_argument('--_worker', action='store_true', help=argparse.SUPPRESS)
    args = parser.parse_args()
    try:
        if args.check:
            check()
        elif args._worker:
            render()
        else:
            with exclusive(ROOT / 'cache/v74'):
                check_media_host()
                preflight(ROOT, 'preview')
                return guarded_run([sys.executable, '-B', str(Path(__file__).resolve()), '--_worker'], ROOT)
    except (Deferred, OSError, RuntimeError, ValueError, SafetyStop, subprocess.SubprocessError) as exc:
        print(f'Centralia preview stopped: {exc}', file=sys.stderr)
        return 1
    return 0


if __name__ == '__main__':
    sys.exit(main())
