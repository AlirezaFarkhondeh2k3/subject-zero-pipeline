"""Durable daily release review and private-to-scheduled reconciliation."""
from contextlib import contextmanager
from datetime import date, datetime, timedelta, timezone
import json
import os
import re
import sqlite3
from zoneinfo import ZoneInfo

from v74_media import canonical
from youtube_api import VIDEO_ID


CHANNEL_ID = os.environ.get('VIDEO_PIPELINE_YOUTUBE_CHANNEL', 'UCxxxxxxxxxxxxxxxxxxxxxx')


def require_channel():
    if CHANNEL_ID == 'UCxxxxxxxxxxxxxxxxxxxxxx' or not re.fullmatch(r'UC[A-Za-z0-9_-]{22}', CHANNEL_ID):
        raise ValueError('Set VIDEO_PIPELINE_YOUTUBE_CHANNEL to the authorized channel ID')

INVENTORY_TARGET = 35
DAILY_TARGET = 5
PILOT_LIMIT = 1
ZONE = ZoneInfo('Europe/Berlin')
LEAD = timedelta(minutes=5)
ON_TIME = timedelta(minutes=5)
RECONCILE_GRACE = timedelta(minutes=2)
DIGEST = re.compile(r'[0-9a-f]{64}')
SCHEMA = '''
BEGIN IMMEDIATE;
CREATE TABLE controls (id INTEGER PRIMARY KEY CHECK(id=1), paused INTEGER NOT NULL CHECK(paused IN (0,1)));
INSERT INTO controls VALUES(1,1);
CREATE TABLE inventory (
    report_sha256 TEXT PRIMARY KEY, channel_id TEXT NOT NULL CHECK(channel_id='UCxxxxxxxxxxxxxxxxxxxxxx'),
    media_sha256 TEXT NOT NULL UNIQUE, episode_id TEXT NOT NULL UNIQUE, package_sha256 TEXT NOT NULL,
    record TEXT NOT NULL, video_id TEXT UNIQUE
);
CREATE TABLE batches (
    local_date TEXT PRIMARY KEY, digest TEXT NOT NULL UNIQUE, draft TEXT NOT NULL, reviewer TEXT,
    reviewed_at TEXT
);
CREATE TABLE slots (
    id INTEGER PRIMARY KEY, day TEXT NOT NULL REFERENCES batches(local_date),
    at_utc TEXT NOT NULL UNIQUE, deadline_utc TEXT NOT NULL, report_sha256 TEXT REFERENCES inventory(report_sha256),
    video_id TEXT, state TEXT NOT NULL, reason TEXT NOT NULL DEFAULT '', observed_at TEXT, published_at TEXT
);
CREATE UNIQUE INDEX assigned_release ON slots(report_sha256) WHERE state NOT IN ('expired','cancelled','unfilled');
CREATE UNIQUE INDEX assigned_video ON slots(video_id) WHERE state NOT IN ('expired','cancelled','unfilled');
CREATE TABLE delivery (
    report_sha256 TEXT NOT NULL REFERENCES inventory(report_sha256), action TEXT NOT NULL,
    state TEXT NOT NULL, evidence TEXT, PRIMARY KEY(report_sha256,action)
);
'''
PRIVATE_BINDINGS = '''
CREATE TABLE IF NOT EXISTS private_bindings (
    media_sha256 TEXT PRIMARY KEY, video_id TEXT NOT NULL UNIQUE,
    approval_sha256 TEXT NOT NULL UNIQUE, receipt_sha256 TEXT NOT NULL,
    observation TEXT
);
PRAGMA user_version=2;
COMMIT;
'''


def need(ok, message):
    if not ok:
        raise ValueError(message)


def utc_text(moment):
    return moment.astimezone(timezone.utc).isoformat(timespec='seconds').replace('+00:00', 'Z')


def aware(value):
    when = datetime.fromisoformat(value)
    need(when.utcoffset() is not None and when.microsecond == 0, 'Use a timestamp with an explicit offset and whole seconds')
    return when


def local_time(value, day):
    when = aware(value)
    local = when.astimezone(ZONE)
    need(local.date() == day and local.utcoffset() == when.utcoffset(),
         'A slot must use the exact local date and Berlin UTC offset, including DST')
    return when.astimezone(timezone.utc)


