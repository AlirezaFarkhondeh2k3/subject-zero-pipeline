"""Render a local Apollo 12 caption comparison from the exact approved clock."""
import argparse
from fractions import Fraction
import json
import math
from pathlib import Path
import shutil
import subprocess
import sys

import documentary_cinematic_sample as sample
from documentary_cinematic_final import CinematicRevision, revision_brief
from documentary_prototype import FPS, PREVIEW, ROOT, SR, TREATMENTS, master_clock, plan, verified_candidate
from landscape_comparison import landscape_script, prepare_landscape_film
from production_queue import Deferred, check_media_host
from v4_cache import digest, exclusive, read, save
from v74_contract import norm
from v74_media import canonical, command, file_entry, preflight
from v74_picture import film_js, node_path
from v75_qc import probe
from v75_runner import (Run, join_pictures, picture_code_identity, render_chunk_command,
                        runtime_identity, safe_retry, signatures, verify_picture, wrap_chunk)
from v75_safety import SafetyStop, guarded_run, require_owned_worker
from v76_production import captions_srt, verified


TREATMENT = Path(__file__).with_suffix('.mjs')
CAPTION_STYLE = TREATMENT.with_name('landscape_captions.mjs')
PARENT_SHA = 'redacted_historical_evidence'
SHOTS = ('noise', *sample.SHOTS, 'return')
EMPHASIS = {'aaron': 'auxiliary', 'bean': 'switch'}
SIZE = f'{PREVIEW[0]}x{PREVIEW[1]}'


def excerpt_cues(cues, start, end, origin, shots):
    """Use the master words for picture and rebase the same phrases for the player."""
    display, selectable = [], []
    for cue in cues:
        cue_start = max(cue['t0'], start / FPS)
        cue_end = min(cue['t1'], end / FPS)
        if cue_end <= cue_start:
            continue
        first_frame = math.ceil(cue_start * FPS) - origin
        last_frame = math.ceil(cue_end * FPS) - origin
        words = []
        for word in cue['words']:
            item = {'text': word['text']}
            onset = math.ceil(word['a'] * FPS) - origin
            if first_frame <= onset < last_frame and any(
                shot['start_frame'] <= onset < shot['end_frame'] and norm(word['text']) == EMPHASIS[shot['id']]
                for shot in shots
            ):
                item['emphasis_frame'] = onset
            words.append(item)
        if first_frame < last_frame:
            display.append(dict(start_frame=first_frame, end_frame=last_frame, words=words))
        selectable.append(dict(t0=cue_start - start / FPS, t1=cue_end - start / FPS, words=words))
    return display, selectable


