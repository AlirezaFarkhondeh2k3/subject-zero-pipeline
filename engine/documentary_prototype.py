"""Guarded local documentary prototype. Check and approvals never generate media."""
import argparse
from copy import deepcopy
from fractions import Fraction
import json
import math
from pathlib import Path
import shutil
import subprocess
import sys

from landscape_comparison import ROOT, CANVAS, PREVIEW, prepare_landscape_film
from production_queue import Deferred, check_media_host
from render_v74 import FPS, SR, compile_timeline
from v4_cache import digest, exclusive, read, save
from v74_contract import load, validate
from v74_media import canonical, command, file_entry, preflight
from v74_picture import compile_pose, node_path
from v75_mux import encode_mux
from v75_qc import POLICY_PATH, probe, scan_gray
from v75_runner import (
    Run, hashes, join_pictures, picture_code_identity, render_chunk_command,
    runtime_identity, safe_retry, signatures, verify_picture, voice_identity, wrap_chunk,
)
from v75_safety import SafetyStop, guarded_run, require_owned_worker
from v76_production import captions_srt, immutable, immutable_text, verified

BRIEF = ROOT / 'stories/documentary/apollo12_lightning.json'
SHORT = BRIEF.with_name('apollo12_lightning_short.brief.json')
TREATMENTS = Path(__file__).with_suffix('.mjs')
KINDS = {'rocket', 'clock', 'split', 'toon', 'path', 'crt', 'orbit'}
CLOCK_FILES = ('timeline.json', 'cues.json', 'trace.json', 'voice.npy')
AUDIO_FILES = ('mix.wav', 'narration.wav', 'score.wav', 'ambience.wav', 'foley.wav', 'sfx_events.json')


def plan():
    doc = load(BRIEF)
    if doc['schema'] != 1 or len(doc['chapters']) != 3:
        raise ValueError('Expected a chaptered prototype brief')
    seen = set()
    for chapter in doc['chapters']:
        validate(chapter_story(doc, chapter))
        for entry in chapter['scenes']:
            sid = entry['scene']['id']
            v = entry['visual']
            if (sid in seen or entry['scene'].get('events') or v['kind'] not in KINDS
                    or set(v) != {'kind', 'heading', 'label', 'before', 'after'}
                    or not entry['sources'] or set(entry['sources']) - doc['sources'].keys()):
                raise ValueError(f'Unsupported prototype direction or source mapping for {sid}')
            seen.add(sid)
    if len({c['id'] for c in doc['chapters']}) != len(doc['chapters']) or not (
            doc['short_spans'] and set(doc['short_spans']) <= seen):
        raise ValueError('Invalid chapter identity or Short source spans')
    return doc


def chapter_story(doc, chapter):
    return dict(schema=2, id=doc['id'] + '_' + chapter['id'], title=chapter['title'],
                scenes=[x['scene'] for x in chapter['scenes']])


def master_clock(chapters):
    """Keep chapter picture clocks local and put audio/captions on one frame clock."""
    frames = 0
    shots, cues, chapter_marks = [], [], []
    for chapter, data, local_cues in chapters:
        chapter_marks.append(dict(id=chapter['id'], title=chapter['title'], start_frame=frames))
        origin = frames / FPS
        for s in data['shots']:
            shots.append(dict(id=s['id'], environment=s['environment'], sound=s.get('sound', 'none'),
                              tension=s.get('tension', .5), events=[],
                              start=s['start'] + origin, end=s['end'] + origin,
                              action=s['action'] + origin, hit=s['hit'] + origin,
                              start_frame=s['start_frame'] + frames, end_frame=s['end_frame'] + frames))
        for cue in local_cues:
            c = deepcopy(cue)
            c['t0'] += origin
            c['t1'] += origin
            for word in c['words']:
                word['a'] += origin
                word['b'] += origin
            cues.append(c)
        frames += data['duration_frames']
    return dict(duration=frames / FPS, duration_frames=frames, shots=shots,
                chapters=chapter_marks), cues


def require_duration(data):
    if not 120 * FPS <= data['duration_frames'] <= 180 * FPS:
        raise ValueError(f"Prototype duration {data['duration']:.2f}s is outside 120–180s")


