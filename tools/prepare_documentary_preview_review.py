"""Bind a local documentary preview, cue frames and a linked Short for review."""
import argparse
from io import BytesIO
from pathlib import Path
import subprocess
import sys
from tempfile import NamedTemporaryFile

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'engine'))
from documentary_prototype import FPS, ROOT
from documentary_toon import PROFILE as TOON_PROFILE, load_toon_brief
from release_qc import check_captions
from v4_cache import exclusive, read
from v74_media import canonical, file_entry
from v76_production import Episode, immutable, verified
from yt_local_package import build_thumbnail


def explanation_positions(report, master_shots):
    clocks = {}
    for block in report['chapter_clocks']:
        clock = read(verified(ROOT, block['timeline']))
        clocks.update((shot['id'], shot) for shot in clock['shots'])
    plans = list(report['explanations'])
    if report['opening']:
        opening = read(verified(ROOT, report['opening']))
        plan = opening['explanation_frames']
        plans.insert(0, plan)
        clocks[plan['shot']] = next(shot for shot in opening['shots'] if shot['id'] == plan['shot'])
    output = []
    for plan in plans:
        ident = plan['shot']
        shot, local = master_shots[ident], clocks[ident]
        offset = shot['start_frame'] - local['start_frame']
        if (offset != shot['end_frame'] - local['end_frame']
                or not local['start_frame'] <= plan['reveal'] < plan['action']
                < plan['result'] < plan['exit'] <= local['end_frame']):
            raise ValueError(f'{ident}: explanation is outside the bound parent shot')
        absolute = {phase: offset + plan[phase] for phase in ('reveal', 'action', 'result', 'exit')}
        output.append(dict(shot=ident, master_frames=absolute,
                           master_seconds={key: frame / FPS for key, frame in absolute.items()}))
    return output


