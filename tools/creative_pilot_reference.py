"""Publish curated references and a credential-free summary of existing local Analytics."""
from contextlib import closing
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory

from creative_pilot import ARCHIVE, ROOT, SHARED, regular, require, sha
from phase6_schedule import CHANNEL_ID
from v4_cache import read, save
from v74_media import canonical
from v75_qc import safe_path
from v76_production import episode_lock
from youtube_analytics import analytics_vault, summarize_channel
from youtube_measurement import WINDOW_HOURS, daily_metrics, query_plan
from youtube_oauth import user_data_dir
from youtube_release_analytics import RETENTION, published_releases
from yt_skill_router import Checkout, SCORER_COMMIT

REFERENCE_VERSION = 'v5'
GUIDES = ('yt-plan', 'yt-viral', 'yt-script', 'yt-retention', 'yt-package', 'yt-seo', 'yt-edit')
DATABASE = ROOT / 'cache' / 'phase6' / 'releases.sqlite3'
METRICS = {
    'views': 'YouTube reported views. Keep format and window comparable.',
    'engaged_views': 'YouTube reported engaged views. Keep separate from views.',
    'watch_time_minutes': 'Estimated watch time in minutes.',
}


def excerpt(path, heading, end):
    lines = (ROOT / path).read_text(encoding='utf-8-sig').splitlines(keepends=True)
    start = next((i for i, line in enumerate(lines) if line.strip() == heading), None)
    require(start is not None, f'Missing reference section in {path}: {heading}')
    stop = next((i for i in range(start + 1, len(lines)) if lines[i].strip() == end), None)
    require(stop is not None, f'Missing reference section boundary in {path}: {end}')
    return ''.join(lines[start:stop]).encode()


def reference_files():
    checkout = Checkout(ROOT / 'tools' / 'youtube-agent-skill')
    items = {
        name: (ROOT / 'docs' / 'creative-pilot' / name).read_text(encoding='utf-8-sig').encode()
        for name in ('WORK_INSTRUCTIONS.md', 'HANDOFF.md', 'creative.example.json')
    }
    items.update({
        'DOCUMENTARY_STORY_WORKFLOW.md': excerpt(
            'docs/DOCUMENTARY_STORY_WORKFLOW.md', '# Documentary story and explanation workflow',
            '## Historical field story proofs'),
        'MASTER_PLAN_EXCERPT.md': excerpt(
            'docs/MASTER_PLAN.md', '## Owner-approved documentary roadmap and operating cadence',
            '## Historical Shorts implementation phases'),
        'CENTRALIA_APPROVED_REFERENCE.md': excerpt(
            'docs/CENTRALIA_HOST_PROOF.md', '### Owner review of the art pass', '### Full-length chapter direction'),
        'CENTRALIA_STORY_EXAMPLE.md': (ROOT / 'stories/documentary/centralia_full_story.md').read_text(encoding='utf-8-sig').encode(),
        'director-editorial.md': excerpt(
            '.agents/skills/subject-zero-director/SKILL.md', '## Phase 6 creative direction for schema 2',
            '## V7.6B — local audience evidence and final review'),
        'guides/LICENSE': checkout.git('cat-file', 'blob', f'{SCORER_COMMIT}:LICENSE'),
    })
    for guide in GUIDES:
        items[f'guides/{guide}.md'] = checkout.blob(f'{guide}/SKILL.md')
    items['guides/hooks.json'] = checkout.blob('yt-script/hooks.json')
    items['guides/hookscore.py'] = checkout.blob('yt-script/hookscore.py')
    index = dict(schema=1, version=REFERENCE_VERSION, youtube_skill_commit=SCORER_COMMIT,
                 files={name: sha(data) for name, data in sorted(items.items())})
    items['REFERENCE.json'] = (json.dumps(index, indent=2) + '\n').encode()
    return items


def local_directory(path):
    path.mkdir(exist_ok=True)
    regular(path, directory=True)


def initialize():
    items = reference_files()
    local_directory(SHARED)
    for name in ('incoming', 'reference', 'analytics'):
        local_directory(SHARED / name)
    reference = SHARED / 'reference' / REFERENCE_VERSION
    with episode_lock(ARCHIVE.parent):
        if reference.exists():
            regular(reference, directory=True)
            regular(reference / 'guides', directory=True)
            for name, data in items.items():
                regular(reference / name)
                require((reference / name).read_bytes() == data,
                        'Shared reference changed. Restore the exact bundle or publish a new reference version.')
            found = {p.relative_to(reference).as_posix() for p in reference.rglob('*')}
            require(found == {'guides', *items}, 'Unexpected file in the pinned reference bundle')
        else:
            with TemporaryDirectory(prefix='.reference-', dir=reference.parent) as work:
                pending = Path(work) / REFERENCE_VERSION
                (pending / 'guides').mkdir(parents=True)
                for name, data in items.items():
                    (pending / name).write_bytes(data)
                pending.rename(reference)
    return dict(reference=str(reference), incoming=str(SHARED / 'incoming'), **export_analytics())