class ReleaseLedger:
    def __init__(self, db):
        self.db = db
        db.row_factory = sqlite3.Row
        db.execute('PRAGMA foreign_keys=ON')
        db.execute('PRAGMA synchronous=FULL')
        version = db.execute('PRAGMA user_version').fetchone()[0]
        if version == 0:
            need(not db.execute('SELECT 1 FROM sqlite_schema').fetchone(), 'Unknown local scheduling database')
            db.executescript(SCHEMA + PRIVATE_BINDINGS)
        elif version == 1:
            db.executescript('BEGIN IMMEDIATE;' + PRIVATE_BINDINGS)
        else:
            need(version == 2, 'Unsupported scheduling database version')

    @contextmanager
    def transaction(self):
        self.db.execute('BEGIN IMMEDIATE')
        try:
            yield
        except BaseException:
            self.db.rollback()
            raise
        else:
            self.db.commit()

    def register(self, record):
        keys = ('report_sha256', 'media_sha256', 'package_sha256')
        need(record['channel_id'] == CHANNEL_ID and all(DIGEST.fullmatch(record[k]) for k in keys),
             'Inventory requires exact approved SUBJECT ZERO media and packaging evidence')
        with self.transaction():
            old = self.db.execute('SELECT record FROM inventory WHERE report_sha256=?',
                                  (record['report_sha256'],)).fetchone()
            if old:
                previous = json.loads(old['record'])
                if previous != record:
                    package_fields = {'package_sha256','package_path','routes'}
                    need({k:v for k,v in previous.items() if k not in package_fields} ==
                         {k:v for k,v in record.items() if k not in package_fields},
                         'Approved source evidence differs for this release')
                    need(not self.db.execute("SELECT 1 FROM slots WHERE report_sha256=? AND state NOT IN ('expired','cancelled')",
                                             (record['report_sha256'],)).fetchone() and not
                         self.db.execute('SELECT 1 FROM delivery WHERE report_sha256=?',(record['report_sha256'],)).fetchone(),
                         'The package already has daily approval or active delivery')
                    self.db.execute('UPDATE inventory SET package_sha256=?,record=? WHERE report_sha256=?',
                                    (record['package_sha256'],json.dumps(record,sort_keys=True),record['report_sha256']))
                return
            self.db.execute('''INSERT INTO inventory(report_sha256,channel_id,media_sha256,episode_id,package_sha256,record)
                VALUES(?,?,?,?,?,?)''', (record['report_sha256'], CHANNEL_ID, record['media_sha256'], record['episode_id'],
                                          record['package_sha256'], json.dumps(record, sort_keys=True)))

    def link_private(self, verified):
        need(verified['state'] == 'verified' and verified['channel_id'] == CHANNEL_ID and
             isinstance(verified.get('video_id'), str) and VIDEO_ID.fullmatch(verified['video_id']) and
             verified['offset'] == verified['size'] and not verified.get('reconcile'),
             'Use a verified, completed private upload for SUBJECT ZERO')
        with self.transaction():
            need(not self.db.execute('SELECT 1 FROM private_bindings WHERE media_sha256=? OR video_id=?',
                                     (verified['media_sha256'],verified['video_id'])).fetchone(),
                 'The private upload already has a separate delivery binding')
            changed = self.db.execute('''UPDATE inventory SET video_id=? WHERE report_sha256=? AND media_sha256=?
                 AND (video_id IS NULL OR video_id=?)''', (verified['video_id'], verified['report_sha256'],
                   verified['media_sha256'], verified['video_id'])).rowcount
            need(changed == 1, 'The private ID already belongs to another release or lacks inventory evidence')
            self.db.execute("UPDATE slots SET video_id=? WHERE report_sha256=? AND state='approved' AND video_id IS NULL",
                            (verified['video_id'],verified['report_sha256']))

    def bind_private_receipt(self, bindings, receipt_sha256, observations=None):
        need(DIGEST.fullmatch(receipt_sha256), 'Use an exact delivery receipt digest')
        with self.transaction():
            for binding in bindings:
                media, video, approval = (binding[k] for k in ('media_sha256', 'video_id', 'approval_sha256'))
                need(DIGEST.fullmatch(media) and VIDEO_ID.fullmatch(video) and DIGEST.fullmatch(approval),
                     'Invalid exact private delivery binding')
                need(not self.db.execute('SELECT 1 FROM inventory WHERE video_id=? OR (media_sha256=? AND video_id IS NOT NULL)',
                                         (video, media)).fetchone(), 'A different inventory delivery already exists')
                row = self.db.execute('SELECT * FROM private_bindings WHERE media_sha256=?', (media,)).fetchone()
                if row:
                    need((row['video_id'], row['approval_sha256'], row['receipt_sha256']) ==
                         (video, approval, receipt_sha256), 'Existing private delivery binding conflicts with the receipt')
                else:
                    self.db.execute('INSERT INTO private_bindings VALUES (?,?,?,?,NULL)', (media, video, approval, receipt_sha256))
                if observations is not None:
                    self.db.execute('UPDATE private_bindings SET observation=? WHERE media_sha256=?',
                                    (json.dumps(observations[video], sort_keys=True), media))

    def require_undelivered(self, media_sha256, journal=None, *, report_sha256=None):
        adopted = self.db.execute('SELECT 1 FROM private_bindings WHERE media_sha256=?', (media_sha256,)).fetchone()
        registered = self.db.execute('SELECT report_sha256,video_id FROM inventory WHERE media_sha256=?',
                                     (media_sha256,)).fetchone()
        linked = registered and registered['video_id']
        same_upload = linked and journal and journal.get('media_sha256') == media_sha256 and all(
            registered[key] == journal.get(key) for key in ('report_sha256', 'video_id'))
        need(not adopted and (not linked or same_upload), 'This exact media already has a YouTube delivery binding')
        need(report_sha256 is None or not registered or registered['report_sha256'] == report_sha256,
             'The inventory uses a different approval for this media')

    def draft(self, draft, now):
        need(isinstance(draft, dict) and set(draft) == {'schema','date','slots'} and type(draft['schema']) is int and
             draft['schema'] == 1 and isinstance(draft['slots'], list) and 1 <= len(draft['slots']) <= PILOT_LIMIT,
             'The initial daily review has one proposed slot')
        day = date.fromisoformat(draft['date'])
        need(day.isoformat() == draft['date'], 'Use YYYY-MM-DD for the daily review')
        slots = []
        for slot in draft['slots']:
            need(isinstance(slot, dict) and set(slot) == {'at','deadline','report_sha256'}, 'Malformed release slot')
            at, deadline = local_time(slot['at'], day), local_time(slot['deadline'], day)
            need(now + LEAD < deadline <= at - LEAD, 'The slot needs a future deadline and scheduling lead time')
            report = slot['report_sha256']
            row = None if report is None else self.db.execute(
                'SELECT report_sha256,media_sha256,package_sha256,video_id FROM inventory WHERE report_sha256=?',
                (report,)).fetchone()
            need(report is None or row is not None, 'Selected release is missing from the verified inventory')
            slots.append(dict(at_utc=utc_text(at), deadline_utc=utc_text(deadline), release=dict(row) if row else None))
        return dict(schema=1, date=day.isoformat(), timezone=ZONE.key, channel_id=CHANNEL_ID, slots=slots)

    def store_draft(self, raw, now):
        with self.transaction():
            draft = self.draft(raw, now)
            digest = canonical(draft)
            old = self.db.execute('SELECT * FROM batches WHERE local_date=?', (draft['date'],)).fetchone()
            if old:
                if old['digest'] != digest:
                    need(not old['reviewer'], 'A different daily batch already has owner approval')
                    self.db.execute('UPDATE batches SET digest=?,draft=? WHERE local_date=?',
                                    (digest,json.dumps(draft,sort_keys=True),draft['date']))
            else:
                self.db.execute('INSERT INTO batches(local_date,digest,draft) VALUES(?,?,?)',
                                (draft['date'], digest, json.dumps(draft, sort_keys=True)))
            return dict(digest=digest, draft=draft, approved=bool(old and old['reviewer']))

    def review(self, day, digest, reviewer, now):
        need(isinstance(reviewer,str) and reviewer.strip(), 'Daily batch requires an explicit reviewer')
        with self.transaction():
            row = self.db.execute('SELECT * FROM batches WHERE local_date=?', (day,)).fetchone()
            need(row is not None and row['digest'] == digest and canonical(json.loads(row['draft'])) == digest,
                 'Daily approval must name the exact saved batch digest')
            if row['reviewer']:
                need(row['reviewer'] == reviewer, 'The exact batch already has a different reviewer')
                return
            for slot in json.loads(row['draft'])['slots']:
                need(now < aware(slot['deadline_utc']), 'The daily slot has expired')
                release = slot['release']
                if release:
                    current = self.db.execute('SELECT report_sha256,media_sha256,package_sha256,video_id FROM inventory WHERE report_sha256=?',
                                              (release['report_sha256'],)).fetchone()
                    need(current and all(current[key]==value for key,value in release.items()
                                        if key!='video_id' or value is not None), 'Inventory changed since batch review was requested')
                self.db.execute('''INSERT INTO slots(day,at_utc,deadline_utc,report_sha256,video_id,state)
                    VALUES(?,?,?,?,?,?)''', (day, slot['at_utc'], slot['deadline_utc'], release['report_sha256'] if release else None,
                                              current['video_id'] if release else None, 'approved' if release else 'unfilled'))
            self.db.execute('UPDATE batches SET reviewer=?,reviewed_at=? WHERE local_date=?', (reviewer,utc_text(now),day))

    def pause(self):
        self.db.execute('UPDATE controls SET paused=1 WHERE id=1')

    def paused(self):
        return bool(self.db.execute('SELECT paused FROM controls').fetchone()[0])

    def status(self):
        inventory = self.db.execute('''SELECT count(*) FROM inventory i WHERE NOT EXISTS
            (SELECT 1 FROM slots s WHERE s.report_sha256=i.report_sha256 AND s.state='published')''').fetchone()[0]
        ready = self.db.execute('''SELECT count(*) FROM inventory i WHERE i.video_id IS NOT NULL
            AND NOT EXISTS (SELECT 1 FROM slots s WHERE s.report_sha256=i.report_sha256 AND s.state IN
                ('published','held','cancel_requested','cancelling'))
            AND EXISTS (SELECT 1 FROM delivery d WHERE d.report_sha256=i.report_sha256 AND d.action='package' AND d.state='verified')''').fetchone()[0]
        slots = [dict(row) for row in self.db.execute('SELECT * FROM slots ORDER BY at_utc')]
        published = [row for row in slots if row['state']=='published']
        on_time = sum(aware(row['at_utc']) <= aware(row['published_at']) <= aware(row['at_utc'])+ON_TIME
                      for row in published)
        return dict(channel_id=CHANNEL_ID, paused=self.paused(), current_daily_limit=PILOT_LIMIT, target_daily=DAILY_TARGET,
                    reconciled_private_uploads=[dict(row) for row in self.db.execute(
                        'SELECT video_id,media_sha256,observation IS NOT NULL AS api_observed FROM private_bindings ORDER BY video_id')],
                    approved_local_inventory=inventory, publish_ready_inventory=ready, inventory_target=INVENTORY_TARGET,
                    local_inventory_to_target=max(0,INVENTORY_TARGET-inventory),
                    to_target=max(0,INVENTORY_TARGET-ready),
                    approvals=[dict(row) for row in self.db.execute('SELECT local_date,digest,reviewer,reviewed_at FROM batches')],
                    slots=slots, unfilled=sum(row['state']=='unfilled' for row in slots), published_on_time=on_time,
                    remote_pause_review=[row['id'] for row in slots if row['state'] in ('submitting','scheduled','cancel_requested','cancelling')])

    def mark(self, slot, state, reason='', now=None):
        return self.db.execute('UPDATE slots SET state=?,reason=?,observed_at=? WHERE id=? AND state=?',
                               (state,reason,utc_text(now) if now else None,slot['id'],slot['state'])).rowcount

    def cancel(self, slot_id):
        with self.transaction():
            row = self.db.execute('SELECT * FROM slots WHERE id=?',(slot_id,)).fetchone()
            need(row and row['state'] in ('approved','submitting','scheduled','cancel_requested'), 'Slot cannot be cancelled')
            self.mark(row, 'cancelled' if row['state']=='approved' else 'cancel_requested', 'Owner requested cancellation')

    def run_once(self, backend, clock, *, public_authorized=False, slot_id=None):
        """A scheduler contract for mocked tests. The CLI provides no public authorization or live backend."""
        if not public_authorized:
            return 'public_disabled'
        now = clock()
        if self.paused():
            return 'paused'
        slot = self.db.execute("""SELECT * FROM slots WHERE state IN ('approved','submitting','scheduled')
            AND (? IS NULL OR id=?) ORDER BY CASE state WHEN 'submitting' THEN 0 WHEN 'approved' THEN 1 ELSE 2 END,
            at_utc LIMIT 1""",(slot_id,slot_id)).fetchone()
        if slot is None:
            return 'idle'
        if slot['state']=='approved' and now >= aware(slot['deadline_utc']):
            self.mark(slot, 'expired', 'Expired approval; a later release requires new review', now)
            return 'expired'
        if not slot['video_id']:
            return 'private_upload_required'
        if slot['state']=='approved' and not self.delivery_verified(slot['report_sha256']):
            return 'delivery_required'
        remote = backend.read(CHANNEL_ID, slot['video_id'])
        if remote.get('channel_id') != CHANNEL_ID or remote.get('id') != slot['video_id']:
            self.mark(slot, 'held', 'Remote identity mismatch', now)
            return 'held'
        if remote.get('visibility')=='public' and slot['state'] in ('scheduled','submitting') and now >= aware(slot['at_utc']):
            published = remote.get('published_at')
            if published and aware(slot['at_utc']) <= aware(published) <= now:
                changed = self.db.execute("""UPDATE slots SET state='published',reason='',observed_at=?,published_at=?
                    WHERE id=? AND state=?""",(utc_text(now),utc_text(aware(published)),slot['id'],slot['state'])).rowcount
                if not changed:
                    return 'halted'
                return 'published'
            self.mark(slot, 'held', 'Publication time is missing or inconsistent', now)
            return 'held'
        remote_at = remote.get('publish_at')
        if remote.get('visibility')!='private' or (remote_at is not None and remote_at != slot['at_utc']):
            self.mark(slot, 'held', 'Unexpected remote visibility or scheduled timestamp', now)
            return 'held'
        if remote_at == slot['at_utc'] and slot['state'] in ('scheduled','submitting'):
            self.mark(slot, 'scheduled', now=now)
            return 'scheduled'
        if slot['state']=='submitting' and remote_at is None and now < aware(slot['observed_at'])+RECONCILE_GRACE:
            return 'reconciling'
        if slot['state']!='approved' or remote_at is not None or not remote.get('eligible'):
            self.mark(slot, 'held', 'Remote state needs reconciliation', now)
            return 'held'
        with self.transaction():
            # The durable intent precedes transport. An interrupted request is read back, never resent automatically.
            current = self.db.execute('SELECT state FROM slots WHERE id=?',(slot['id'],)).fetchone()[0]
            now = clock()
            if self.paused() or current != 'approved' or now >= aware(slot['deadline_utc']) or now+LEAD >= aware(slot['at_utc']):
                return 'halted'
            self.mark(slot, 'submitting', now=now)
        now = clock()
        state = self.db.execute('SELECT state FROM slots WHERE id=?',(slot['id'],)).fetchone()[0]
        if self.paused() or state!='submitting' or now >= aware(slot['deadline_utc']) or now+LEAD >= aware(slot['at_utc']):
            return 'halted'
        backend.schedule(CHANNEL_ID, slot['video_id'], slot['at_utc'])
        return 'submitting'

    def delivery_verified(self, report_sha256):
        return self.db.execute("SELECT 1 FROM delivery WHERE report_sha256=? AND action='package' AND state='verified'",
                               (report_sha256,)).fetchone() is not None

    def reconcile_cancel(self, slot_id, backend, clock, *, remote_authorized=False):
        if not remote_authorized:
            return 'remote_writes_disabled'
        slot = self.db.execute('SELECT * FROM slots WHERE id=?',(slot_id,)).fetchone()
        need(slot and slot['state'] in ('cancel_requested','cancelling'), 'Slot needs a recorded cancellation request')
        remote = backend.read(CHANNEL_ID, slot['video_id'])
        now = clock()
        if (remote.get('channel_id') != CHANNEL_ID or remote.get('id') != slot['video_id'] or
                remote.get('visibility') != 'private' or remote.get('publish_at') not in (None, slot['at_utc'])):
            self.mark(slot, 'held', 'Cancellation could not confirm exact private remote state', now)
            return 'held'
        if remote.get('publish_at') is None:
            self.mark(slot, 'cancelled', now=now)
            return 'cancelled'
        if slot['state'] == 'cancel_requested' and now < aware(slot['at_utc']):
            with self.transaction():
                state = self.db.execute('SELECT state FROM slots WHERE id=?',(slot_id,)).fetchone()[0]
                if state!='cancel_requested' or clock()>=aware(slot['at_utc']):
                    return 'cancellation_needs_review'
                self.mark(slot, 'cancelling', now=now)
            backend.cancel(CHANNEL_ID, slot['video_id'], slot['at_utc'])
            return 'cancelling'
        return 'cancellation_needs_review'