def directed_positions(report, master_shots):
    """Bind the frames a creative reviewer should inspect in the exact preview."""
    directions = report['direction']
    if [row['shot'] for row in directions] != list(master_shots):
        raise ValueError('Picture direction must cover each parent shot in order')
    output = []
    for row in directions:
        shot = master_shots[row['shot']]
        start, end = shot['start_frame'], shot['end_frame']
        samples = [start, (start + end) // 2, end - 1]
        if 'move' in row:
            move = row['move']
            first, last = move['start_frame'], move['end_frame']
            if not start <= first < last <= end - 12:
                raise ValueError(f"{row['shot']}: directed motion is outside the parent shot")
            samples = [max(start, first - 1), (first + last) // 2, last, end - 1]
        output.append(dict(row, sample_frames=samples))
    return output


def direction_sheet(path, media, directions, explanations, *, portrait=False):
    from PIL import Image, ImageDraw

    phases = {row['shot']: row['master_frames'] for row in explanations}
    rows = []
    for row in directions:
        frames = row['sample_frames']
        if row['shot'] in phases:
            cue = phases[row['shot']]
            frames = [frames[0], cue['reveal'], cue['action'], cue['exit'] - 1]
        rows.append((row['shot'], frames))
    frames = sorted({frame for _, samples in rows for frame in samples})
    width, height = (240, 426) if portrait else (320, 180)
    stride = height + 22
    size = width * height * 3
    rgb = bytearray()
    # Bound the expression depth across installed FFmpeg builds.
    for index in range(0, len(frames), 40):
        batch = frames[index:index + 40]
        expression = '+'.join(f'eq(n,{frame})' for frame in batch)
        chunk = subprocess.check_output(['ffmpeg', '-v', 'error', '-threads', '1', '-filter_threads', '1',
            '-i', str(media), '-vf', f"select='{expression}',setpts=N/({FPS}*TB),scale={width}:{height}",
            '-an', '-frames:v', str(len(batch)), '-c:v', 'rawvideo', '-threads', '1', '-pix_fmt', 'rgb24',
            '-f', 'rawvideo', '-'])
        if len(chunk) != len(batch) * size:
            raise ValueError('Could not decode all requested review frames')
        rgb.extend(chunk)
    offsets = {frame: index * size for index, frame in enumerate(frames)}
    sheet = Image.new('RGB', (width * 4, stride * len(rows)), '#1c2023')
    draw = ImageDraw.Draw(sheet)
    for row, (shot, samples) in enumerate(rows):
        for column, frame in enumerate(samples):
            pos = offsets[frame]
            image = Image.frombytes('RGB', (width, height), rgb[pos:pos + size])
            x, y = column * width, row * stride
            sheet.paste(image, (x, y))
            draw.text((x + 7, y + height + 4), f'{shot}  {frame / FPS:.2f}s  frame {frame}', fill='white')
    payload = BytesIO()
    sheet.save(payload, 'PNG')
    if path.exists():
        if path.read_bytes() != payload.getvalue():
            raise ValueError('The saved shot sheet differs from its exact inputs')
    else:
        with NamedTemporaryFile(dir=path.parent, delete=False) as file:
            temporary = Path(file.name)
            file.write(payload.getvalue())
        try:
            temporary.replace(path)
        finally:
            temporary.unlink(missing_ok=True)
    return file_entry(path, ROOT)


def final_record(path, preview_path, preview, binding):
    report = read(path)
    if (report['reviewed_preview'] != file_entry(preview_path, ROOT)
            or any(report[key] != preview[key] for key in binding)
            or report['srt']['sha256'] != preview['srt']['sha256']
            or any(f['severity'] != 'warning' and f['status'] == 'fail' for f in report['findings'])):
        raise ValueError('A final must match the exact preview, timing and captions')
    refs = {name: report[name] for name in ('media', 'srt', 'loudness')}
    for ref in refs.values():
        verified(ROOT, ref)
    return dict(report=file_entry(path, ROOT), **refs)


TOON_BINDING = ('brief', 'sources', 'clock', 'chapter_clocks', 'explanations', 'direction', 'style', 'format')


def toon_short_records(parent, master_shots, paths):
    if parent.get('style') != TOON_PROFILE or parent.get('format') != 'documentary':
        raise ValueError('A Sci-Fi Toon Short needs a shared-style parent documentary')
    parent_brief = load_toon_brief(verified(ROOT, parent['brief']))
    expected = [beat['scene']['id'] for chapter in parent_brief['chapters'] for beat in chapter['scenes']]
    if list(master_shots) != expected:
        raise ValueError('Shorts must bind to the complete parent cut')
    records, seen = [], set()
    for path in paths:
        candidate = read(path)
        preview_path = verified(ROOT, candidate['reviewed_preview']) if 'reviewed_preview' in candidate else path
        preview = read(preview_path)
        short = load_toon_brief(verified(ROOT, preview['brief']))
        frames = preview['clock']['duration_frames']
        spans = short['parent']['shots']
        if (preview.get('style') != TOON_PROFILE or preview.get('format') != 'short'
                or short['id'] in seen or short['parent']['id'] != parent_brief['id']
                or not set(spans) <= master_shots.keys() or not 30 * FPS <= frames <= 60 * FPS):
            raise ValueError('Short has a mismatched style, parent span, ID or duration')
        related = [master_shots[ident] for ident in spans]
        if any(a['end_frame'] != b['start_frame'] for a, b in zip(related, related[1:])):
            raise ValueError('Short source shots must form a contiguous span in the exact cut')
        refs = {name: preview[name] for name in ('media', 'srt', 'brief', 'loudness')}
        artifacts = {name: verified(ROOT, ref) for name, ref in refs.items()}
        if (check_captions(artifacts['srt'], frames) != preview['caption_phrases']
                or any(f['severity'] != 'warning' and f['status'] == 'fail' for f in preview['findings'])):
            raise ValueError('Short needs passing technical evidence and matching captions')
        seen.add(short['id'])
        record = dict(id=short['id'], preview=file_entry(preview_path, ROOT), source_spans=related, **refs)
        if 'reviewed_preview' in candidate:
            record['final'] = final_record(path, preview_path, preview, TOON_BINDING)
        records.append(record)
    return records


def draft_cover(source, path, heading):
    from PIL import Image, ImageDraw, ImageFont, ImageOps

    with Image.open(source) as frame:
        width, height = frame.size
        picture = frame.convert('RGB').crop((0, round(height * .11), width, round(height * .88)))
    cover = ImageOps.fit(picture, (1280, 720), method=Image.Resampling.LANCZOS)
    draw = ImageDraw.Draw(cover)
    for i, line in enumerate(heading):
        font_path = 'C:/Windows/Fonts/arialbd.ttf'
        font = ImageFont.truetype(font_path, 89)
        width = draw.textlength(line, font=font)
        if width > 345:
            size = int(89 * 345 / width)
            if size < 58:
                raise ValueError('Shorten the cover line so it remains legible')
            font = ImageFont.truetype(font_path, size)
        draw.text((1224, 61 + 101 * i), line, font=font, fill='#ffe2ad', anchor='rt',
                  stroke_width=5, stroke_fill='#292523')
    with NamedTemporaryFile(dir=path.parent, suffix='.jpg', delete=False) as file:
        temporary = Path(file.name)
    try:
        cover.save(temporary, 'JPEG', quality=92, optimize=True)
        if path.exists() and path.read_bytes() != temporary.read_bytes():
            raise ValueError('The saved cover draft differs from its exact inputs')
        if not path.exists():
            temporary.replace(path)
    finally:
        temporary.unlink(missing_ok=True)
    return file_entry(path, ROOT)


def prepare(parent_review, short_brief, spans, cover_frame, short_review=None,
            parent_final=None, short_final=None, cover_heading=(), toon_shorts=(), *, cover_artwork=None):
    parent = read(parent_review)
    refs = {name: parent[name] for name in ('media', 'srt', 'chapters', 'brief', 'sources', 'loudness')}
    paths = {name: verified(ROOT, ref) for name, ref in refs.items()}
    clock = parent['clock']
    if (check_captions(paths['srt'], clock['duration_frames']) != parent['caption_phrases']
            or any(f['severity'] != 'warning' and f['status'] == 'fail' for f in parent['findings'])):
        raise ValueError('Parent review does not have complete passing technical evidence')
    shots = {shot['id']: shot for shot in clock['shots']}
    if len(shots) != len(clock['shots']) or len(set(spans)) != len(spans) or not set(spans) <= shots.keys():
        raise ValueError('Short source spans must name distinct shots in the exact parent preview')
    preview = file_entry(parent_review, ROOT)
    record = dict(schema=1, state='local_preview_review', parent_review=preview,
                  parent=refs, duration_frames=clock['duration_frames'],
                  explanations=explanation_positions(parent, shots))
    if 'direction' in parent:
        record['direction'] = directed_positions(parent, shots)
    cover_media = parent
    if parent_final:
        record['parent_final'] = final_record(parent_final, parent_review, parent,
            TOON_BINDING if parent.get('style') == TOON_PROFILE else
            ('brief', 'sources', 'opening', 'clock', 'chapter_clocks', 'explanations'))
        cover_media = record['parent_final']
    if toon_shorts:
        record['toon_shorts'] = toon_short_records(parent, shots, toon_shorts)
    if short_brief:
        episode = Episode(ROOT, read(short_brief))
        portrait = read(short_review) if short_review else None
        if portrait and portrait['preview_base']['profile'] == 'audio':
            from documentary_centralia_portrait import audio_candidate
            short = audio_candidate(episode)
        else:
            short = episode.candidate('preview')
        link = dict(brief=file_entry(short_brief, ROOT), brief_sha256=episode.hashes['brief_sha256'],
                    candidate=short, source_spans=[shot for ident, shot in shots.items() if ident in spans])
        if portrait:
            if (portrait['brief'] != link['brief'] or portrait['preview_base'] != short
                    or portrait['frames'] != short['duration_frames']
                    or any(f['severity'] != 'warning' and f['status'] == 'fail' for f in portrait['findings'])):
                raise ValueError('The portrait review must bind the same native Short candidate')
            for name in ('media', 'srt', 'sources', 'loudness', 'mix'):
                verified(ROOT, portrait[name])
            if check_captions(verified(ROOT, portrait['srt']), portrait['frames']) != portrait['caption_phrases']:
                raise ValueError('The portrait caption count differs from its review')
            link['portrait'] = dict(report=file_entry(short_review, ROOT), media=portrait['media'],
                                    srt=portrait['srt'])
            if short_final:
                link['portrait_final'] = final_record(short_final, short_review, portrait,
                    ('brief', 'sources', 'preview_base', 'frames', 'marks', 'mix'))
        record['short'] = link
    if parent_final or short_final:
        record['state'] = 'local_final_review'
    if cover_artwork is not None:
        verified(ROOT, cover_artwork)
        record['cover_draft'] = dict(origin='codex', artifact=cover_artwork)
    identity = dict(record, cover_frame=cover_frame)
    if 'direction' in record:
        identity['shot_sheet_recipe'] = 2 if parent.get('format') == 'short' else 1
    if cover_heading:
        identity['cover_heading'] = cover_heading
    folder = ROOT / 'output/documentary_review' / canonical(identity)
    folder.mkdir(parents=True, exist_ok=True)
    if 'direction' in record:
        record['shot_sheet'] = direction_sheet(folder / 'shot_sheet.png', paths['media'],
            record['direction'], record['explanations'], portrait=parent.get('format') == 'short')
    if cover_frame is not None:
        if not 0 <= cover_frame < clock['duration_frames']:
            raise ValueError('Cover frame is outside the parent clock')
        source = folder / 'cover_reference.jpg'
        record['cover_reference'] = dict(frame=cover_frame, artifact=build_thumbnail(
            ROOT, folder, source, cover_media, cover_frame, FPS))
        if cover_heading:
            record['cover_draft'] = dict(heading=cover_heading, artifact=draft_cover(
                source, folder / 'cover_draft.jpg', cover_heading))
    package = folder / 'review_package.json'
    immutable(package, record)
    print('REVIEW PACKAGE:', package)
    print('SHA-256:', file_entry(package, ROOT)['sha256'])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('parent_review', type=Path)
    parser.add_argument('--short-brief', type=Path)
    parser.add_argument('--short-review', type=Path, help='Attach a verified documentary portrait variant')
    parser.add_argument('--parent-final', type=Path, help='Attach the full-resolution parent review')
    parser.add_argument('--short-final', type=Path, help='Attach the full-resolution portrait review')
    parser.add_argument('--toon-short', action='append', default=[], type=Path,
                        help='Attach a shared-style Short review and its exact parent source span')
    parser.add_argument('--span', action='append', default=[])
    parser.add_argument('--cover-frame', type=int)
    parser.add_argument('--cover-line', action='append', default=[], help='Text for one line of a draft cover')
    args = parser.parse_args()
    if bool(args.short_brief) != bool(args.span) or (args.short_review and not args.short_brief) or (
            args.short_final and not args.short_review):
        parser.error('A linked Short requires its brief and a parent span. Attach its preview before its final.')
    if args.cover_line and (args.cover_frame is None or len(args.cover_line) > 2
                            or any(not line.strip() or '\n' in line or '\r' in line for line in args.cover_line)):
        parser.error('Use a cover frame with one or two short lines')
    try:
        with exclusive(ROOT / 'cache/v74'):
            prepare(args.parent_review, args.short_brief, args.span, args.cover_frame, args.short_review,
                    args.parent_final, args.short_final, args.cover_line, args.toon_short)
    except (OSError, ValueError, RuntimeError, KeyError, StopIteration, subprocess.SubprocessError) as exc:
        print(f'Preview review stopped: {exc}', file=sys.stderr)
        return 1
    return 0


if __name__ == '__main__':
    sys.exit(main())
