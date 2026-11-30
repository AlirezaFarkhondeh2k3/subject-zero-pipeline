"""Check and render the sourced Centralia rebuild with the guarded local worker."""
import argparse
from math import ceil
from pathlib import Path
import shutil
import subprocess
import sys
from time import perf_counter
from urllib.parse import urlsplit

from documentary_centralia_host import (ART_SETS, ART_TREATMENT, EXPLANATION_ART, EXPLANATION_SUPPORT,
                                       OPENING_SLICE, SOURCE_LEDGER, SUPPORT, opening_explanation, opening_picture)
from documentary_explanation import explanation_clock, validate_explanation
from documentary_gemini_preview import accepted_stage, join_waves, mix_chapters, whole_clock
from documentary_prototype import (FPS, PREVIEW, ROOT, chapter_clocks, chapter_story, chapter_text,
                                   synthetic_clock, validate_mux)
from documentary_toon import (FORMATS as TOON_WINDOWS, PROFILE as TOON_PROFILE, TREATMENT as TOON,
                              load_toon_brief)
from landscape_comparison import CANVAS, prepare_landscape_film
from production_queue import Deferred, check_media_host
from release_qc import check_captions
from v4_cache import digest, exclusive, read, save
from v74_contract import norm, validate
from v74_media import canonical, file_entry, preflight
from v74_picture import node_path
from v75_mux import encode_mux
from v75_qc import POLICY_PATH
from v75_runner import (Run, hashes, join_pictures, picture_code_identity, render_chunk_command,
                        runtime_identity, safe_retry, signatures, verify_picture, voice_identity, wrap_chunk)
from v75_safety import SafetyStop, guarded_run, require_owned_worker
from v76_production import captions_srt, verified

BRIEF = OPENING_SLICE.with_name('centralia_rebuild.json')
TREATMENT = Path(__file__).with_suffix('.mjs')
FIELD_TREATMENT = TREATMENT.with_name('documentary_field_pilots.mjs')
FIELD_STORY = TREATMENT.with_name('documentary_field_story.mjs')
FIELD_ART = TREATMENT.with_name('documentary_field_art.mjs')
TOON_EVIDENCE = TREATMENT.with_name('documentary_toon_evidence.mjs')
TOON_TERRAIN = TREATMENT.with_name('documentary_toon_terrain.mjs')
RECORD_TREATMENT = TREATMENT.with_name('documentary_flannan_records.mjs')
MODULES = (*SUPPORT, ART_SETS, ART_TREATMENT, TREATMENT.with_name('documentary_explanation.mjs'))
DIAGRAMS = {'mine', 'pillar', 'trench', 'fill'}
FIELD_DIAGRAMS = {'west_evidence', 'shore_change'}
FIELD_SETS = {'island', 'lamp', 'landings_map', 'night', 'lake', 'canal', 'dust'}
RECORD_SETS = {'slate', 'lookout'}
FIELD_STORY_PROFILE = 'field-story-v1'
FIELD_WINDOWS = {'field-pilot-v1': (55, 105), 'field-prototype-v1': (120, 180),
                 FIELD_STORY_PROFILE: (35, 105)}
FIELD_STORY_LAYOUTS = {'island', 'lamp', 'night', 'lake', 'canal', 'dust'} | FIELD_DIAGRAMS
FIELD_MOVES = {'boat': {'island'}, 'rocket': {'island'}, 'lantern': {'night'},
               'flow': {'canal'}, 'dust': {'lake', 'dust'}}
SETS = {'pit', 'rim', 'seam', 'street', 'room', 'lot', 'block', 'stoop', 'water',
        'clay', 'move', 'road', 'monitor', 'closed'}
OPENING_HASH = 'redacted_historical_evidence'
# Retain the verified preview keys when adding another output profile. Bump
# this recipe if the browser assembly or interpretation of picture inputs changes.
PICTURE_ASSEMBLY = 'redacted_historical_evidence'


