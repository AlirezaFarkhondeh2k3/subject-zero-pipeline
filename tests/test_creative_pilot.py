from contextlib import closing
from datetime import datetime, timezone
from io import BytesIO
import json
import os
import sqlite3
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'tools'))
import creative_pilot as pilot
import creative_pilot_reference as reference
import run_documentary_local as documentary
from creative_pilot_reference import make_analytics
from phase6_schedule import CHANNEL_ID, ReleaseLedger
from v74_media import canonical
from v4_cache import save
from youtube_measurement import query_plan


class CreativePilotTest(unittest.TestCase):
    def setUp(self):
        self.temp = self.enterContext(TemporaryDirectory())
        self.root = Path(self.temp)
        self.shared = self.root / 'share'
        self.archive = self.root / 'accepted'
        self.revision = 'room_archive_r001'
        self.folder = self.shared / 'incoming' / self.revision
        self.folder.mkdir(parents=True)
        self.data = json.loads((ROOT / 'docs/creative-pilot/creative.example.json').read_text('utf-8'))
        self.enterContext(patch.multiple(pilot, SHARED=self.shared, ARCHIVE=self.archive))

    def write(self, name, data):
        content = json.dumps(data).encode()
        (self.folder / name).write_bytes(content)
        return pilot.sha(content)

    def package(self, cover=None):
        if cover is not None:
            self.data['cover']['artwork'] = 'cover.png'
            (self.folder / 'cover.png').write_bytes(cover)
        files = {'creative.json': self.write('creative.json', self.data)}
        if cover is not None:
            files['cover.png'] = pilot.sha(cover)
        sha = self.write('manifest.json', dict(schema=1, package_id='room_archive', revision=1, files=files))
        self.write('READY.json', dict(manifest_sha256=sha))
        return sha

    def test_owner_hash_and_duplicate_conflict(self):
        digest = self.package()
        self.assertEqual(pilot.inspect(self.folder, self.revision)[0]['manifest_sha256'], digest)
        with self.assertRaisesRegex(ValueError, 'Owner-reviewed'):
            pilot.accept(self.revision, '0' * 64)
        self.assertFalse(self.archive.exists())
        self.assertEqual(pilot.accept(self.revision, digest)['state'], 'accepted')
        approval = self.archive / self.revision / 'approval.json'
        old = approval.read_bytes()
        self.assertEqual(pilot.accept(self.revision, digest)['state'], 'already_accepted')
        self.assertEqual(approval.read_bytes(), old)
        self.data['title_promise'] = 'Changed package'
        changed = self.package()
        with self.assertRaisesRegex(ValueError, 'already accepted'):
            pilot.accept(self.revision, changed)
        self.assertEqual(approval.read_bytes(), old)

    def test_provisional_archive_does_not_create_owner_approval(self):
        digest = self.package()
        result = pilot.accept(self.revision, digest, provisional=True)
        receipt = self.archive / 'provisional' / self.revision / 'approval.json'
        self.assertEqual(result['approval_scope'], 'provisional_local_production')
        self.assertEqual(json.loads(receipt.read_text())['manifest_sha256'], digest)
        self.assertFalse((self.archive / self.revision).exists())
        self.assertEqual(pilot.accept(self.revision, digest, provisional=True)['state'], 'already_accepted')
        self.assertEqual(pilot.accept(self.revision, digest)['state'], 'accepted')

    def test_partial_extra_or_changed_payload_is_rejected(self):
        self.package()
        (self.folder / 'READY.json').unlink()
        with self.assertRaises(FileNotFoundError):
            pilot.inspect(self.folder, self.revision)
        self.package()
        (self.folder / 'extra.txt').touch()
        with self.assertRaisesRegex(ValueError, 'Unexpected'):
            pilot.inspect(self.folder, self.revision)
        (self.folder / 'extra.txt').unlink()
        self.write('creative.json', {})
        with self.assertRaisesRegex(ValueError, 'differs from the manifest'):
            pilot.inspect(self.folder, self.revision)
        with self.assertRaises(ValueError):
            pilot.incoming('../escape')

    def test_hard_link_and_duplicate_json_keys_are_rejected(self):
        self.package()
        path = self.folder / 'creative.json'
        original = self.root / 'original.json'
        original.write_bytes(path.read_bytes())
        path.unlink()
        os.link(original, path)
        with self.assertRaisesRegex(ValueError, 'Hard-linked'):
            pilot.inspect(self.folder, self.revision)
        with self.assertRaisesRegex(ValueError, 'Duplicate JSON key'):
            pilot.decode(b'{"title": "first", "title": "second"}')

    def test_source_and_parent_anchor_must_match(self):
        self.data['shorts'][0]['source_ids'] = ['unknown']
        self.package()
        with self.assertRaisesRegex(ValueError, 'Unknown source ID'):
            pilot.inspect(self.folder, self.revision)
        self.data['shorts'][0]['source_ids'] = ['sample']
        self.data['shorts'][0]['anchor'] = 'invented anchor'
        self.package()
        with self.assertRaisesRegex(ValueError, 'quote its parent'):
            pilot.inspect(self.folder, self.revision)

    def test_cover_is_decoded_and_format_is_checked(self):
        with BytesIO() as data:
            Image.new('RGB', (640, 360)).save(data, 'PNG')
            self.package(data.getvalue())
        pilot.inspect(self.folder, self.revision)
        self.package(b'PNG filename alone')
        with self.assertRaises(OSError):
            pilot.inspect(self.folder, self.revision)

    def test_documentary_final_inherits_reviewed_codex_cover_and_rejects_changed_bytes(self):
        cover = self.root / 'thumb.png'
        Image.new('RGB', (640, 360)).save(cover)
        preview = (self.root / 'preview.json').resolve()
        save(preview, {'media': {'sha256': 'reviewed-media'}})
        package = self.root / 'package.json'
        with patch.multiple(documentary, ROOT=self.root), patch.object(documentary, 'batch', return_value=[{'id': 'test'}]), \
                patch.object(documentary, 'render') as render, patch.object(documentary, 'prepare') as prepare, \
                patch.object(documentary, 'require_current_picture'), \
                patch.object(documentary, 'review_for', side_effect=[preview] * 4):
            documentary.production([preview], [], package_only=True, cover_path=cover)
            artwork = prepare.call_args.kwargs['cover_artwork']
            self.assertEqual(artwork['sha256'], pilot.sha(cover.read_bytes()))
            save(package, {'state': 'local_preview_review', 'parent_review': documentary.file_entry(preview, self.root),
                           'cover_draft': {'origin': 'codex', 'artifact': artwork}})
            documentary.production([preview], [], preview_package=package)
            self.assertEqual(prepare.call_args.kwargs['cover_artwork'], artwork)
            render.assert_called_once_with(preview, '--final', 'reviewed-media')
            render.reset_mock()
            Image.new('RGB', (640, 360), 'red').save(cover)
            with self.assertRaisesRegex(ValueError, 'Artifact missing or changed'):
                documentary.production([preview], [], preview_package=package)
            render.assert_not_called()

    def test_analytics_has_coverage_and_removes_old_data_after_consent_removed(self):
        location = self.root / 'analytics'
        location.mkdir()
        database = self.root / 'absent.sqlite3'
        now = datetime(2026, 11, 28, 15, tzinfo=timezone.utc)
        vault = location / 'analytics.dpapi'
        vault.touch()
        cache = location / 'analytics-channel-latest.json'
        cache.write_text(json.dumps({
            'observed_at_utc': '2026-11-26T15:00:00+00:00',
            'query': {'startDate': '2026-10-29', 'endDate': '2026-11-25'},
            'response': {
                'columnHeaders': [{'name': name} for name in ('day', 'views', 'engagedViews', 'estimatedMinutesWatched')],
                'rows': [['2026-11-24', 0, None, 1.25]],
            },
        }))
        latest = make_analytics(location, database, now)
        baseline = latest['channel_baseline']
        self.assertEqual(baseline['state'], 'partial')
        self.assertTrue(baseline['refresh_due'])
        self.assertEqual(baseline['observed_metrics'], {'views': '0', 'watch_time_minutes': '1.25'})
        self.assertEqual(baseline['missing_values'], ['engagedViews'])
        self.assertEqual(latest['release_cohorts']['english_shorts'], [])
        vault.unlink()
        latest = make_analytics(location, database, now)
        self.assertEqual(latest['channel_baseline']['state'], 'unavailable')
        self.assertNotIn('observed_metrics', latest['channel_baseline'])


    def test_release_export_checks_english_binding_and_separates_windows(self):
        database = self.root / 'release.sqlite3'
        location = self.root / 'windows'
        published = '2026-11-25T15:00:00+00:00'
        now = datetime(2026, 11, 28, 16, tzinfo=timezone.utc)
        video = 'testshort12'
        report, media = 'a' * 64, 'b' * 64
        release = dict(video_id=video, published_at=published, report_sha256=report, media_sha256=media)
        package = dict(report_sha256=report, final_media_sha256=media, metadata_draft=dict(language='en-US'))
        path = 'cache/youtube_skills/packages/edition.json'
        save(self.root / path, package)
        record = dict(channel_id=CHANNEL_ID, episode_id='edition', package_path=path,
                      package_sha256=canonical(package), report_sha256=report, media_sha256=media)
        with closing(sqlite3.connect(database)) as db, db:
            ReleaseLedger(db).register(record)
            db.execute('UPDATE inventory SET video_id=?', (video,))
            db.execute("INSERT INTO batches VALUES('2026-11-25','digest','{}','Owner',?)", (published,))
            db.execute("""INSERT INTO slots(day,at_utc,deadline_utc,report_sha256,video_id,state,published_at)
                       VALUES('2026-11-25',?,?,?,?,'published',?)""",
                       (published, published, report, video, published))
        plan = query_plan(video, datetime.fromisoformat(published), '72h')
        save(location / 'analytics-release-windows' / f'{video}_72h.json', dict(
            release=release, window='72h', query=plan['query'], observed_at_utc=now.isoformat(), response={
                'columnHeaders': [{'name': name} for name in ('day', 'views', 'engagedViews', 'estimatedMinutesWatched')],
                'rows': [['2026-11-26', 12, 5, 2]],
            }))
        with patch.object(reference, 'ROOT', self.root):
            cohorts = reference.release_summary(location, database, now)
            windows = cohorts['english_shorts'][0]['windows']
            self.assertEqual(windows['72h']['state'], 'partial')
            self.assertEqual(windows['72h']['observed_metrics']['engaged_views'], '5')
            self.assertEqual(windows['7d']['state'], 'not_due')
            package['metadata_draft']['language'] = 'fa'
            save(self.root / path, package)
            self.assertEqual(reference.release_summary(location, database, now)['unclassified_published_count'], 1)


if __name__ == '__main__':
    unittest.main()
