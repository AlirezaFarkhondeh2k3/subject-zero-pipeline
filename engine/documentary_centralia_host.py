"""Check or locally render the short Centralia storytelling proof."""
import argparse
import json
import math
from pathlib import Path
import shutil
import subprocess
import sys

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
TREATMENT = Path(__file__).with_suffix('.mjs')
SUPPORT = [TREATMENT.with_name(name) for name in ('documentary_centralia_proof.mjs', 'landscape_captions.mjs')]
SIZE = f'{PREVIEW[0]}x{PREVIEW[1]}'
VISUAL_CUES = {'room': ['fire'], 'street': ['Centralia'], 'pit': ['spotted'], 'seam': ['reached'],
               'work': ['water', 'clay', 'burning'], 'move': ['give', 'leave'], 'lot': ['down']}


def inputs():
    doc = read(BRIEF)
    chapter, = doc['chapters']
    story = chapter_story(doc, chapter)
    validate(story)
    if (tuple(s['id'] for s in story['scenes']) != tuple(VISUAL_CUES)
            or not story['scenes'][0]['text'].startswith(doc['selected_hook'] + ' ')
            or any(not beat['sources'] or any(cite.split()[0] not in doc['sources'] for cite in beat['sources'])
                   for beat in chapter['scenes'])):
        raise ValueError('The seven-shot proof needs its exact hook and source keys')
    return doc, story


def picture_timeline(data, cues):
    if not 32 * FPS <= data['duration_frames'] <= 58 * FPS:
        raise ValueError(f"Proof duration {data['duration']:.2f}s is outside 32–58s")
    marks, highlights = {}, set()
    for shot in data['shots']:
        marks[shot['id']] = frames = {}
        for word in VISUAL_CUES[shot['id']]:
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


def render():
    import numpy as np
    from v74_audio import mix_audio

    require_owned_worker()
    doc, story = inputs()
    source, bench, node = preflight(ROOT, 'preview')
    run = Run(ROOT, doc, 'documentary-host-proof')
    model = voice_identity(story)
    (_, _, clock_dir, data, cues, trace), = chapter_clocks(doc, run, node, model)
    picture = picture_timeline(data, cues)
    runtime = runtime_identity(bench, node, ROOT, 'preview')
    code = signatures((Path(__file__).name, TREATMENT.name, *(p.name for p in SUPPORT), 'landscape_comparison.py'))
    common = dict(clock=canonical(picture), code=code, size=SIZE, runtime=runtime,
                  picture_code=picture_code_identity(), art=hashes(source, ('toon.js', 'chars.js')))
    parts, counts = [], []
    for shot in data['shots']:
        start, end = shot['start_frame'], shot['end_frame']

        def build(path):
            film = prepare_landscape_film(source, path / 'film', picture, story,
                                          treatments=TREATMENT, actor_layer=True)
            for module in SUPPORT:
                shutil.copyfile(module, film / module.name)
            wrap_chunk(film, start, end)
            render_chunk_command([node, bench / 'core/render/video.mjs', film, '--size', SIZE, '--fps', str(FPS),
                                  '--workers', '1', '--out', path / 'picture.mp4'], bench, path / 'render.stderr.log')

        folder = run.get('picture', 'shot:' + shot['id'], dict(**common, start=start, end=end),
                         ('picture.mp4',), build, lambda p: verify_picture(p / 'picture.mp4', end - start, SIZE),
                         retry=safe_retry)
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
        joined, media = path / 'picture.mp4', path / 'centralia_host_proof.mp4'
        join_pictures(parts, counts, joined, SIZE)
        encode_mux(path, media.name, joined, stems / 'mix.wav', policy)
        findings = validate_mux(media, data, trace, PREVIEW, policy)
        joined.unlink()
        subtitles = media.with_suffix('.srt')
        subtitles.write_text(srt, encoding='utf8', newline='\n')
        count = check_captions(subtitles, data['duration_frames'])
        save(path / 'review.json', dict(media=file_entry(media, ROOT), srt=file_entry(subtitles, ROOT),
             brief=file_entry(BRIEF, ROOT), frames=data['duration_frames'], seconds=data['duration'],
             shots=[dict(id=s['id'], start_frame=s['start_frame'], end_frame=s['end_frame']) for s in data['shots']],
             visual_cues=picture['hostMarks'], caption_phrases=count, findings=findings,
             loudness=file_entry(path / 'loudness.json', ROOT), playback='pending'))

    output = run.get('mux', 'host-proof', dict(parts=[digest(p) for p in parts], counts=counts,
                     audio=digest(stems / 'mix.wav'), trace=canonical(trace), srt=srt, policy=policy,
                     brief=file_entry(BRIEF, ROOT), **common,
                     mux_code=signatures(('v75_mux.py', 'v75_qc.py', 'run_lemo_reference_fixed.py'))),
                     ('centralia_host_proof.mp4', 'centralia_host_proof.srt', 'review.json',
                      'loudness.json', 'normalization.json'), assemble)
    report = output / 'review.json'
    run.finish(report, report)
    print('PROOF:', output / 'centralia_host_proof.mp4')
    print('REPORT:', report)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument('--check', action='store_true')
    mode.add_argument('--render', action='store_true')
    mode.add_argument('--_worker', action='store_true', help=argparse.SUPPRESS)
    args = parser.parse_args()
    try:
        if args.check:
            _, story = inputs()
            node = node_path(ROOT)
            data, cues = synthetic_clock(story, node)
            picture = picture_timeline(data, cues)
            subprocess.run([node, '--input-type=module', '--check'],
                           input=landscape_script(film_js(picture, [], story), actor_layer=True), encoding='utf8', check=True)
            subprocess.run([node, '--check', str(TREATMENT)], check=True)
            print(json.dumps(dict(clock='synthetic', seconds=data['duration'], shots=len(data['shots']),
                                  captions=len(cues), visual_cues=picture['hostMarks']), indent=2))
        elif args._worker:
            render()
        else:
            with exclusive(ROOT / 'cache/v74'):
                check_media_host()
                preflight(ROOT, 'preview')
                return guarded_run([sys.executable, '-B', str(Path(__file__).resolve()), '--_worker'], ROOT)
    except (Deferred, OSError, RuntimeError, ValueError, SafetyStop, subprocess.SubprocessError) as exc:
        print(f'Centralia host proof stopped: {exc}', file=sys.stderr)
        return 1
    return 0


if __name__ == '__main__':
    sys.exit(main())
