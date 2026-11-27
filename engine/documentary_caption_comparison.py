"""Compare or burn in captions on a short excerpt of the accepted Gemini proof."""
import argparse
import json
import math
from pathlib import Path
import subprocess
import sys
from time import monotonic

from documentary_gemini_tension import BRIEF, FPS, ROOT
from documentary_prototype import SR
from production_queue import Deferred, check_media_host
from v4_cache import Asset, exclusive, read, save
from v74_contract import norm
from v74_media import canonical, command, file_entry
from v75_qc import probe
from v75_runner import Run, inspect_asset, signatures
from v76_production import captions_srt, verified


REPORT_SHA = 'redacted_historical_evidence'
MEDIA_SHA = 'redacted_historical_evidence'
START, END = 36 * FPS, 49 * FPS
TRACKS = ('Selective emphasis', 'Current word yellow')
HEADER = """[Script Info]
ScriptType: v4.00+
PlayResX: 960
PlayResY: 540
WrapStyle: 0
ScaledBorderAndShadow: yes

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Default,Arial,26,&H00FFFFFF,&H00FFFFFF,&H08091008,&H00000000,-1,0,0,0,100,100,0,0,1,1,0,2,128,128,23,1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""


def inputs():
    doc = read(BRIEF)
    journal = read(ROOT / 'cache/v75/runs' / doc['id'] / canonical(doc) / 'documentary-tension-proof/run.json')
    if journal['state'] != 'complete' or journal['manifest']['sha256'] != REPORT_SHA:
        raise ValueError('Expected the accepted Gemini tension report')
    report = read(verified(ROOT, journal['manifest']))
    if report['media']['sha256'] != MEDIA_SHA or report['fps'] != FPS or END > report['frames']:
        raise ValueError('Expected the exact Gemini tension media and frame clock')
    media = verified(ROOT, report['media'])
    stage = journal['stages']['timeline:docking']
    asset = Asset(ROOT / 'cache/v75/assets', stage['stage'], stage['inputs'], stage['names'])
    status, folder = inspect_asset(asset, stage['manifest'])
    if status != 'ready' or asset.folder.name != stage['key']:
        raise ValueError('The accepted narration clock did not verify')
    cues = read(folder / 'cues.json')
    if captions_srt(cues) != verified(ROOT, report['selectable_captions']).read_text(encoding='utf8'):
        raise ValueError('Saved native word cues do not reproduce the accepted SRT')
    return doc, journal['manifest'], media, file_entry(folder / 'cues.json', ROOT), cues


def timestamp(frame):
    # ASS uses centiseconds. Round down so an event is active on its target frame.
    seconds, cs = divmod(frame * 100 // FPS, 100)
    minutes, seconds = divmod(seconds, 60)
    hours, minutes = divmod(minutes, 60)
    return f'{hours}:{minutes:02}:{seconds:02}.{cs:02}'


def ass_track(cues, current_word):
    events = []
    for cue in cues:
        start = max(START, math.ceil(cue['t0'] * FPS))
        end = min(END, math.ceil(cue['t1'] * FPS))
        if start >= end:
            continue
        words = cue['words']
        if any(not w['native'] or any(c in w['text'] for c in '\\{}\n\r') for w in words):
            raise ValueError('Comparison requires native timestamps and plain caption text')
        intervals = []
        for i, word in enumerate(words):
            first = max(start, math.ceil(word['a'] * FPS))
            if current_word:
                last = min(end, math.ceil(word['b'] * FPS))
            elif norm(word['text']) in {'lock', 'again'}:
                last = end
            else:
                continue
            if first < last:
                intervals.append((first, last, i))
        edges = sorted({start, end, *(t for a, b, _ in intervals for t in (a, b))})
        for first, last in zip(edges, edges[1:]):
            active = next((i for a, b, i in reversed(intervals) if a <= first < b), None)
            color = r'{\c&H00E5FF&}' if current_word else r'{\c&H8CD2FF&}'
            phrase = ' '.join(color + w['text'] + r'{\c}' if i == active else w['text']
                              for i, w in enumerate(words))
            events.append(f'Dialogue: 0,{timestamp(first - START)},{timestamp(last - START)},Default,,0,0,0,,{phrase}')
    if not events:
        raise ValueError('No phrases intersect the comparison excerpt')
    return HEADER + '\n'.join(events) + '\n'


def clip_filters():
    video = (f'trim=start_frame={START}:end_frame={END},setpts=PTS-STARTPTS,'
             'drawbox=x=0:y=455:w=iw:h=85:color=0x081019:t=fill')
    start, end = (frame * SR // FPS for frame in (START, END))
    audio = f'atrim=start_sample={start}:end_sample={end},asetpts=PTS-STARTPTS'
    return video, audio


def build_comparison(path, media, tracks):
    select = path / 'selective.ass'
    current = path / 'current_word.ass'
    for dest, content in zip((select, current), tracks):
        dest.write_text(content, encoding='utf8', newline='\n')
    output = path / 'gemini_caption_comparison.mkv'
    video_filter, audio_filter = clip_filters()
    command(['ffmpeg', '-nostdin', '-v', 'error', '-filter_threads', '1', '-threads', '1', '-i', media,
             '-i', select, '-i', current, '-map', '0:v:0', '-map', '0:a:0', '-map', '1:s:0', '-map', '2:s:0',
             '-vf', video_filter, '-af', audio_filter, '-c:v', 'libx264', '-threads:v', '2', '-preset', 'veryfast',
             '-crf', '18', '-c:a', 'flac', '-compression_level', '0', '-c:s', 'copy',
             '-metadata:s:s:0', f'title={TRACKS[0]}', '-metadata:s:s:1', f'title={TRACKS[1]}',
             '-disposition:s:0', 'default', '-disposition:s:1', '0', output], path)
    streams = probe(output, '-count_frames', '-show_streams')['streams']
    video, audio, *subtitles = streams
    if (video['codec_name'] != 'h264' or video['nb_read_frames'] != str(END - START)
            or audio['codec_name'] != 'flac' or int(audio['sample_rate']) != SR
            or tuple(s['tags']['title'] for s in subtitles) != TRACKS or any(s['codec_name'] != 'ass' for s in subtitles)):
        raise ValueError('Encoded comparison does not match the intended frame or track layout')
    samples = probe(output, '-select_streams', 'a:0', '-show_frames', '-show_entries', 'frame=nb_samples')['frames']
    if sum(int(frame['nb_samples']) for frame in samples) != (END - START) * SR // FPS:
        raise ValueError('Encoded comparison does not match the intended audio sample count')
    return output


def build_burned_preview(path, media, track):
    subtitles = path / 'designed.ass'
    subtitles.write_text(track, encoding='utf8', newline='\n')
    output = path / 'gemini_caption_burned.mp4'
    video, audio = clip_filters()
    command(['ffmpeg', '-nostdin', '-v', 'error', '-filter_threads', '1', '-threads', '1', '-i', media,
             '-map', '0:v:0', '-map', '0:a:0', '-vf', video + ',ass=' + subtitles.name, '-af', audio,
             '-c:v', 'libx264', '-pix_fmt', 'yuv420p', '-threads:v', '2', '-preset', 'veryfast', '-crf', '18',
             '-c:a', 'aac', '-b:a', '320k', '-movflags', '+faststart', output], path)
    streams = probe(output, '-count_frames', '-show_streams')['streams']
    if [stream['codec_type'] for stream in streams] != ['video', 'audio']:
        raise ValueError('Burned preview must contain picture and sound only')
    vp, ap = streams
    seconds = (END - START) / FPS
    if (vp['codec_name'] != 'h264' or vp['nb_read_frames'] != str(END - START)
            or ap['codec_name'] != 'aac' or int(ap['sample_rate']) != SR
            or any(abs(float(stream['duration']) - seconds) > 1 / FPS for stream in streams)):
        raise ValueError('Burned preview does not match the excerpt frame and audio clock')
    return output


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--burn-in', choices=('selective', 'current-word'), help='Create a single burned-in MP4 preview')
    args = parser.parse_args()
    try:
        doc, report, media, clock, cues = inputs()
        if args.burn_in:
            track = ass_track(cues, current_word=args.burn_in == 'current-word')
            names = ('gemini_caption_burned.mp4', 'comparison.json', 'designed.ass')
            profile = 'documentary-caption-burned-' + args.burn_in
            labels = []
        else:
            tracks = [ass_track(cues, current_word=active) for active in (False, True)]
            names = ('gemini_caption_comparison.mkv', 'comparison.json', 'selective.ass', 'current_word.ass')
            profile = 'documentary-caption-comparison'
            labels = list(TRACKS)
        with exclusive(ROOT / 'cache/v74'):
            check_media_host()
            run = Run(ROOT, doc, profile)

            def build(path):
                start = monotonic()
                output = build_burned_preview(path, media, track) if args.burn_in else build_comparison(path, media, tracks)
                save(path / 'comparison.json', dict(source=report, media=file_entry(output, ROOT), clock=clock,
                     start_frame=START, end_frame=END, tracks=labels, burn_in=args.burn_in,
                     seconds=round(monotonic() - start, 3)))

            result = run.get('mux', 'caption-comparison', dict(report=report, clock=clock, mode=profile,
                             tracks=[track] if args.burn_in else tracks, code=signatures((Path(__file__).name,))),
                             names, build)
            comparison = result / 'comparison.json'
            run.finish(comparison, comparison)
            print(verified(ROOT, read(comparison)['media']))
    except (Deferred, OSError, RuntimeError, ValueError, subprocess.SubprocessError) as exc:
        print(f'Caption comparison stopped: {exc}', file=sys.stderr)
        return 1
    return 0


if __name__ == '__main__':
    sys.exit(main())