def load_brief(path=BRIEF):
    doc = read(path)
    ledger = read(SOURCE_LEDGER)
    sources = {s['id'] for c in ledger['chapters'] for b in c['blocks'] for s in b['shots']
               if s['evidence'] and all(ref.split(':', 1)[0] in ledger['sources'] for ref in s['evidence'])}
    seen = set()
    opening = read(OPENING_SLICE)
    if (doc['opening_sha256'] != OPENING_HASH or doc['selected_hook'] != opening['selected_hook']
            or doc['title'] != opening['title']):
        raise ValueError('The rebuild needs the exact approved opening and title')
    for part in doc['chapters']:
        validate(chapter_story(doc, part))
        for beat in part['scenes']:
            scene = beat['scene']
            ident, layout = scene['id'], beat['layout']
            if (ident in seen or layout not in SETS | DIAGRAMS or not beat['picture'].strip()
                    or not beat['sources'] or not set(beat['sources']) <= sources):
                raise ValueError(f'{ident}: duplicate shot or incomplete sourced picture direction')
            seen.add(ident)
            if ('explanation' in beat) != (layout in DIAGRAMS):
                raise ValueError(f'{ident}: an explanation plan is required for each causal diagram')
            if 'explanation' in beat:
                validate_explanation(beat['explanation'], scene, beat['sources'])
                if scene['actors'] or 'exit' in beat['explanation']['steps']:
                    raise ValueError(f'{ident}: this diagram holds the result through the cut')
            labels = beat.get('labels', [])
            if len(labels) > 1 or any(not 1 <= len(item['text']) <= 32 for item in labels):
                raise ValueError(f'{ident}: use one readable label at most')
            if 'turn' in beat and (layout not in SETS - {'road', 'closed', 'rim', 'monitor'}
                                   or beat['turn']['set'] not in SETS - {'road', 'closed', 'rim', 'monitor'}):
                raise ValueError(f'{ident}: the cue must switch between existing set plates')
            required = {'rim': 'smoke', 'water': 'water'}.get(layout)
            if required and required not in beat.get('visual_cues', []):
                raise ValueError(f'{ident}: {layout} needs a visible {required} cue')
    return doc


def load_field_brief(path):
    doc = read(path)
    sources = doc.get('sources')
    if (doc.get('profile') not in FIELD_WINDOWS or not isinstance(sources, dict) or not sources
            or any(not isinstance(source, dict) or not isinstance(source.get('url'), str)
                   or urlsplit(source['url']).scheme != 'https' or not urlsplit(source['url']).netloc
                   or not isinstance(source.get('section'), str) or not source['section'].strip()
                   for source in sources.values())):
        raise ValueError('Expected a sourced field documentary brief')
    chapters = doc['chapters']
    if (not 2 <= len(chapters) <= 4 or len({block['id'] for block in chapters}) != len(chapters)
            or any(block['parent'] != block['id'] for block in chapters)):
        raise ValueError('A field pilot needs two to four distinct chapters')
    seen = set()
    directed = doc['profile'] == FIELD_STORY_PROFILE
    if directed and not all(isinstance(doc.get(key), str) and doc[key].strip()
                            for key in ('question', 'payoff')):
        raise ValueError('A field story needs a viewer question and payoff')
    for block in doc['chapters']:
        validate(chapter_story(doc, block))
        if directed and not all(isinstance(block.get(key), str) and block[key].strip()
                                for key in ('question', 'answer')):
            raise ValueError(f"{block['id']}: a field story chapter needs a question and answer")
        for beat in block['scenes']:
            scene, layout = beat['scene'], beat['layout']
            ident = scene['id']
            if (ident in seen or layout not in FIELD_SETS | FIELD_DIAGRAMS | RECORD_SETS or not beat['picture'].strip()
                    or not beat['sources'] or not set(beat['sources']) <= doc['sources'].keys()
                    or beat.get('turn') or beat.get('labels')):
                raise ValueError(f'{ident}: unsupported or unsourced field staging')
            if directed:
                validate_field_direction(beat)
            elif 'direction' in beat:
                raise ValueError(f'{ident}: use the field story profile for structured direction')
            seen.add(ident)
            required = {'slate': 'written', 'lookout': 'see'}.get(layout)
            if required and required not in beat.get('visual_cues', []):
                raise ValueError(f'{ident}: record staging needs a {required} cue')
            if ('explanation' in beat) != (layout in FIELD_DIAGRAMS):
                raise ValueError(f'{ident}: a field diagram requires an explanation contract')
            if 'explanation' in beat:
                if scene['actors']:
                    raise ValueError(f'{ident}: keep the evidence diagram clear of the host')
                validate_explanation(beat['explanation'], scene, beat['sources'])
        if directed and not any('move' in b['direction'] or 'explanation' in b for b in block['scenes']):
            raise ValueError(f"{block['id']}: stage a visible change in each chapter")
    if not doc['chapters'][0]['scenes'][0]['scene']['text'].startswith(doc['selected_hook']):
        raise ValueError('Opening narration must carry the selected hook')
    return doc


