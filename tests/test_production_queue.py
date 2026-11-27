from contextlib import closing
from datetime import datetime, timedelta, timezone
from pathlib import Path
import json
import sqlite3
import subprocess
import sys
import tempfile
import unittest

from test_v74_contract import ROOT
from production_queue import Deferred, Queue, validate_intent
from v4_cache import save
from v74_media import canonical


class Adapter:
    def __init__(self, target, revision, stage='run_preview'):
        self.target, self.revision, self.stage = target, revision, stage
        self.calls = []
        self.exit_code = 0
        self.next_stage = 'approve_preview'
        self.ambiguous = False
        self.note = None

    def status(self, path):
        return dict(episode=str(self.target), brief_sha256=self.revision, story_sha256='b'*64,
                    direction_sha256='c'*64, next=self.stage, evidence_note=self.note,
                    run={'state': 'interrupted'}, release=str(self.target/'release.json'), final_review_sha256='d'*64)

    def check_ownership(self, job):
        if self.ambiguous:
            raise Deferred('ambiguous writer')

    preflight = check_ownership

    def run(self, path, job, stage, attempt, renew):
        self.calls.append((stage, attempt))
        renew()
        self.stage = self.next_stage
        return self.exit_code, 1.0


class QueueTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.path = self.root/'stories/brief.json'
        self.brief = {'id': 'case', 'schema': 2}
        save(self.path, self.brief)
        self.now = datetime(2026, 11, 27, tzinfo=timezone.utc)
        self.db = self.root/'queue.sqlite3'
        self.q = Queue(self.root, self.db, lambda: self.now)
        self.addCleanup(self.q.db.close)
        self.intent = dict(schema=1, episode_id='case', brief_path='stories/brief.json',
                           brief_sha256=canonical(self.brief), due_at_utc='2026-11-27T00:00:00Z')
        self.q.enqueue(self.intent)
        self.target = self.root/'output/episodes/case'/self.intent['brief_sha256']
        self.a = Adapter(self.target, self.intent['brief_sha256'])

    def expire(self):
        self.now += timedelta(seconds=121)

    def test_idempotent_enqueue_and_active_revision(self):
        self.assertEqual(self.q.enqueue(self.intent), 1)
        self.brief['extra'] = True
        save(self.path, self.brief)
        with self.assertRaises(sqlite3.IntegrityError):
            self.q.enqueue(dict(self.intent, brief_sha256=canonical(self.brief)))

    def test_invalid_paths_and_changed_digest(self):
        for path in ('../brief.json', 'stories/../brief.json', 'stories/brief.json:stream', 'stories\\brief.json'):
            with self.subTest(path=path), self.assertRaises(ValueError):
                validate_intent(self.root, dict(self.intent, brief_path=path))
        save(self.path, dict(self.brief, extra='changed'))
        self.assertEqual(self.q.run_once(self.a)['result'], 'blocked')
        self.assertEqual(self.a.calls, [])

    def test_two_connections_and_lost_token(self):
        first, _ = self.q.claim()
        other = Queue(self.root, self.db, lambda: self.now)
        with closing(other.db):
            self.assertEqual(other.claim(), (None, False))
            self.expire()
            later, recovered = other.claim()
            self.assertTrue(recovered)
            self.assertNotEqual(first['lease_token'], later['lease_token'])
            with self.assertRaisesRegex(RuntimeError, 'lease lost'):
                self.q.renew(first)

    def test_due_time_and_lease_across_repeated_local_hour(self):
        before = datetime.fromisoformat('2026-10-25T02:30:00+02:00')
        after = datetime.fromisoformat('2026-10-25T02:30:00+01:00')
        self.now = before
        queue = Queue(self.root, self.root/'clock.sqlite3', lambda: self.now)
        with closing(queue.db):
            queue.enqueue(dict(self.intent, due_at_utc='2026-10-25T01:30:00Z'))
            self.assertEqual(queue.claim(), (None, False))
            self.now = after
            first, recovered = queue.claim()
            self.assertFalse(recovered)
            self.assertEqual(first['id'], 1)
            self.now = before
            self.assertEqual(queue.claim(), (None, False))
            self.now = after + timedelta(seconds=121)
            later, recovered = queue.claim()
            self.assertTrue(recovered)
            self.assertNotEqual(first['lease_token'], later['lease_token'])

    def test_review_and_pause_do_not_reserve(self):
        self.q.pause(True)
        self.assertEqual(self.q.run_once(self.a)['result'], 'paused')
        self.q.pause(False)
        self.a.stage = 'approve_story'
        self.assertEqual(self.q.run_once(self.a)['result'], 'waiting_review')
        self.assertEqual(self.q.db.execute('SELECT count(*) FROM attempts').fetchone()[0], 0)

    def test_pause_before_reservation(self):
        self.a.preflight = lambda job: self.q.pause(True)
        self.assertEqual(self.q.run_once(self.a)['result'], 'paused')
        self.assertEqual(self.a.calls, [])

    def test_resource_deferral_does_not_consume_attempt(self):
        self.a.ambiguous = True
        self.assertEqual(self.q.run_once(self.a)['result'], 'retry_wait')
        self.assertFalse(self.q.db.execute('SELECT 1 FROM attempts').fetchone())
        self.assertEqual(self.a.calls, [])

    def test_cold_preview_and_review_verified_atomically(self):
        self.assertEqual(self.q.run_once(self.a, inspect_only=True)['result'], 'advanced')
        self.assertEqual(self.a.calls, [])
        self.expire()
        self.assertEqual(self.q.run_once(self.a)['result'], 'waiting_review')
        self.assertEqual(self.a.calls, [('run_preview', 1)])
        self.assertEqual(self.q.db.execute('SELECT result,exit_code FROM attempts').fetchone()[:], ('waiting_review', 0))

    def test_integrity_error_never_dispatches(self):
        self.a.note = 'Preview pointer is corrupt'
        self.assertEqual(self.q.run_once(self.a)['result'], 'blocked')
        self.assertEqual(self.a.calls, [])

    def test_real_process_exit_then_reconciliation(self):
        code = '''import os, sys
from pathlib import Path
from datetime import datetime
from production_queue import Queue
q = Queue(Path(sys.argv[1]),Path(sys.argv[2]),lambda:datetime.fromisoformat(sys.argv[3]))
j, _ = q.claim()
q.begin(j,'run_preview')
os._exit(19)
'''
        # Isolated child with a harmless committed reservation and abrupt process exit.
        bootstrap = f'import sys; sys.path.insert(0, {str(ROOT/"engine")!r});\n' + code
        child = subprocess.run([sys.executable, '-B', '-c', bootstrap, str(self.root), str(self.db), self.now.isoformat()], timeout=15)
        self.assertEqual(child.returncode, 19)
        self.expire()
        self.a.ambiguous = True
        self.assertEqual(self.q.run_once(self.a)['result'], 'blocked')
        self.assertIsNone(self.q.db.execute('SELECT finished_at_utc FROM attempts').fetchone()[0])
        self.expire()
        self.a.ambiguous = False
        self.a.stage = 'approve_preview'
        self.assertEqual(self.q.run_once(self.a)['result'], 'waiting_review')
        self.assertEqual(self.a.calls, [])
        self.assertIsNotNone(self.q.db.execute('SELECT finished_at_utc FROM attempts').fetchone()[0])

    def test_unchanged_stage_after_crash_blocks_unknown_failure(self):
        job, _ = self.q.claim()
        self.q.begin(job, 'run_preview')
        self.expire()
        self.assertEqual(self.q.run_once(self.a)['result'], 'blocked')
        self.assertEqual(self.a.calls, [])

    def test_capped_confirmed_interruptions(self):
        self.a.next_stage = 'run_preview'
        self.a.exit_code = 130
        for expected in ('retry_wait', 'retry_wait', 'blocked'):
            self.assertEqual(self.q.run_once(self.a)['result'], expected)
            self.expire()
        self.assertEqual(len(self.a.calls), 3)

    def test_ready_requires_evidence_and_never_rerenders(self):
        self.a.stage = 'ready_for_local_export'
        save(self.target/'release.json', {'schema': 1})
        self.assertEqual(self.q.run_once(self.a)['result'], 'ready')
        self.assertEqual(self.a.calls, [])

    def test_sqlite_backup_and_version_refusal(self):
        backup = self.root/'restored.sqlite3'
        with closing(sqlite3.connect(backup)) as copy:
            self.q.db.backup(copy)
            self.assertEqual(copy.execute('PRAGMA integrity_check').fetchone()[0], 'ok')
        restored = Queue(self.root, backup)
        with closing(restored.db):
            self.assertEqual(restored.db.execute('SELECT brief_sha256 FROM jobs').fetchone()[0], self.intent['brief_sha256'])
            restored.db.execute('PRAGMA user_version=2')
        with self.assertRaisesRegex(ValueError, 'Unsupported queue schema'):
            Queue(self.root, backup)