def chapter_text(master):
    starts = [mark['start_frame'] for mark in master['chapters']] + [master['duration_frames']]
    if starts[0] != 0 or any(end - start < 10 * FPS for start, end in zip(starts, starts[1:])):
        raise ValueError('Chapter markers need a zero start and at least ten seconds per chapter')
    lines = []
    for mark in master['chapters']:
        minutes, seconds = divmod(mark['start_frame'] // FPS, 60)
        lines.append(f"{minutes:02d}:{seconds:02d} {mark['title']}")
    return '\n'.join(lines) + '\n'


def synthetic_clock(story, node):
    import numpy as np

    words = ' '.join(s['text'] for s in story['scenes']).split()
    # Synthetic clock only. The existing compiler expects native-style rows.
    rows = [[word, .12 + i * .33, .40 + i * .33, 'kokoro'] for i, word in enumerate(words)]
    voice = np.zeros(math.ceil((rows[-1][2] + .30) * SR), dtype=np.float32)
    data, cues, _, _ = compile_timeline(story, voice, rows)
    compile_pose(data, node)
    return data, cues


def inspect(doc):
    from v76_creative import compile_brief

    node = node_path(ROOT)
    checked = []
    for chapter in doc['chapters']:
        data, cues = synthetic_clock(chapter_story(doc, chapter), node)
        checked.append((chapter, data, cues))
    master, _ = master_clock(checked)
    require_duration(master)
    chapter_text(master)
    short = load(SHORT)
    short_story, _, _ = compile_brief(short)
    short_clock, _ = synthetic_clock(short_story, node)
    if not 30 * FPS <= short_clock['duration_frames'] <= 60 * FPS:
        raise ValueError('Synthetic Short clock is outside the V7.6 duration range')
    subprocess.run([node, '--check', str(TREATMENTS)], check=True)
    print(json.dumps(dict(brief_sha256=canonical(doc), short_sha256=canonical(short),
                          synthetic_seconds=master['duration'], short_synthetic_seconds=short_clock['duration'],
                          chapters=master['chapters'],
                          scenes=len(master['shots'])), indent=2))


def candidate_dir(doc):
    return ROOT / 'output/documentary' / doc['id'] / canonical(doc)


def implementation(doc=None):
    code = dict(script=digest(Path(__file__)), styles=digest(TREATMENTS),
                landscape=signatures(('landscape_comparison.py',)), picture=picture_code_identity())
    if doc and 'cinematic_revision' in doc:
        code['cinematic'] = signatures(('documentary_cinematic_final.py',
                                        'documentary_cinematic_sample.py',
                                        'documentary_cinematic_sample.mjs'))
    return code


def verified_candidate(doc, profile):
    pointer = read(candidate_dir(doc) / (profile + '.json'))
    path = verified(ROOT, pointer)
    m = read(path)
    if m['brief_sha256'] != canonical(doc) or m['profile'] != profile:
        raise ValueError('Candidate identity changed')
    for record in m['artifacts'].values():
        verified(ROOT, record)
    return pointer, m


def require_approval(doc, profile):
    directory = candidate_dir(doc)
    if read(directory / 'story.approved.json') != dict(brief_sha256=canonical(doc)):
        raise ValueError('Exact documentary story approval is required')
    if profile == 'final':
        pointer, preview = verified_candidate(doc, 'preview')
        if (read(directory / 'preview.approved.json') != pointer
                or preview['implementation'] != implementation(doc)):
            raise ValueError('Approve the current exact preview from this implementation before final')


def chapter_clocks(doc, run, node, model):
    import numpy as np
    from render_v72 import speech

    outputs = []
    clock_code = signatures(('render_v74.py', 'render_v72.py', 'v74_contract.py', 'v74_catalog.json',
                             'v74_pose.mjs', 'v74_picture.py', 'render_snow_globe_v62.py', 'v4_captions.py'))
    node_version = command([node, '--version'], ROOT, timeout=30, capture=True).strip()
    for chapter in doc['chapters']:
        story = chapter_story(doc, chapter)
        def speak(path):
            voice, rows, _ = speech(story, path)
            np.save(path / 'raw.npy', voice, allow_pickle=False)
            save(path / 'rows.json', rows)
        raw = run.get('voice', 'voice:' + chapter['id'],
                      dict(text=' '.join(s['text'] for s in story['scenes']), voice='am_michael',
                           speed=1.0, model=model, code={k: clock_code[k] for k in
                               ('render_v72.py', 'v4_captions.py', 'render_snow_globe_v62.py')},
                           format='documentary-raw-v1'), ('raw.npy', 'rows.json'), speak)

        def compile_clock(path):
            data, cues, voice, _ = compile_timeline(story, np.load(raw / 'raw.npy', allow_pickle=False),
                                                    read(raw / 'rows.json'))
            trace = compile_pose(data, node)
            for name, value in zip(CLOCK_FILES, (data, cues, trace)):
                save(path / name, value)
            np.save(path / 'voice.npy', voice, allow_pickle=False)
        dest = run.get('timeline', 'timeline:' + chapter['id'],
                       dict(story=story, voice=hashes(raw, ('raw.npy', 'rows.json')),
                            code=clock_code, node=node_version, format='documentary-clock-v1'),
                       CLOCK_FILES, compile_clock)
        outputs.append((chapter, story, dest, *(read(dest / name) for name in CLOCK_FILES[:3])))
    return outputs


def validate_mux(media, master, trace, size, policy):
    streams = probe(media, '-show_streams')['streams']
    a, v = ([s for s in streams if s['codec_type'] == ty] for ty in ('audio', 'video'))
    target = master['duration']
    if (len(streams) != 2 or len(a) != 1 or len(v) != 1 or a[0]['codec_name'] != 'aac'
            or int(a[0]['sample_rate']) != SR or a[0]['channels'] != 2
            or v[0]['codec_name'] != 'h264' or v[0]['pix_fmt'] != 'yuv420p'
            or (v[0]['width'], v[0]['height']) != size or Fraction(v[0]['avg_frame_rate']) != FPS
            or v[0].get('nb_frames') != str(master['duration_frames'])
            or any(abs(float(s['duration']) - target) > policy['av_tolerance_s'] for s in [*a, *v])
            or abs(float(a[0]['duration']) - float(v[0]['duration'])) > policy['av_tolerance_s']):
        raise ValueError('Documentary mux stream profile or A/V duration mismatch')
    command(['ffmpeg', '-nostdin', '-v', 'error', '-xerror', '-threads', '1',
             '-i', media, '-f', 'null', '-'], media.parent)
    findings = scan_gray(media, [f for shot in trace['shots'] for f in shot['frames']], policy)
    if any(f['status'] == 'fail' and f['severity'] != 'warning' for f in findings):
        raise ValueError('Documentary picture QC failed: ' + json.dumps(findings))
    return findings


def worker(doc, profile):
    import numpy as np
    from v74_audio import mix_audio

    require_owned_worker()
    require_approval(doc, profile)
    source, bench, node = preflight(ROOT, profile)
    size = PREVIEW if profile == 'preview' else CANVAS
    dimensions = f'{size[0]}x{size[1]}'
    impl = implementation(doc)
    rt = runtime_identity(bench, node, ROOT, profile)
    run = Run(ROOT, doc, 'documentary-' + profile)
    revision = None
    if 'cinematic_revision' in doc:
        from documentary_cinematic_final import CinematicRevision
        revision = CinematicRevision(doc)
        clocks = revision.clocks()
        proof_plan = revision.proof_plan(node)
    else:
        model = voice_identity({})
        clocks = chapter_clocks(doc, run, node, model)
    master, cues = master_clock((ch, data, local_cues) for ch, _, _, data, local_cues, _ in clocks)
    require_duration(master)
    # Prototype scenes use scene-level Foley. Pose frames still drive picture QC.
    trace = dict(shots=[t for _, _, _, _, _, tr in clocks for t in tr['shots']])
    audio_trace = dict(shots=[dict(id=t['id'], contacts=[]) for t in trace['shots']])
    def mix(path):
        voice = np.concatenate([np.load(clock / 'voice.npy', allow_pickle=False)
                                for _, _, clock, *_ in clocks])
        mix_audio(source, path, master, voice, audio_trace)
    if revision:
        if master != revision.manifest['clock']:
            raise ValueError('Cinematic picture edit must retain the exact parent clock')
        stems = revision.stage('master-mix')
        _, _, _, proof_start, proof_end, proof_takes = proof_plan
        takes = {s['id']: s for s in proof_takes}
        trace['shots'] = [takes.get(s['id'], s) for s in trace['shots']]
    else:
        stems = run.get('mix', 'master-mix', dict(master=master,
                    clock=[digest(clock / 'voice.npy') for _, _, clock, *_ in clocks],
                    code=signatures(('v74_audio.py', 'render_v72.py')),
                    recipe_source=[digest(source / 'music/score.py'),
                                   digest(source.parents[2] / 'core/audio/sfx.py')],
                    dependencies=model['packages'], format='documentary-mix-v1'),
                    AUDIO_FILES, mix)
    pictures, counts = [], []
    art = hashes(source, ('toon.js', 'chars.js'))
    for chapter, story, _, data, _, _ in clocks:
        visual = {entry['scene']['id']: entry['visual'] for entry in chapter['scenes']}
        data = {**data, 'documentaryVisuals': visual}
        for shot in data['shots']:
            if revision and shot['id'] in takes:
                if shot['id'] == proof_takes[0]['id']:
                    pictures.append(revision.replacement(run, profile, source, bench, node, size,
                                                         rt, art, proof_plan))
                    counts.append(proof_end - proof_start)
                continue
            start, end = shot['start_frame'], shot['end_frame']
            count = end - start
            if revision and profile == 'preview':
                pictures.append(revision.preview_part(shot['id']))
                counts.append(count)
                continue
            def build(path):
                film = prepare_landscape_film(source, path / 'film', data, story,
                                              size=size, treatments=TREATMENTS)
                wrap_chunk(film, start, end)
                render_chunk_command([node, bench / 'core/render/video.mjs', film, '--size', dimensions,
                                      '--fps', str(FPS), '--workers', '1', '--out', path / 'picture.mp4'],
                                     bench, path / 'renderer.stderr.log')
            part = run.get('picture', 'picture:' + shot['id'],
                           dict(chapter=canonical(data), shot=shot['id'], size=dimensions,
                                implementation=impl, runtime=rt, art=art),
                           ('picture.mp4',), build,
                           lambda p: verify_picture(p / 'picture.mp4', count, dimensions), retry=safe_retry)
            pictures.append(part / 'picture.mp4')
            counts.append(count)
    joined = run.get('join', 'master-picture',
                     dict(parts=[digest(p) for p in pictures], counts=counts, size=dimensions, runtime=rt),
                     ('picture.mp4',), lambda p: join_pictures(pictures, counts, p / 'picture.mp4', dimensions))
    policy = read(POLICY_PATH)
    def mux(path):
        encode_mux(path, 'documentary.mp4', joined / 'picture.mp4', stems / 'mix.wav', policy)
        findings = validate_mux(path / 'documentary.mp4', master, trace, size, policy)
        save(path / 'qc.json', dict(findings=findings, owner_playback='required'))
    media = run.get('mux', 'master-mux',
                    dict(picture=digest(joined / 'picture.mp4'), mix=digest(stems / 'mix.wav'), size=dimensions,
                         clock=canonical(master), trace=canonical(trace), implementation=impl, runtime=rt,
                         code=signatures(('v75_mux.py', 'v75_qc.py', 'v75_qc_policy.json',
                                          'run_lemo_reference_fixed.py'))),
                    ('documentary.mp4', 'loudness.json', 'normalization.json', 'qc.json'), mux)
    srt = captions_srt(cues)
    chapters = chapter_text(master)
    directory = candidate_dir(doc) / profile / canonical(dict(media=hashes(media, ('documentary.mp4', 'qc.json')),
                                                              implementation=impl, clock=master, srt=srt,
                                                              chapters=chapters))
    directory.mkdir(parents=True, exist_ok=True)
    dest = directory / 'documentary.mp4'
    if dest.is_file() and digest(dest) != digest(media / 'documentary.mp4'):
        raise ValueError('Existing documentary candidate bytes differ from the verified cache')
    if not dest.exists():
        temporary = dest.with_suffix('.tmp')
        shutil.copyfile(media / 'documentary.mp4', temporary)
        temporary.replace(dest)
    captions = directory / 'documentary.srt'
    immutable_text(captions, srt)
    chapter_file = directory / 'chapters.txt'
    immutable_text(chapter_file, chapters)
    manifest = directory / 'manifest.json'
    provenance = {'cinematic_revision': doc['cinematic_revision']} if revision else {}
    immutable(manifest, dict(brief_sha256=canonical(doc), profile=profile, implementation=impl,
                             clock=master, artifacts=dict(media=file_entry(dest, ROOT),
                             captions=file_entry(captions, ROOT), chapters=file_entry(chapter_file, ROOT),
                             qc=file_entry(media / 'qc.json', ROOT),
                             loudness=file_entry(media / 'loudness.json', ROOT)), **provenance))
    save(candidate_dir(doc) / (profile + '.json'), file_entry(manifest, ROOT))
    run.finish(manifest, media / 'qc.json')
    print('CANDIDATE:', dest, digest(dest), flush=True)
    print('MANIFEST:', manifest, flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--cinematic', action='store_true', help='Use the reviewed Apollo 12 cinematic revision')
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument('--check', action='store_true')
    mode.add_argument('--approve-story', metavar='BRIEF_SHA256')
    mode.add_argument('--approve-preview', metavar='MEDIA_SHA256')
    mode.add_argument('--bind-short', metavar='FINAL_MEDIA_SHA256')
    mode.add_argument('--render', choices=('preview', 'final'))
    mode.add_argument('--_worker', choices=('preview', 'final'), help=argparse.SUPPRESS)
    args = parser.parse_args()
    try:
        doc = plan()
        if args.cinematic:
            from documentary_cinematic_final import CinematicRevision, revision_brief
            doc = revision_brief(doc)
        directory = candidate_dir(doc)
        if args.check:
            if args.cinematic:
                CinematicRevision(doc).check(node_path(ROOT))
            else:
                inspect(doc)
        elif args.approve_story:
            if args.approve_story != canonical(doc):
                raise ValueError('Documentary brief checksum does not match')
            immutable(directory / 'story.approved.json', dict(brief_sha256=canonical(doc)))
        elif args.approve_preview or args.bind_short:
            profile = 'preview' if args.approve_preview else 'final'
            pointer, manifest = verified_candidate(doc, profile)
            if manifest['artifacts']['media']['sha256'] != (args.approve_preview or args.bind_short):
                raise ValueError('Exact candidate media checksum does not match')
            if args.approve_preview:
                immutable(directory / 'preview_approvals' / (pointer['sha256'] + '.json'), pointer)
                save(directory / 'preview.approved.json', pointer)
            else:
                short = load(SHORT)
                lineage = dict(parent_manifest=pointer, parent_media=manifest['artifacts']['media'],
                               short_brief_sha256=canonical(short),
                               source_spans=[s for s in manifest['clock']['shots'] if s['id'] in doc['short_spans']])
                target = directory / 'short_lineage' / (canonical(lineage) + '.json')
                immutable(target, lineage)
                print('SHORT LINEAGE:', target)
        elif args._worker:
            worker(doc, args._worker)
        else:
            with exclusive(ROOT / 'cache/v74'):
                require_approval(doc, args.render)
                check_media_host()
                preflight(ROOT, args.render)
                return guarded_run([sys.executable, '-B', str(Path(__file__).resolve()),
                                    '--_worker', args.render, *(['--cinematic'] if args.cinematic else [])], ROOT)
    except (Deferred, SafetyStop, ValueError, RuntimeError, OSError, subprocess.SubprocessError) as exc:
        print(f'Documentary stopped: {exc}', file=sys.stderr)
        return 1
    return 0


if __name__ == '__main__':
    sys.exit(main())