def inputs(node):
    doc = revision_brief(plan())
    pointer, parent = verified_candidate(doc, 'final')
    media = parent['artifacts']['media']
    if media['sha256'] != PARENT_SHA:
        raise ValueError('Expected the exact reviewed Apollo 12 final')
    revision = CinematicRevision(doc)
    clocks = revision.clocks()
    master, cues = master_clock((chapter, data, captions) for chapter, _, _, data, captions, _ in clocks)
    srt = verified(ROOT, parent['artifacts']['captions']).read_text(encoding='utf-8')
    if master != parent['clock'] or captions_srt(cues) != srt:
        raise ValueError('Reproduced captions or clock differ from the reviewed final')

    story, data, _, _, _, _ = revision.proof_plan(node)
    chapter = next(chapter for chapter, *_ in clocks if chapter['id'] == 'signal')
    origin = next(mark['start_frame'] for mark in master['chapters'] if mark['id'] == 'signal')
    shots = [shot for shot in data['shots'] if shot['id'] in SHOTS]
    expected = [shot for shot in master['shots'] if shot['id'] in SHOTS]
    if tuple(shot['id'] for shot in shots) != SHOTS or len(expected) != len(SHOTS) or any(
        shot['id'] != final['id'] or any(shot[key] + origin != final[key] for key in ('start_frame', 'end_frame'))
        for shot, final in zip(shots, expected)
    ):
        raise ValueError('Proof shots differ from reviewed frame boundaries')
    start = shots[1]['start_frame'] - 156  # 6.5 s of telemetry before the first cut.
    end = shots[2]['end_frame'] + 99  # 4.125 s of restored readings after the second cut.
    parts = [dict(id=shot['id'], start_frame=max(start, shot['start_frame']),
                  end_frame=min(end, shot['end_frame'])) for shot in shots]
    if (parts[0]['start_frame'] != start or parts[-1]['end_frame'] != end
            or any(p['end_frame'] <= p['start_frame'] for p in parts)
            or any(left['end_frame'] != right['start_frame'] for left, right in zip(parts, parts[1:]))):
        raise ValueError('Proof span is outside the contiguous source shots')
    display, selectable = excerpt_cues(cues, start + origin, end + origin, origin, shots[1:3])
    emphasis = {norm(word['text']): word['emphasis_frame'] - start
                for cue in display for word in cue['words'] if 'emphasis_frame' in word}
    if set(emphasis) != set(EMPHASIS.values()) or len(display) != len(selectable):
        raise ValueError('Proof must include both emphasis words and all excerpt phrases')
    data = {**data, 'documentaryVisuals': {s['scene']['id']: s['visual'] for s in chapter['scenes']},
            'captionProofCues': display, 'captionProofReenactments': list(sample.SHOTS)}
    report = dict(parent_manifest=pointer, source_media=media, source_captions=parent['artifacts']['captions'],
                  start_frame=start + origin, end_frame=end + origin, frames=end - start,
                  fps=FPS, size=SIZE, captions=len(selectable), emphasis_frames=emphasis,
                  parent_spans=[dict(id=p['id'], start_frame=p['start_frame'] + origin,
                                     end_frame=p['end_frame'] + origin) for p in parts])
    return doc, story, data, parts, captions_srt(selectable), report