def fresh(record, now, limit):
    observed = datetime.fromisoformat(record['observed_at_utc'])
    return observed.utcoffset() == timedelta(0) and timedelta(0) <= now - observed < limit


def english_short_records(database):
    if not database.is_file():
        return set()
    verified = set()
    with closing(sqlite3.connect(database.resolve().as_uri() + '?mode=ro', uri=True)) as db:
        for raw, in db.execute('SELECT record FROM inventory WHERE channel_id=? AND video_id IS NOT NULL',
                               (CHANNEL_ID,)):
            record = json.loads(raw)
            # This is the existing V7.6 Shorts packager's output namespace.
            ref = record.get('package_path', '')
            if not ref.startswith('cache/youtube_skills/packages/'):
                continue
            path = safe_path(ROOT, ref)
            if not path.is_file():
                continue
            package = read(path)
            if (canonical(package) == record.get('package_sha256') and
                    package['report_sha256'] == record['report_sha256'] and
                    package['final_media_sha256'] == record['media_sha256'] and
                    package['metadata_draft']['language'].split('-')[0].lower() == 'en'):
                verified.add(record['report_sha256'])
    return verified


def release_summary(location, database, now):
    releases = published_releases(database)
    shorts = english_short_records(database) if releases else set()
    folder = location / 'analytics-release-windows'
    items = []
    for release in releases:
        if release['report_sha256'] not in shorts:
            continue
        video = release['video_id']
        published = datetime.fromisoformat(release['published_at'])
        windows = {}
        for window in WINDOW_HOURS:
            plan = query_plan(video, published, window)
            due = datetime.fromisoformat(plan['window_due_utc'])
            query = plan['query']
            details = dict(start_date=query['startDate'], end_date=query['endDate'],
                           due_at_utc=due.isoformat(), state='not_due' if now < due else 'missing')
            path = folder / f'{video}_{window}.json'
            if now >= due and path.is_file():
                snapshot = read(path)
                require(snapshot['release'] == release and snapshot['query'] == query and
                        snapshot['window'] == window, 'Cached release window differs from the publication ledger')
                if fresh(snapshot, now, RETENTION):
                    summary = daily_metrics(snapshot['response'], query)
                    details.update(state='partial' if summary['missing_days'] or summary['missing_values'] else 'complete',
                                   observed_at_utc=snapshot['observed_at_utc'], **summary)
                else:
                    details['state'] = 'expired'
            windows[window] = details
        items.append(dict(video_id=video, published_at=release['published_at'], windows=windows))
    return dict(english_shorts=items[-4:], eligible_english_short_count=len(items),
                unclassified_published_count=len(releases) - len(items), english_documentaries=[],
                documentary_coverage='No documentary release cohort is verified by the current ledger adapter.')


def make_analytics(location, database, now):
    snapshot = location / 'analytics-channel-latest.json'
    authorized = analytics_vault(location).path.is_file()
    baseline = dict(state='missing', cohort='mixed channel history')
    releases = dict(english_shorts=[], english_documentaries=[], state='unavailable')
    if not authorized:
        baseline['state'] = 'unavailable'
    else:
        if snapshot.is_file():
            record = read(snapshot)
            if fresh(record, now, RETENTION):
                summary = summarize_channel(record['response'], record['query'])
                summary.pop('channel_id')
                baseline.update(state='partial' if summary['missing_days'] or summary['missing_values'] else 'complete',
                                observed_at_utc=record['observed_at_utc'],
                                refresh_due=not fresh(record, now, timedelta(days=1)), **summary)
            else:
                baseline['state'] = 'expired'
        releases = release_summary(location, database, now)
    return dict(schema=1, exported_at_utc=now.isoformat(), source='Existing local YouTube Analytics cache',
                date_basis='YouTube reporting dates are Pacific calendar days.',
                editorial_use='Use mixed channel history for transition context. Missing observations are unknown.',
                metric_definitions=METRICS, channel_baseline=baseline, release_cohorts=releases)


def export_analytics():
    destination = SHARED / 'analytics' / 'latest.json'
    for folder in (SHARED, destination.parent):
        regular(folder, directory=True)
    if destination.exists():
        regular(destination)
    try:
        data = make_analytics(user_data_dir(), DATABASE, datetime.now(timezone.utc))
    except (OSError, sqlite3.Error, KeyError, TypeError, ValueError):
        unavailable = dict(schema=1, state='export_error', exported_at_utc=datetime.now(timezone.utc).isoformat(),
                           message='Local Analytics evidence could not be verified. Use no audience metrics from this export.')
        save(destination, unavailable)
        raise
    save(destination, data)
    return dict(analytics=str(destination), channel_baseline=data['channel_baseline']['state'],
                english_shorts_listed=len(data['release_cohorts']['english_shorts']))
