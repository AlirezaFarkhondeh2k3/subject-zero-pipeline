"""Durable, private-only upload of one owner-approved Phase 5 candidate."""
from datetime import datetime, timezone
from hashlib import file_digest
from pathlib import Path
import sqlite3
import time

from v74_media import canonical
from youtube_api import APIError, retry_seconds, upload_metadata, verify_video


CHUNK_SIZE = 4 * 1024 * 1024
MAX_CHUNKS = 8
STUDIO_EVIDENCE_MAX_AGE_SECONDS = 900
COLUMNS = ('state', 'detail', 'offset', 'session', 'video_id', 'reconcile', 'failures', 'next_at')


def release_identity(approval, channel_id):
    report = approval['report']
    return dict(channel_id=channel_id, media_sha256=report['final_media_sha256'],
                release_sha256=report['release_sha256'], report_sha256=approval['report_sha256'],
                size=report['media']['size'])


def studio_observation(evidence, identity, video_id, now, expected):
    required = dict(schema=1, source='youtube_studio', channel_id=identity['channel_id'], video_id=video_id,
                    report_sha256=identity['report_sha256'], media_sha256=identity['media_sha256'],
                    url=f'https://studio.youtube.com/video/{video_id}/edit')
    if (not isinstance(evidence, dict) or
            set(evidence) != {*required, 'containsSyntheticMedia', 'observed_at_utc', 'observer'} or
            type(evidence.get('schema')) is not int or any(evidence.get(k) != v for k, v in required.items()) or
            evidence.get('containsSyntheticMedia') is not expected or
            not isinstance(evidence.get('observer'), str) or not evidence['observer'].strip()):
        raise APIError('studio_disclosure_evidence_mismatch')
    try:
        observed = datetime.fromisoformat(evidence['observed_at_utc'])
        if (observed.utcoffset() != timezone.utc.utcoffset(None) or
                not 0 <= now - observed.timestamp() <= STUDIO_EVIDENCE_MAX_AGE_SECONDS):
            raise ValueError
    except (ValueError, TypeError, OSError, OverflowError):
        raise APIError('studio_disclosure_observation_time_invalid') from None