def mux(path, picture, source, srt, report):
    caption_file = path / 'caption_proof.srt'
    caption_file.write_text(srt, encoding='utf8', newline='\n')
    result = path / 'caption_proof.mp4'
    start, end = (report[key] * SR // FPS for key in ('start_frame', 'end_frame'))
    filter_audio = f'atrim=start_sample={start}:end_sample={end},asetpts=PTS-STARTPTS'
    command(['ffmpeg', '-nostdin', '-v', 'error', '-threads', '1', '-i', picture, '-threads', '1', '-i', source,
             '-i', caption_file, '-map', '0:v:0', '-map', '1:a:0', '-map', '2:s:0', '-c:v', 'copy',
             '-af', filter_audio, '-c:a', 'aac', '-b:a', '256k', '-c:s', 'mov_text', '-metadata:s:s:0',
             'language=eng', '-disposition:s:0', '0', '-movflags', '+faststart', result], path)
    streams = {stream['codec_type']: stream for stream in probe(result, '-show_streams')['streams']}
    duration = Fraction(report['frames'], FPS)
    video, audio, subtitle = (streams[k] for k in ('video', 'audio', 'subtitle'))
    if (int(video['nb_frames']) != report['frames'] or Fraction(video['duration_ts']) * Fraction(video['time_base']) != duration
            or audio['codec_name'] != 'aac' or int(audio['sample_rate']) != SR or audio['channels'] != 2
            or abs(Fraction(audio['duration_ts']) * Fraction(audio['time_base']) - duration) > Fraction(1, 1000)
            or subtitle['codec_name'] != 'mov_text'):
        raise ValueError('Proof mux differs from the verified picture and audio clock')
    captions = command(['ffmpeg', '-nostdin', '-v', 'error', '-i', result, '-map', '0:s:0',
                        '-f', 'srt', '-'], path, capture=True)
    if captions.strip() != srt.strip():
        raise ValueError('Selectable captions changed during mux')
    return result, caption_file


def render():
    require_owned_worker()
    source, bench, node = preflight(ROOT, 'preview')
    doc, story, data, parts, srt, report = inputs(node)
    media = verified(ROOT, report['source_media'])
    audio, = probe(media, '-select_streams', 'a:0', '-show_streams')['streams']
    if int(audio['sample_rate']) != SR or audio['channels'] != 2:
        raise ValueError('Source mix must be 48 kHz stereo')
    run = Run(ROOT, doc, 'documentary-caption-proof')
    runtime = runtime_identity(bench, node, ROOT, 'preview')
    code = signatures((Path(__file__).name, TREATMENT.name, CAPTION_STYLE.name, TREATMENTS.name, sample.TREATMENT.name,
                       'landscape_comparison.py'))
    common = dict(data=canonical(data), story=canonical(story), code=code, picture_code=picture_code_identity(),
                  art={name: digest(source / name) for name in ('toon.js', 'chars.js')}, runtime=runtime, size=SIZE)
    pictures, counts = [], []
    for part in parts:
        start, end = part['start_frame'], part['end_frame']
        count = end - start

        def build(path):
            film = prepare_landscape_film(source, path / 'film', data, story, treatments=TREATMENT)
            for treatment in (TREATMENTS, sample.TREATMENT, CAPTION_STYLE):
                shutil.copyfile(treatment, film / treatment.name)
            wrap_chunk(film, start, end)
            render_chunk_command([node, bench / 'core/render/video.mjs', film, '--size', SIZE, '--fps', str(FPS),
                                  '--workers', '1', '--out', path / 'picture.mp4'], bench, path / 'render.stderr.log')

        generated = run.get('picture', 'caption-shot:' + part['id'], {**common, 'span': part}, ('picture.mp4',),
                            build, lambda p: verify_picture(p / 'picture.mp4', count, SIZE), retry=safe_retry)
        pictures.append(generated / 'picture.mp4')
        counts.append(count)

    def assemble(path):
        picture = path / 'picture.mp4'
        join_pictures(pictures, counts, picture, SIZE)
        result, captions = mux(path, picture, media, srt, report)
        picture.unlink()
        save(path / 'caption_proof.json', {**report, 'proof': file_entry(result, ROOT),
                                          'selectable_captions': file_entry(captions, ROOT), 'playback': 'pending'})

    result = run.get('mux', 'caption-proof', dict(pictures=[digest(p) for p in pictures], report=report, srt=srt,
                                                runtime=runtime, code=code),
                     ('caption_proof.mp4', 'caption_proof.srt', 'caption_proof.json'), assemble)
    review = result / 'caption_proof.json'
    run.finish(review, review)
    print('PROOF:', result / 'caption_proof.mp4', flush=True)
    print('REPORT:', review, flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument('--check', action='store_true')
    mode.add_argument('--render', action='store_true')
    mode.add_argument('--_worker', action='store_true', help=argparse.SUPPRESS)
    args = parser.parse_args()
    try:
        if args.check:
            node = node_path(ROOT)
            _, story, data, _, _, report = inputs(node)
            subprocess.run([node, '--input-type=module', '--check'], input=landscape_script(film_js(data, [], story)),
                           encoding='utf8', check=True)
            subprocess.run([node, '--check', str(TREATMENT)], check=True)
            print(json.dumps(report, indent=2))
        elif args._worker:
            render()
        else:
            with exclusive(ROOT / 'cache/v74'):
                check_media_host()
                preflight(ROOT, 'preview')
                return guarded_run([sys.executable, '-B', str(Path(__file__).resolve()), '--_worker'], ROOT)
    except (Deferred, SafetyStop, ValueError, RuntimeError, OSError, subprocess.SubprocessError) as exc:
        print(f'Caption proof stopped: {exc}', file=sys.stderr)
        return 1
    return 0


if __name__ == '__main__':
    sys.exit(main())