def validate_field_direction(beat):
    scene, layout = beat['scene'], beat['layout']
    direction = beat.get('direction')
    if (layout not in FIELD_STORY_LAYOUTS or not isinstance(direction, dict)
            or not {'view', 'purpose'} <= direction.keys() <= {'view', 'purpose', 'move', 'hold'}
            or not isinstance(direction['purpose'], str) or not direction['purpose'].strip()):
        raise ValueError(f"{scene['id']}: expected supported field story direction")
    view = direction['view']
    if (not isinstance(view, list) or len(view) != 3 or any(type(n) not in (int, float) for n in view)
            or not 1 <= view[2] <= 2
            or not 960 / view[2] <= view[0] <= 1920 - 960 / view[2]
            or not 540 / view[2] <= view[1] <= 1080 - 540 / view[2]):
        raise ValueError(f"{scene['id']}: field view must stay inside the illustrated set")
    if 'explanation' in beat:
        if view != [960, 540, 1] or 'move' in direction or 'hold' in direction:
            raise ValueError(f"{scene['id']}: keep the causal diagram on its own fixed clock and framing")
        return
    if 'move' not in direction:
        if not isinstance(direction.get('hold'), str) or not direction['hold'].strip():
            raise ValueError(f"{scene['id']}: describe the deliberate hold or stage a visible move")
        return
    move = direction['move']
    fields = {'kind', 'cue', 'frames', 'from', 'to'}
    if ('hold' in direction or not isinstance(move, dict) or not fields <= move.keys() <= fields | {'via'}
            or not isinstance(move['kind'], str) or layout not in FIELD_MOVES.get(move['kind'], ())
            or not isinstance(move['cue'], str) or not norm(move['cue'])
            or type(move['frames']) is not int or not 12 <= move['frames'] <= 120):
        raise ValueError(f"{scene['id']}: expected a supported, timed motion")
    via = move.get('via', [])
    if not isinstance(via, list) or len(via) > 4 or ('via' in move and move['kind'] != 'flow'):
        raise ValueError(f"{scene['id']}: only water flow can use waypoints")
    route = [move['from'], *via, move['to']]
    if (any(not isinstance(point, list) or len(point) != 2
            or any(type(n) not in (int, float) or not center - half / view[2] <= n <= center + half / view[2]
                   for n, center, half in zip(point, view, (960, 540)))
            for point in route) or move['from'] == move['to']):
        raise ValueError(f"{scene['id']}: motion needs distinct on-screen endpoints")
    if move['kind'] == 'flow' and any(a[0] >= b[0] for a, b in zip(route, route[1:])):
        raise ValueError(f"{scene['id']}: stage the water route left to right")
    if [norm(word) for word in scene['text'].split()].count(norm(move['cue'])) != 1:
        raise ValueError(f"{scene['id']}: motion cue must uniquely identify a spoken word")


def picture_for_shot(beat, shot, data, cues):
    start, end = shot['start_frame'], shot['end_frame']
    labels, turn = beat.get('labels', []), beat.get('turn')
    hit = beat['scene']['hit_word']
    words = [*beat.get('visual_cues', []), *(label['cue'] for label in labels)]
    direction = beat.get('direction')
    move = direction.get('move') if direction else None
    if move:
        words.append(move['cue'])
    if turn:
        words.append(turn['cue'])
    marks, highlight = {}, None
    for word in dict.fromkeys([hit, *words]):
        rows = [(a, origin) for text, a, _, origin in shot['word_rows'] if norm(text) == norm(word)]
        if len(rows) != 1 or rows[0][1] != 'kokoro':
            raise ValueError(f"{shot['id']}: expected one native onset for {word}")
        marks[word] = frame = ceil(rows[0][0] * FPS)
        if not start <= frame < end:
            raise ValueError(f"{shot['id']}: visual cue falls outside its shot")
        if word == hit:
            highlight = (norm(word), rows[0][0])
        if word in words and end - frame < 8:
            raise ValueError(f"{shot['id']}: visual cue needs eight visible frames")
    display = []
    for cue in cues:
        first, last = ceil(cue['t0'] * FPS), ceil(cue['t1'] * FPS)
        if first < end and last > start:
            display.append(dict(start_frame=first, end_frame=last, words=[
                dict(text=w['text'], **({'emphasis_frame': ceil(w['a'] * FPS)}
                     if (norm(w['text']), w['a']) == highlight else {})) for w in cue['words']]))
    result = {**data, 'shots': [dict(shot, index=0)], 'duration_frames': end, 'duration': end / FPS,
              'hostCues': display, 'rebuild': dict(layout=beat['layout'], marks=marks, labels=labels, turn=turn)}
    if direction:
        result['rebuild']['direction'] = {**direction}
    if move:
        first = marks[move['cue']]
        last = first + move['frames']
        if last + 12 > end:
            raise ValueError(f"{shot['id']}: motion needs twelve visible result frames")
        result['rebuild']['direction']['move'] = dict(move, start_frame=first, end_frame=last)
    if 'explanation' in beat:
        result['explanation'] = explanation_clock(beat['explanation'], result)
        if direction and beat['layout'] == 'west_evidence' and end - result['explanation']['result'] < 44:
            raise ValueError(f"{shot['id']}: allow time for the wave and its held result")
    if 'toon' in beat:
        result['rebuild']['toon'] = beat['toon']
    return result