class Upload:
    def __init__(self, db, seal, unseal):
        self.db, self.seal, self.unseal = db, seal, unseal
        db.row_factory = sqlite3.Row
        db.execute('PRAGMA synchronous=FULL')
        version = db.execute('PRAGMA user_version').fetchone()[0]
        if version == 0:
            db.executescript('''BEGIN IMMEDIATE;
                CREATE TABLE trial (
                    slot INTEGER PRIMARY KEY CHECK(slot=1), channel_id TEXT NOT NULL,
                    media_sha256 TEXT NOT NULL, release_sha256 TEXT NOT NULL, report_sha256 TEXT NOT NULL,
                    size INTEGER NOT NULL CHECK(size>0), state TEXT NOT NULL DEFAULT 'queued',
                    detail TEXT NOT NULL DEFAULT '', offset INTEGER NOT NULL DEFAULT 0, session BLOB,
                    video_id TEXT, reconcile INTEGER NOT NULL DEFAULT 0, failures INTEGER NOT NULL DEFAULT 0,
                    next_at REAL NOT NULL DEFAULT 0,
                    UNIQUE(channel_id, media_sha256), UNIQUE(channel_id, release_sha256)
                );
                PRAGMA user_version=1;
                COMMIT;''')
        elif version != 1:
            raise APIError('unsupported_youtube_trial_database')

    def current(self):
        row = self.db.execute('SELECT * FROM trial WHERE slot=1').fetchone()
        return dict(row) if row else None

    def status(self):
        row = self.current()
        if row is None:
            return dict(state='empty')
        return {key: value for key, value in row.items() if key != 'session'}

    def change(self, **values):
        if not values.keys() <= set(COLUMNS):
            raise ValueError('Unexpected trial fields')
        self.db.execute('UPDATE trial SET ' + ','.join(f'{k}=?' for k in values) + ' WHERE slot=1', tuple(values.values()))

    def reserve(self, identity):
        self.db.execute('''INSERT INTO trial(slot,channel_id,media_sha256,release_sha256,report_sha256,size)
                           VALUES(1,?,?,?,?,?) ON CONFLICT(slot) DO NOTHING''', tuple(identity.values()))
        row = self.current()
        if any(row[key] != value for key, value in identity.items()):
            raise APIError('private_trial_already_bound_to_another_release')
        return row

    def problem(self, error, now):
        row = self.current()
        if error.kind == 'uncertain':
            self.change(state='needs_reconciliation', detail=error.code, session=None, reconcile=1, next_at=0)
        elif error.kind in ('retry', 'quota'):
            count = row['failures'] + 1
            delay = max(30 * 2 ** min(count - 1, 5), retry_seconds(error.retry_after, datetime.fromtimestamp(now, timezone.utc)))
            if error.kind == 'quota':
                delay = max(delay, 86400)
            self.change(state='operator_review' if count >= 3 else 'retry_wait', detail=error.code,
                        failures=count, next_at=now + delay)
        else:
            self.change(state='auth_required' if error.kind == 'auth' else 'blocked', detail=error.code)

    def track(self, response, row, maximum_offset):
        result, value = response
        if result == 'missing':
            raise APIError('resumable_session_expired', 'uncertain')
        if result == 'complete':
            self.change(video_id=value, offset=row['size'], session=None, reconcile=0, state='processing',
                        detail='', failures=0, next_at=0)
        else:
            if not row['offset'] <= value <= maximum_offset:
                raise APIError('unexpected_acknowledged_offset', 'uncertain')
            self.change(offset=value, state='uploading', detail='', next_at=0,
                        failures=0 if value > row['offset'] else row['failures'])

    def check_video(self, api, row, metadata, now, evidence=None):
        video = api.video(row['video_id'])
        fallback = evidence['containsSyntheticMedia'] if evidence else None
        complete = verify_video(video, row['channel_id'], row['video_id'], metadata, studio_disclosure=fallback)
        detail = ''
        if complete and evidence and 'containsSyntheticMedia' not in video['status']:
            detail = 'synthetic_disclosure_verified_in_studio:' + canonical(evidence)
        self.change(state='verified' if complete else 'processing', detail=detail, failures=0,
                    next_at=0 if complete else now + 60)

    def reverify(self, approval, channel_id, video_id, api, *, evidence=None, clock=time.time):
        """Read back a completed upload without touching the insert or transfer paths."""
        identity = release_identity(approval, channel_id)
        row = self.current()
        if (row is None or not video_id or row['video_id'] != video_id or row['offset'] != row['size'] or
                row['session'] is not None or row['reconcile'] or
                any(row[key] != value for key, value in identity.items())):
            raise APIError('reverify_requires_the_saved_video_and_exact_release')
        now = clock()
        if row['next_at'] > now:
            return self.status()
        metadata = upload_metadata(approval['intake'], 'szrelease-' + identity['release_sha256'])
        if evidence is not None:
            studio_observation(evidence, identity, video_id, now, metadata['status']['containsSyntheticMedia'])
        try:
            api.channel(channel_id)
            self.check_video(api, row, metadata, now, evidence)
        except APIError as error:
            self.problem(error, now)
        return self.status()

    def advance(self, approval, media, channel_id, api, *, retry_held=False, clock=time.time):
        report = approval['report']
        marker = 'szrelease-' + report['release_sha256']
        metadata = upload_metadata(approval['intake'], marker)
        identity = release_identity(approval, channel_id)
        row = self.reserve(identity)
        now = clock()
        if row['next_at'] > now or row['state'] == 'blocked' or (row['state'] == 'operator_review' and not retry_held):
            return self.status()
        if row['state'] == 'operator_review':
            self.change(failures=0, state='queued', detail='')
        try:
            channel = api.channel(channel_id)
            if row['video_id'] is None and row['reconcile']:
                video_id = api.reconcile(channel, marker)
                if video_id is None:
                    self.change(state='needs_reconciliation', detail='remote_completion_unconfirmed', next_at=now + 60)
                    return self.status()
                self.track(('complete', video_id), row, row['size'])
            elif row['video_id'] is None:
                recovered = api.reconcile(channel, marker) if row['session'] is None else None
                if recovered is not None:
                    self.track(('complete', recovered), row, row['size'])
                else:
                    self.send(api, metadata, Path(media), row)
            row = self.current()
            if row['video_id']:
                self.check_video(api, row, metadata, now)
        except APIError as error:
            self.problem(error, now)
        return self.status()

    def send(self, api, metadata, media, row):
        total = row['size']
        with media.open('rb') as stream:
            if file_digest(stream, 'sha256').hexdigest() != row['media_sha256']:
                raise APIError('approved_media_changed')
            if row['session'] is None:
                api.category(metadata['snippet']['categoryId'])
                session = api.start(metadata, total)
                self.change(session=self.seal(session.encode('utf-8')), state='uploading', detail='')
            else:
                session = self.unseal(row['session']).decode('utf-8')
                self.track(api.query(session, total), row, total - 1)
            for _ in range(MAX_CHUNKS):
                row = self.current()
                if row['video_id']:
                    return
                start = row['offset']
                stream.seek(start)
                chunk = stream.read(min(CHUNK_SIZE, total - start))
                if not chunk or start + len(chunk) < min(start + CHUNK_SIZE, total):
                    raise APIError('approved_media_changed')
                response = api.chunk(session, start, total, chunk)
                self.track(response, row, min(start + len(chunk), total - 1))
                if response == ('offset', start):
                    raise APIError('upload_made_no_progress', 'retry')
