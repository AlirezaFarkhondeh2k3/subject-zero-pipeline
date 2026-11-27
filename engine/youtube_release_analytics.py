"""Collect due release windows from the publication ledger without writing to YouTube."""
from contextlib import closing
from datetime import datetime, timedelta, timezone
import re
import sqlite3

from phase6_schedule import CHANNEL_ID, DIGEST, aware, need
from v4_cache import read, save
from youtube_analytics import CACHE_AGE, analytics_client, analytics_vault, fetch_report
from youtube_api import APIError, VIDEO_ID
from youtube_measurement import WINDOW_HOURS, daily_metrics, query_plan


RETENTION = timedelta(days=28)
LATE_RETRY_LIMIT = timedelta(days=7)
MAX_REPORTS = 4
SNAPSHOT_NAME = re.compile(r'[A-Za-z0-9_-]{11}_(72h|7d|28d)\.json')


def published_releases(database):
    if not database.is_file():
        return []
    with closing(sqlite3.connect(database.resolve().as_uri() + '?mode=ro', uri=True)) as db:
        db.row_factory = sqlite3.Row
        return [dict(row) for row in db.execute("""
            SELECT s.video_id, s.published_at, s.report_sha256, i.media_sha256
            FROM slots s
            JOIN inventory i ON i.report_sha256=s.report_sha256 AND i.video_id=s.video_id
            JOIN batches b ON b.local_date=s.day
            WHERE s.state='published' AND s.published_at IS NOT NULL
              AND i.channel_id=? AND b.reviewer IS NOT NULL
            ORDER BY s.published_at, s.video_id""", (CHANNEL_ID,))]


def collect_release_windows(location, database, *, now=None, open_api=analytics_client):
    now = now or datetime.now(timezone.utc)
    folder = location / 'analytics-release-windows'
    credential_present = analytics_vault(location).path.is_file()
    snapshots = {}
    for path in folder.glob('*.json'):
        if not SNAPSHOT_NAME.fullmatch(path.name):
            continue
        if not credential_present:
            path.unlink()
            continue
        record = read(path)
        age = now - datetime.fromisoformat(record['observed_at_utc'])
        if timedelta(0) <= age < RETENTION:
            snapshots[path.name] = record
        else:
            path.unlink()

    due = []
    releases = published_releases(database)
    for release in releases:
        video = release['video_id']
        need(VIDEO_ID.fullmatch(video) and all(DIGEST.fullmatch(release[key]) for key in
             ('media_sha256', 'report_sha256')), 'Invalid publication identity in the release ledger')
        published = aware(release['published_at'])
        for window in WINDOW_HOURS:
            plan = query_plan(video, published, window)
            target = datetime.fromisoformat(plan['window_due_utc'])
            if not target <= now < target + LATE_RETRY_LIMIT:
                continue
            filename = f'{video}_{window}.json'
            previous = snapshots.get(filename)
            if previous:
                need(previous['release'] == release and previous['query'] == plan['query'],
                     'Saved Analytics evidence conflicts with the publication ledger')
                if previous['summary']['metrics'] or now - datetime.fromisoformat(previous['observed_at_utc']) < CACHE_AGE:
                    continue
            due.append((target, filename, window, release, plan['query']))

    result = dict(published_releases=len(releases), queried=0, complete=[], pending=[], held_video_ids=[])
    if not due:
        return result
    seen = {}
    try:
        api = open_api(location)
        api.channel(CHANNEL_ID)
        for _, filename, window, release, query in sorted(due):
            if result['queried'] == MAX_REPORTS:
                break
            video_id = release['video_id']
            if video_id not in seen:
                if len(seen) == 2 * MAX_REPORTS:
                    break
                try:
                    video = api.video(video_id)
                    snippet, status = video.get('snippet', {}), video.get('status', {})
                    remote_at = snippet.get('publishedAt')
                    seen[video_id] = (video.get('id') == video_id and snippet.get('channelId') == CHANNEL_ID and
                                      status.get('privacyStatus') == 'public' and bool(remote_at) and
                                      aware(remote_at) == aware(release['published_at']))
                except APIError as error:
                    if error.code != 'video_readback_not_available':
                        raise
                    seen[video_id] = False
                except (ValueError, TypeError):
                    seen[video_id] = False
                if not seen[video_id]:
                    result['held_video_ids'].append(video_id)
            if not seen[video_id]:
                continue
            report = fetch_report(api, query)
            summary = daily_metrics(report, query)
            record = dict(release=release, window=window, query=query, response=report, summary=summary,
                          observed_at_utc=now.isoformat())
            save(folder / filename, record)
            result['queried'] += 1
            result['complete' if summary['metrics'] else 'pending'].append(filename.removesuffix('.json'))
    except APIError as error:
        if error.kind == 'auth':
            for path in folder.glob('*.json'):
                if SNAPSHOT_NAME.fullmatch(path.name):
                    path.unlink()
        raise
    return result
