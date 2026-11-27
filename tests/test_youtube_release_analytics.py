from contextlib import closing
from datetime import datetime, timedelta
import json
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock

import collect_youtube_analytics
from phase6_schedule import CHANNEL_ID, ReleaseLedger
from youtube_api import Response
from youtube_measurement import ADDITIVE
from youtube_release_analytics import collect_release_windows


PUBLISHED = '2026-11-20T20:00:00Z'
DUE = datetime.fromisoformat(PUBLISHED) + timedelta(hours=72)
VIDEO = 'testVideo01'


class ReleaseAnalyticsTests(unittest.TestCase):
    def setUp(self):
        scratch = TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.location = Path(scratch.name)
        (self.location / 'analytics.dpapi').touch()
        self.db = self.location / 'ledger.sqlite3'
        with closing(sqlite3.connect(self.db, isolation_level=None)) as db:
            ledger = ReleaseLedger(db)
            ledger.register(dict(report_sha256='a'*64, media_sha256='b'*64, package_sha256='c'*64,
                                 episode_id='release', channel_id=CHANNEL_ID))
            ledger.link_private(dict(state='verified', channel_id=CHANNEL_ID, video_id=VIDEO,
                                     offset=1, size=1, report_sha256='a'*64, media_sha256='b'*64))
            db.execute("INSERT INTO batches VALUES('2026-11-20','test','{}','owner',?)", (PUBLISHED,))
            db.execute("""INSERT INTO slots(day,at_utc,deadline_utc,report_sha256,video_id,state)
                VALUES('2026-11-20', '2026-11-20T20:00:00Z','2026-11-20T19:30:00Z',?,?,'approved')""", ('a'*64, VIDEO))
        self.api = Mock()
        self.api.video.return_value = dict(id=VIDEO, snippet=dict(channelId=CHANNEL_ID, publishedAt=PUBLISHED),
                                          status=dict(privacyStatus='public'))
        self.open_api = Mock(return_value=self.api)
        self.path = self.location / 'analytics-release-windows' / f'{VIDEO}_72h.json'

    def mark_published(self):
        with closing(sqlite3.connect(self.db, isolation_level=None)) as db:
            db.execute("UPDATE slots SET state='published',published_at=?", (PUBLISHED,))

    def report(self, *days):
        report = dict(columnHeaders=[{'name': key} for key in ('day', *ADDITIVE)],
                      rows=[[day, 10, 5, 2] for day in days])
        self.api.request.return_value = Response(200, {}, json.dumps(report).encode())

    def collect(self, time=DUE):
        return collect_release_windows(self.location, self.db, now=time, open_api=self.open_api)

    def test_private_or_not_due_skips_credentials(self):
        self.assertEqual(self.collect()['published_releases'], 0)
        self.mark_published()
        self.assertEqual(self.collect(DUE - timedelta(seconds=1))['queried'], 0)
        self.open_api.assert_not_called()

    def test_wrong_current_visibility_never_requests_analytics(self):
        self.mark_published()
        self.api.video.return_value['status']['privacyStatus'] = 'private'
        self.assertEqual(self.collect()['held_video_ids'], [VIDEO])
        self.api.video.return_value['status']['privacyStatus'] = 'public'
        self.api.video.return_value['snippet']['publishedAt'] = '2026-11-20T20:00:01Z'
        self.assertEqual(self.collect()['held_video_ids'], [VIDEO])
        self.api.request.assert_not_called()
        self.assertFalse(self.path.exists())

    def test_retries_partial_once_daily_then_keeps_complete_window(self):
        self.mark_published()
        self.report('2026-11-20', '2026-11-21')
        self.assertEqual(self.collect()['pending'], [f'{VIDEO}_72h'])
        self.assertEqual(self.collect(DUE + timedelta(hours=1))['queried'], 0)
        self.report('2026-11-20', '2026-11-21', '2026-11-22')
        self.assertEqual(self.collect(DUE + timedelta(days=1))['complete'], [f'{VIDEO}_72h'])
        record = json.loads(self.path.read_bytes())
        self.assertEqual(record['summary']['metrics']['engaged_views'], '15')
        self.assertEqual(record['release']['media_sha256'], 'b'*64)
        self.assertEqual(self.collect(DUE + timedelta(days=2))['queried'], 0)
        self.assertEqual(self.api.request.call_count, 2)
        self.assertTrue(all(call.args[0] == 'GET' for call in self.api.request.call_args_list))