def accepted_opening():
    doc = read(OPENING_SLICE)
    block, = doc['chapters']
    path = (ROOT / 'cache/v75/runs' / doc['id'] / canonical(doc)
            / 'documentary-opening-explanation' / 'run.json')
    journal = read(path)
    if journal['state'] != 'complete':
        raise ValueError('The opening explanation journal is incomplete')
    review = read(verified(ROOT, journal['manifest']))
    if review['media']['sha256'] != OPENING_HASH or review['brief'] != file_entry(OPENING_SLICE, ROOT):
        raise ValueError('The saved opening differs from the approved revision')
    for name in ('media', 'srt'):
        verified(ROOT, review[name])
    clock_dir = accepted_stage(journal, 'timeline:opening')
    data, cues, trace = (read(clock_dir / name) for name in ('timeline.json', 'cues.json', 'trace.json'))
    if data['duration_frames'] != review['frames']:
        raise ValueError('The opening clock does not match the approved media')
    blocks = [(dict(block, parent=block['id']), chapter_story(doc, block), clock_dir, data, cues, trace)]
    pictures = [accepted_stage(journal, 'shot:' + shot['id']) / 'picture.mp4' for shot in data['shots']]
    mix = accepted_stage(journal, 'proof-mix') / 'mix.wav'
    return blocks, pictures, mix, journal['manifest']


def checked_pictures(clocks):
    return [picture_for_shot(beat, shot, data, cues)
            for block, _, _, data, cues, _ in clocks
            for beat, shot in zip(block['scenes'], data['shots'], strict=True)]


def approved_preview(doc, brief, sha256):
    profile = 'toon-preview' if doc.get('profile') == TOON_PROFILE else 'rebuild-full'
    path = ROOT / 'cache/v75/runs' / doc['id'] / canonical(doc) / profile / 'run.json'
    journal = read(path)
    if journal['state'] != 'complete':
        raise ValueError('Complete and review the exact full preview before rendering 1080p')
    reference = journal['manifest']
    report = read(verified(ROOT, reference))
    if report['media']['sha256'] != sha256 or report['brief'] != file_entry(brief, ROOT):
        raise ValueError('The supplied SHA-256 must match the current full preview and brief')
    for name in ('media', 'srt', 'chapters', 'sources'):
        verified(ROOT, report[name])
    return reference


def toon_treatment(picture):
    art = picture['rebuild']
    if art['layout'] == 'terrain':
        return TOON_TERRAIN
    if art['toon'].get('object') in ('camera', 'tickets', 'receipt'):
        return TOON_EVIDENCE
    return TOON


def opening_jobs(opening, reference):
    _, story, _, data, cues, _ = opening[0]
    review = read(verified(ROOT, reference))
    verified(ROOT, review['explanation'])
    doc = read(OPENING_SLICE)
    picture = opening_picture(doc, data, cues)
    marks = explanation_clock(opening_explanation(doc), data)
    if marks != review['explanation_frames'] or picture['hostMarks'] != review['visual_cues']:
        raise ValueError('The full-resolution opening must preserve the exact reviewed cue timing')
    modules = (*SUPPORT, ART_SETS)
    for shot in data['shots']:
        if shot['id'] == marks['shot']:
            yield dict(picture, explanation=marks), shot, story, EXPLANATION_ART, (*modules, *EXPLANATION_SUPPORT)
        else:
            yield picture, shot, story, ART_TREATMENT, modules


