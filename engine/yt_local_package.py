"""Prepare editorial packaging and timed-caption delivery artifacts for an exact local release."""
from pathlib import Path
import re
import subprocess
from tempfile import NamedTemporaryFile

from release_qc import check_metadata
from v4_cache import exclusive
from v74_contract import load
from v74_media import canonical, configure_env, file_entry
from v75_qc import run
from v76_production import immutable, verified


def title_candidates(title, hook):
    candidates = [title, hook.strip()]
    return list(dict.fromkeys(text for text in candidates if text and len(text) <= 100 and
                              not any(character in text for character in '<>\r\n\0')))


def metadata_draft(intake):
    draft = dict(intake['metadata'])
    description = draft['description']
    existing = {match.casefold() for match in re.findall(r'#[\w]+', description)}
    added = []
    for tag in draft['tags']:
        hashtag = '#' + ''.join(word[:1].upper()+word[1:] for word in re.findall(r'[A-Za-z0-9]+', tag))
        if len(hashtag) > 1 and hashtag.casefold() not in existing:
            candidate = description + '\n\n' + ' '.join([*added, hashtag])
            if len(candidate.encode('utf-8')) > 5000:
                break
            added.append(hashtag)
            existing.add(hashtag.casefold())
            if len(added) == 3:
                break
    if added:
        draft['description'] += '\n\n' + ' '.join(added)
    check_metadata(draft, intake['content_kind'])
    return draft, added


def thumbnail_frame(timeline, duration_frames, fps):
    first = timeline['shots'][0]
    fallback = first['start_frame'] + (first['end_frame'] - first['start_frame']) // 2
    action = first.get('action')
    frame = round(action * fps) if type(action) in (int, float) else fallback
    return max(0, min(first['end_frame'] - 1, duration_frames - 1, frame))


def caption_at(cues, second):
    cue = next((cue for cue in cues if cue['t0'] <= second <= cue['t1']), None)
    return ' '.join(word['text'] for word in cue['words']) if cue else ''


def extract_thumbnail(root, folder, approval, thumbnail_at=None):
    report = approval['report']
    release = load(verified(root, report['release']))
    manifest = load(verified(root, release['final']['manifest']))
    timeline = load(verified(root, manifest['artifacts']['timeline.json']))
    cues = load(verified(root, manifest['artifacts']['cues.json']))
    fps = timeline['fps']
    frames = manifest['duration_frames']
    if thumbnail_at is None:
        frame = thumbnail_frame(timeline, frames, fps)
    else:
        if not 0 <= thumbnail_at < frames/fps:
            raise ValueError('Thumbnail timestamp is outside the exact release')
        frame = min(int(thumbnail_at * fps), frames - 1)
    path = folder / f'frame_{frame}.jpg'
    index = folder / f'frame_{frame}.json'
    with exclusive(root/'cache/production_queue'), exclusive(root/'cache/v74'):
        if index.exists():
            ref = load(index)
            if verified(root, ref) != path:
                raise ValueError('Thumbnail cache reference changed')
        else:
            ref = build_thumbnail(root, folder, path, report, frame, fps)
            immutable(index, ref)
    return dict(frame=frame, selection='first_shot_action' if thumbnail_at is None else 'selected_time',
                artifact=ref, caption_text=caption_at(cues, frame/fps), review='owner_preview_required')


def build_thumbnail(root, folder, path, report, frame, fps):
    configure_env()
    media = verified(root, report['media'])
    image = run(['ffmpeg', '-nostdin', '-v', 'error', '-threads', '1', '-ss', f'{frame/fps:.8f}',
                 '-i', media, '-frames:v', '1', '-threads', '1', '-c:v', 'mjpeg', '-q:v', '3',
                 '-f', 'image2pipe', '-'], timeout=25, stdout=subprocess.PIPE).stdout
    if not image.startswith(b'\xff\xd8') or not image.endswith(b'\xff\xd9'):
        raise ValueError('FFmpeg did not produce a JPEG thumbnail')
    if path.exists():
        if path.read_bytes() != image:
            raise ValueError('Existing thumbnail differs from the approved source frame')
    else:
        with NamedTemporaryFile(dir=folder, suffix='.tmp', delete=False) as file:
            temp = Path(file.name)
            file.write(image)
        try:
            temp.replace(path)
        finally:
            temp.unlink(missing_ok=True)
    return file_entry(path, root)


def package(root, episode, approval, with_thumbnail=False, thumbnail_at=None):
    report = approval['report']
    intake = approval['intake']
    folder = root/'cache/youtube_skills/packages'/approval['report_sha256']
    folder.mkdir(parents=True, exist_ok=True)
    release_draft, hashtags = metadata_draft(intake)
    titles = title_candidates(release_draft['title'], episode.brief['selected_hook'])
    thumbnail = extract_thumbnail(root, folder, approval, thumbnail_at) if with_thumbnail else None
    pairs = [dict(title=title, thumbnail_text=thumbnail['caption_text'] if thumbnail else '') for title in titles]
    title_pairs = folder/f'title_pairs_{canonical(pairs)}.json'
    immutable(title_pairs, pairs)
    captions = verified(root, report['captions'])
    data = dict(schema=1, state='draft_owner_review_required', report_sha256=approval['report_sha256'],
                final_media_sha256=report['final_media_sha256'], metadata_draft=release_draft,
                hashtag_suggestions=hashtags, title_candidates=titles, thumbnail=thumbnail,
                captions=dict(burned_in=True, separate_track=dict(language=intake['metadata']['language'],
                    format='srt', name='Subject Zero English', artifact=file_entry(captions, root))))
    path = folder/(canonical(data)+'.json')
    immutable(path, data)
    return path, title_pairs
