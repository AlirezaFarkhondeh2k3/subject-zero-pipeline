from contextlib import closing
from hashlib import sha256
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock, patch

import phase6
from phase6_private import advance_private, attach_private, saved_private
from phase6_schedule import ReleaseLedger
from test_youtube_trial import Server
from youtube_api import YouTube


class Phase6PrivateTests(unittest.TestCase):
    def test_independent_durable_uploads_and_duplicate_guard(self):
        with (TemporaryDirectory() as work, TemporaryDirectory() as profile,
              closing(sqlite3.connect(':memory:', isolation_level=None)) as db):
            root, location = Path(work).resolve(), Path(profile).resolve()
            ledger = ReleaseLedger(db)
            for index in (1, 2):
                content = str(index).encode()
                media = root / f'{index}.mp4'
                media.write_bytes(content)
                digest = sha256(content).hexdigest()
                approval = dict(report=dict(release_sha256=str(index)*64, final_media_sha256=digest,
                                            media=dict(path=media.name, size=len(content), sha256=digest)),
                                report_sha256=str(index+2)*64,
                                intake=dict(metadata=dict(title='Title', description='Story', tags=['approved'],
                                                          category_id='1', language='en', made_for_kids=False),
                                            synthetic_disclosure=dict(decision='required')))
                server = Server(content)
                factory = Mock(return_value=YouTube('mock', transport=server))
                record = dict(report_sha256=approval['report_sha256'], media_sha256=digest,
                              package_sha256='a'*64, episode_id=f'episode-{index}', channel_id=phase6.CHANNEL_ID)
                if index == 1:
                    ledger.register(record)
                    with self.assertRaisesRegex(ValueError, 'different approval'):
                        advance_private(root, ledger, location, dict(approval, report_sha256='f'*64),
                                        api_factory=factory)
                    factory.assert_not_called()
                with patch('phase6_private.dpapi', side_effect=lambda data, **_: data):
                    first = advance_private(root, ledger, location, approval, api_factory=factory)
                    second = advance_private(root, ledger, location, approval, api_factory=factory)
                self.assertEqual(first['state'], 'verified')
                self.assertEqual(first, second)
                self.assertIs(first['inventory_linked'], index == 1)
                self.assertTrue((location/'phase6-uploads'/f'{digest}.sqlite3').is_file())
                factory.assert_called_once()
                self.assertEqual(sum(call[0]=='POST' for call in server.calls), 1)
                if index == 1:
                    video_id = ledger.db.execute('SELECT video_id FROM inventory').fetchone()[0]
                    self.assertEqual(video_id, first['video_id'])
                    self.assertFalse(ledger.delivery_verified(approval['report_sha256']))
            ledger.bind_private_receipt([dict(video_id='existing001', media_sha256=digest, approval_sha256='b'*64)],
                                        'c'*64)
            factory.reset_mock()
            with self.assertRaisesRegex(ValueError, 'already has a YouTube delivery'):
                advance_private(root, ledger, location, approval, api_factory=factory)
            factory.assert_not_called()

    def test_late_local_link_rejects_unverified_or_mismatched_approval(self):
        with (TemporaryDirectory() as work, TemporaryDirectory() as profile,
              closing(sqlite3.connect(':memory:', isolation_level=None)) as db):
            root, location = Path(work).resolve(), Path(profile).resolve()
            ledger = ReleaseLedger(db)
            content = b'new media'
            media = root / 'approved.mp4'
            media.write_bytes(content)
            digest = sha256(content).hexdigest()
            approval = dict(report=dict(release_sha256='a'*64, final_media_sha256=digest,
                                        media=dict(path=media.name, size=len(content), sha256=digest)),
                            report_sha256='b'*64,
                            intake=dict(metadata=dict(title='Title', description='Story', tags=['approved'],
                                                      category_id='1', language='en', made_for_kids=False),
                                        synthetic_disclosure=dict(decision='required')))
            server = Server(content)
            with patch('phase6_private.dpapi', side_effect=lambda data, **_: data):
                result = advance_private(root, ledger, location, approval,
                                         api_factory=lambda: YouTube('mock', transport=server))
            self.assertFalse(result['inventory_linked'])
            journal = saved_private(location, digest)
            ledger.register(dict(report_sha256='b'*64, media_sha256=digest, package_sha256='c'*64,
                                 episode_id='late-package', channel_id=phase6.CHANNEL_ID))
            with self.assertRaisesRegex(ValueError, 'verified private upload journal'):
                attach_private(ledger, dict(journal, state='processing'), require_inventory=True)
            with self.assertRaisesRegex(ValueError, 'different approval'):
                attach_private(ledger, dict(journal, report_sha256='d'*64), require_inventory=True)
            self.assertTrue(attach_private(ledger, journal, require_inventory=True))
            self.assertTrue(attach_private(ledger, journal, require_inventory=True))
            self.assertFalse(ledger.delivery_verified(approval['report_sha256']))
            self.assertTrue(ledger.paused())

    def test_legacy_claim_checks_before_credentials_or_journal(self):
        with (TemporaryDirectory() as work, TemporaryDirectory() as profile,
              closing(sqlite3.connect(':memory:', isolation_level=None)) as db):
            root, location = Path(work).resolve(), Path(profile).resolve()
            ledger = ReleaseLedger(db)
            digest = 'a'*64
            with closing(sqlite3.connect(location/'phase5.sqlite3', isolation_level=None)) as legacy:
                legacy.execute('CREATE TABLE trial (channel_id, media_sha256, release_sha256)')
                legacy.execute('INSERT INTO trial VALUES(?,?,?)', (phase6.CHANNEL_ID, digest, 'b'*64))
            factory = Mock()
            approval = dict(report=dict(final_media_sha256=digest, release_sha256='b'*64, media={'sha256':digest}))
            with self.assertRaisesRegex(ValueError, 'private trial already owns'):
                advance_private(root, ledger, location, approval, api_factory=factory)
            factory.assert_not_called()
            self.assertFalse((location/'phase6-uploads').exists())