def render(doc, chapter, prepare_only, brief=BRIEF, final_sha=None, field=False):
    require_owned_worker()
    toon = doc.get('profile') == TOON_PROFILE
    portrait = toon and doc['format'] == 'short'
    preview_reference = approved_preview(doc, brief, final_sha) if final_sha else None
    media_profile = 'audio' if prepare_only else 'final' if final_sha else 'preview'
    source, bench, node = preflight(ROOT, media_profile)
    canvas = (1080, 1920) if portrait else CANVAS
    dimensions = canvas if final_sha else (540, 960) if portrait else PREVIEW
    size = f'{dimensions[0]}x{dimensions[1]}'
    full = chapter is None and not field and not toon
    opening, parts, opening_mix, opening_manifest = accepted_opening() if full else ([], [], None, None)
    directed = field and doc['profile'] == FIELD_STORY_PROFILE
    if toon:
        profile = 'toon-' + ('clock' if prepare_only else 'final' if final_sha else 'preview')
    elif field:
        field_profile = 'field-story' if directed else (
            'field-prototype' if doc['profile'] == 'field-prototype-v1' else 'field')
        profile = field_profile + ('-clock' if prepare_only else '-preview')
    else:
        profile = ('rebuild-clock' if prepare_only else 'rebuild-full-final' if final_sha else
                   'rebuild-full' if full else 'rebuild-' + chapter)
    run = Run(ROOT, doc, profile)
    model = voice_identity({})
    clocks = chapter_clocks(doc, run, node, model)
    master, cues = whole_clock(opening + clocks)
    pictures = checked_pictures(clocks)
    print(f"NATIVE: {master['duration']:.3f}s, {len(master['shots'])} shots", flush=True)
    if full and not 420 * FPS <= master['duration_frames'] <= 720 * FPS:
        raise ValueError('Full documentary clock must be between 7 and 12 minutes')
    if field:
        low, high = FIELD_WINDOWS[doc['profile']]
        if not low * FPS <= master['duration_frames'] <= high * FPS:
            raise ValueError(f'Field documentary clock must be between {low} and {high} seconds')
    if toon:
        low, high = (20, 120) if chapter else TOON_WINDOWS[doc['format']]
        if not chapter and doc.get('edition') == 'pilot':
            low = 180
        if not low * FPS <= master['duration_frames'] <= high * FPS:
            raise ValueError(f'Sci-Fi Toon {doc["format"]} clock must be between {low} and {high} seconds')
    evidence = dict(brief=file_entry(brief, ROOT), sources=file_entry(brief if field or toon else SOURCE_LEDGER, ROOT),
                    opening=opening_manifest, clock=master, explanations=[p['explanation'] for p in pictures
                    if 'explanation' in p],
                    chapter_clocks=[dict(block=block['id'], timeline=file_entry(path / 'timeline.json', ROOT))
                                    for block, _, path, *_ in clocks])
    if directed or toon:
        evidence['direction'] = []
        for picture, shot in zip(pictures, master['shots'], strict=True):
            local = picture['shots'][0]
            offset = shot['start_frame'] - local['start_frame']
            direction = (dict(picture['rebuild']['direction']) if directed else
                         dict(layout=picture['rebuild']['layout'], **picture['rebuild']['toon']))
            if 'move' in direction:
                move = direction['move']
                direction['move'] = dict(move, start_frame=move['start_frame'] + offset,
                                         end_frame=move['end_frame'] + offset)
            evidence['direction'].append(dict(direction, shot=shot['id']))
    if toon:
        evidence.update(style=TOON_PROFILE, format=doc['format'])
    if prepare_only:
        folder = run.get('timeline', 'clock-report', evidence, ('clock.json',),
                         lambda path: save(path / 'clock.json', evidence))
        run.finish(folder / 'clock.json', folder / 'clock.json')
        print('REPORT:', folder / 'clock.json', flush=True)
        return
    if preview_reference:
        evidence['reviewed_preview'] = preview_reference
    runtime = runtime_identity(bench, node, ROOT, media_profile)
    common = dict(size=size, runtime=runtime,
                  picture_code=picture_code_identity(), art=hashes(source, ('toon.js', 'chars.js')))
    treatment = FIELD_TREATMENT if field else TREATMENT
    modules = (*SUPPORT, TREATMENT.with_name('documentary_explanation.mjs')) if field else MODULES
    if directed:
        treatment = FIELD_STORY
        modules = (*modules, FIELD_ART)
    if toon:
        treatment = TOON
        modules = (*SUPPORT, FIELD_ART, TREATMENT.with_name('documentary_explanation.mjs'))
    jobs = [(picture, picture['shots'][0], {},
             RECORD_TREATMENT if field and picture['rebuild']['layout'] in RECORD_SETS else treatment, modules)
            for picture in pictures]
    if toon:
        jobs = [(picture, shot, story, toon_treatment(picture), modules)
                for picture, shot, story, treatment, modules in jobs]
    if final_sha and not toon:
        jobs = [*opening_jobs(opening, opening_manifest), *jobs]
        parts = []
    for picture, shot, story, treatment, modules in jobs:
        start, end = shot['start_frame'], shot['end_frame']
        picture_code = {Path(__file__).name: PICTURE_ASSEMBLY, **signatures(
            (treatment.name, *(p.name for p in modules), 'landscape_comparison.py'))}

        def build(path):
            film = prepare_landscape_film(source, path / 'film', picture, story, size=dimensions,
                                          treatments=treatment, actor_layer=True, canvas_size=canvas)
            main = film / 'main.js'
            script = main.read_text(encoding='utf8')
            initial_draw = 'kinoCaption(t);};window.render(0);'
            if script.count(initial_draw) != 1:
                raise ValueError('The base renderer must initialize at the first frame in the shot clock')
            main.write_text(script.replace(initial_draw, f'kinoCaption(t);}};window.render({start}/24);'),
                            encoding='utf8')
            for module in modules:
                shutil.copyfile(module, film / module.name)
            wrap_chunk(film, start, end)
            render_chunk_command([node, bench / 'core/render/video.mjs', film, '--size', size,
                                  '--fps', str(FPS), '--workers', '1', '--out', path / 'picture.mp4'],
                                 bench, path / 'render.stderr.log')

        label = 'shot:' + shot['id']
        started = perf_counter()
        inputs = dict(common, code=picture_code, input=canonical(picture))
        if final_sha:
            inputs.update(start=start, end=end)
        folder = run.get('picture', label, inputs, ('picture.mp4',),
                         build, lambda path: verify_picture(path / 'picture.mp4', end - start, size),
                         retry=safe_retry)
        run.j['stages'][label]['wall_seconds'] = round(perf_counter() - started, 2)
        run.flush()
        parts.append(folder / 'picture.mp4')

    mixes = ([opening_mix] if full else []) + mix_chapters(
        clocks, run, source, model, signatures(('v74_audio.py', 'render_v72.py', 'documentary_gemini_preview.py')))
    counts = [s['end_frame'] - s['start_frame'] for s in master['shots']]
    trace = dict(shots=[shot for row in opening + clocks for shot in row[-1]['shots']])
    srt, chapter_marks, policy = captions_srt(cues), chapter_text(master), read(POLICY_PATH)
    media_name = (f"{doc['id']}_{'final' if final_sha else 'preview'}.mp4" if field or toon else
                  f'centralia_{chapter or "rebuild"}_{"final" if final_sha else "preview"}.mp4')

    def assemble(path):
        joined, mix, media = (path / name for name in ('picture.mp4', 'mix.wav', media_name))
        join_pictures(parts, counts, joined, size)
        join_waves(mixes, mix, master['duration_frames'])
        encode_mux(path, media.name, joined, mix, policy)
        findings = validate_mux(media, master, trace, dimensions, policy)
        joined.unlink()
        mix.unlink()
        subtitles = media.with_suffix('.srt')
        subtitles.write_text(srt, encoding='utf8', newline='\n')
        chapters = path / 'chapters.txt'
        chapters.write_text(chapter_marks, encoding='utf8', newline='\n')
        save(path / 'review.json', dict(**evidence, media=file_entry(media, ROOT),
             srt=file_entry(subtitles, ROOT), chapters=file_entry(chapters, ROOT),
             caption_phrases=check_captions(subtitles, master['duration_frames']), findings=findings,
             loudness=file_entry(path / 'loudness.json', ROOT), playback='pending'))

    output = run.get('mux', 'rebuild-media', dict(evidence=evidence, audio=[digest(p) for p in mixes],
                     parts=[digest(p) for p in parts], srt=srt, policy=policy, trace=canonical(trace),
                     media=media_name, code=signatures((Path(__file__).name, 'v75_mux.py', 'v75_qc.py',
                         'documentary_prototype.py', 'run_lemo_reference_fixed.py'))),
                     (media_name, Path(media_name).with_suffix('.srt').name, 'chapters.txt',
                      'review.json', 'loudness.json', 'normalization.json'), assemble)
    report = output / 'review.json'
    run.finish(report, report)
    print('FINAL:' if final_sha else 'PREVIEW:', output / media_name,
          '\nREPORT:', report, '\nRUN:', run.path, flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    for flag in ('check', 'prepare', 'render', '_worker'):
        mode.add_argument('--' + flag, action='store_true')
    mode.add_argument('--final', metavar='PREVIEW_SHA256', help='Render 1080p from the reviewed full preview')
    parser.add_argument('--brief', type=Path, default=BRIEF)
    parser.add_argument('--field-pilot', action='store_true', help='Use the sourced field documentary treatment')
    parser.add_argument('--toon', action='store_true', help='Use the shared Sci-Fi Toon production profile')
    parser.add_argument('--chapter')
    parser.add_argument('--_prepare-only', action='store_true', help=argparse.SUPPRESS)
    parser.add_argument('--_final-sha', help=argparse.SUPPRESS)
    args = parser.parse_args()
    try:
        args.brief = args.brief.resolve()
        if args.field_pilot and args.toon:
            raise ValueError('Select one factual production profile')
        loader = load_toon_brief if args.toon else load_field_brief if args.field_pilot else load_brief
        doc = loader(args.brief)
        if args.field_pilot and (args.chapter or args.final or args._final_sha):
            raise ValueError('Field documentaries run as bounded previews')
        if args.chapter and (args.final or args._final_sha):
            raise ValueError('Full-resolution rendering requires the complete documentary')
        if args.chapter:
            blocks = [c for c in doc['chapters'] if c['parent'] == args.chapter]
            if not blocks:
                raise ValueError(f'Unknown rebuild chapter: {args.chapter}')
            doc = dict(doc, chapters=blocks)
        if args.check:
            node = node_path(ROOT)
            clocks = [] if args.chapter or args.field_pilot or args.toon else accepted_opening()[0]
            for block in doc['chapters']:
                story = chapter_story(doc, block)
                data, cues = synthetic_clock(story, node)
                checked_pictures([(block, story, None, data, cues, None)])
                clocks.append((block, story, None, data, cues, None))
            master, _ = whole_clock(clocks)
            treatments = ((TOON, TOON_EVIDENCE, TOON_TERRAIN) if args.toon else (FIELD_STORY, FIELD_ART) if doc.get('profile') == FIELD_STORY_PROFILE else
                          (FIELD_TREATMENT, RECORD_TREATMENT) if args.field_pilot else (TREATMENT,))
            for treatment in treatments:
                subprocess.run([node, '--check', treatment], check=True)
            clock = 'synthetic' if args.field_pilot or args.chapter or args.toon else 'mixed saved/synthetic'
            print(f"CHECKED: {len(master['shots'])} shots, {clock} clock {master['duration']:.2f}s")
        elif args._worker:
            render(doc, args.chapter, args._prepare_only, args.brief, args._final_sha, args.field_pilot)
        else:
            if args.final:
                approved_preview(doc, args.brief, args.final)
            with exclusive(ROOT / 'cache/v74'):
                check_media_host()
                preflight(ROOT, 'audio' if args.prepare else 'final' if args.final else 'preview')
                command = [sys.executable, '-B', str(Path(__file__).resolve()), '--_worker',
                           '--brief', str(args.brief)]
                if args.chapter:
                    command.extend(('--chapter', args.chapter))
                if args.field_pilot:
                    command.append('--field-pilot')
                if args.toon:
                    command.append('--toon')
                if args.prepare:
                    command.append('--_prepare-only')
                if args.final:
                    command.extend(('--_final-sha', args.final))
                return guarded_run(command, ROOT)
    except (Deferred, KeyError, OSError, RuntimeError, ValueError, SafetyStop, subprocess.SubprocessError) as exc:
        print(f'Centralia rebuild stopped: {exc}', file=sys.stderr)
        return 1
    return 0


if __name__ == '__main__':
    sys.exit(main())
