"""Validate the Centralia shot plan or prepare its narration clock locally."""
import argparse
import json
from pathlib import Path
import subprocess
import sys

from documentary_centralia_proof import BRIEF as OPENING
from documentary_prototype import FPS, ROOT, chapter_clocks, chapter_story, synthetic_clock
from documentary_gemini_preview import whole_clock
from production_queue import Deferred, check_media_host
from v4_cache import exclusive, read, save
from v74_contract import norm, validate
from v74_media import canonical, file_entry, preflight
from v74_picture import node_path
from v75_runner import Run, voice_identity
from v75_safety import SafetyStop, guarded_run, require_owned_worker
from v76_production import verified


PLAN = ROOT / 'stories/documentary/centralia_documentary.json'
LAYOUTS = {'road', 'cutaway', 'street', 'record', 'terrain', 'worksite'}


def load_story():
    plan = read(PLAN)
    opening = read(OPENING)
    if [c['id'] for c in plan['chapters']] != [d['id'] for d in opening['direction']]:
        raise ValueError('Centralia chapters differ from their approved direction')
    doc = dict(id=plan['id'], title=plan['title'], chapters=[])
    shot_ids = set()
    for chapter in plan['chapters']:
        for unit in chapter['blocks']:
            scenes = []
            for shot in unit['shots']:
                ident = shot['id']
                if (ident in shot_ids or shot['layout'] not in LAYOUTS or not shot['picture'] or not shot['evidence']
                        or any(ref.split(':', 1)[0] not in plan['sources'] for ref in shot['evidence'])):
                    raise ValueError(f'Centralia shot has incomplete direction or source evidence: {ident}')
                shot_ids.add(ident)
                words = [norm(word) for word in shot['text'].split()]
                hit = norm(shot['focus'])
                if words.count(hit) != 1:
                    raise ValueError(f'Caption focus is not unique in {ident}: {hit}')
                action = next(word for word in words[:words.index(hit) + 1] if word and words.count(word) == 1)
                scene = dict(id=ident, text=shot['text'], action_word=action, hit_word=hit, environment='city',
                             detail='sparse', camera={'mode': 'static', 'from': [540, 925, 1]}, actors=[], objects=[])
                scenes.append(dict(scene=scene, layout=shot['layout']))
            doc['chapters'].append(dict(id=unit['id'], parent=chapter['id'], title=chapter['title'], scenes=scenes))
    for block in doc['chapters']:
        validate(chapter_story(doc, block))
    if doc['chapters'][0]['scenes'][0]['scene']['text'] != opening['opening']:
        raise ValueError('Documentary opening differs from the accepted proof narration')
    if any(not short['shots'] or not set(short['shots']) <= shot_ids for short in plan['short_candidates']):
        raise ValueError('A Short points to an unknown parent shot')
    return plan, doc


def opening_evidence(plan):
    paths = (ROOT / 'cache/v75/runs/centralia_road_proof').glob('*/centralia-cinematic-preview/run.json')
    for path in paths:
        journal = read(path)
        if journal['state'] != 'complete':
            continue
        report = read(verified(ROOT, journal['manifest']))
        if report['media']['sha256'] == plan['accepted_picture_sha256']:
            for name in ('media', 'brief', 'srt'):
                verified(ROOT, report[name])
            return journal['manifest']
    raise ValueError('Accepted Centralia opening proof was not found')


def describe(plan, clocks, timing):
    master, cues = whole_clock(clocks)
    return dict(source=file_entry(PLAN, ROOT), clock=timing, accepted_opening=opening_evidence(plan),
                duration_seconds=master['duration'], frames=master['duration_frames'], chapters=master['chapters'],
                shots=len(master['shots']), words=sum(len(c['words']) for c in cues),
                native_words=sum(w['native'] for c in cues for w in c['words']) if timing == 'local_narration' else None)


def prepare():
    require_owned_worker()
    plan, doc = load_story()
    opening_evidence(plan)
    _, _, node = preflight(ROOT, 'audio')
    run = Run(ROOT, doc, 'centralia-narration')
    clocks = chapter_clocks(doc, run, node, voice_identity({}))
    result = describe(plan, clocks, 'local_narration')
    result['within_target'] = 7 * 60 * FPS <= result['frames'] <= 12 * 60 * FPS
    result['blocks'] = [dict(id=block['id'], frames=clock['duration_frames'],
                             timeline=file_entry(directory / 'timeline.json', ROOT),
                             cues=file_entry(directory / 'cues.json', ROOT))
                        for block, _, directory, clock, _, _ in clocks]
    code = file_entry(Path(__file__), ROOT)['sha256']
    directory = run.get('timeline', 'narration-report', dict(result=result, code=code, production=canonical(doc)),
                        ('narration.json',), lambda p: save(p / 'narration.json', result))
    run.finish(directory / 'narration.json', directory / 'narration.json')
    print(f"MEASURED: {result['duration_seconds']:.2f}s; REPORT: {directory / 'narration.json'}", flush=True)
    if not result['within_target']:
        print('Narration is outside the planned 7–12-minute range. Cached stages and the report are available.',
              file=sys.stderr)
        return 2
    return 0


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument('--check', action='store_true')
    mode.add_argument('--prepare', action='store_true')
    mode.add_argument('--_worker', action='store_true', help=argparse.SUPPRESS)
    args = parser.parse_args()
    try:
        if args.check:
            plan, doc = load_story()
            node = node_path(ROOT)
            clocks = []
            for block in doc['chapters']:
                story = chapter_story(doc, block)
                data, cues = synthetic_clock(story, node)
                clocks.append((block, story, None, data, cues, None))
            print(json.dumps(describe(plan, clocks, 'synthetic'), indent=2))
        elif args._worker:
            return prepare()
        else:
            with exclusive(ROOT / 'cache/v74'):
                check_media_host()
                preflight(ROOT, 'audio')
                return guarded_run([sys.executable, '-B', str(Path(__file__).resolve()), '--_worker'], ROOT)
    except (Deferred, OSError, RuntimeError, ValueError, SafetyStop, subprocess.SubprocessError) as exc:
        print(f'Centralia preparation stopped: {exc}', file=sys.stderr)
        return 1
    return 0


if __name__ == '__main__':
    sys.exit(main())
