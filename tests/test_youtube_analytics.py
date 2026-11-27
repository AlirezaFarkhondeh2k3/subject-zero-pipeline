from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock, patch
from urllib.parse import parse_qs, urlsplit

import collect_youtube_analytics
from phase6_schedule import CHANNEL_ID
from youtube_analytics import ANALYTICS_SCOPES, authorize_analytics, channel_snapshot, fetch_report
from youtube_api import APIError, Response
from youtube_measurement import ADDITIVE
from youtube_oauth import SCOPES, refresh


class AnalyticsTests(unittest.TestCase):
    @staticmethod
    def response(status, body):
        return Response(status, {}, json.dumps(body).encode())

    def test_analytics_consent_uses_a_separate_read_only_vault(self):
        location = Path('profile')
        credential = dict(client_id='test', client_secret='secret', refresh_token='upload-refresh')
        with (patch('youtube_analytics.Vault') as vault, patch('youtube_analytics.YouTube') as api,
              patch('youtube_analytics.authorize', return_value=({'refresh_token': 'analytics-refresh'}, 'access')) as consent):
            vault.return_value.load.return_value = credential
            authorize_analytics(location)
        self.assertEqual([call.args[0].name for call in vault.call_args_list], ['oauth.dpapi', 'analytics.dpapi'])
        consent.assert_called_once_with({'client_id': 'test', 'client_secret': 'secret'},
                                        scopes=ANALYTICS_SCOPES, exact=True)
        api.return_value.channel.assert_called_once_with(CHANNEL_ID)
        vault.return_value.save.assert_called_once_with({'refresh_token': 'analytics-refresh'})

    def test_exact_analytics_refresh_rejects_upload_scope(self):
        credential = dict(client_id='test', client_secret='secret', refresh_token='analytics-refresh')
        result = dict(token_type='Bearer', access_token='access', scope=' '.join(ANALYTICS_SCOPES))
        self.assertEqual(refresh(credential, lambda *_: self.response(200, result),
                                 scopes=ANALYTICS_SCOPES, exact=True), 'access')
        result['scope'] += ' ' + SCOPES[1]
        with self.assertRaisesRegex(APIError, 'scopes_missing'):
            refresh(credential, lambda *_: self.response(200, result), scopes=ANALYTICS_SCOPES, exact=True)

    def test_channel_probe_identifies_disabled_service_and_checks_channel(self):
        api = Mock()
        api.request.return_value = self.response(403, {'error': {'details': [{'reason': 'SERVICE_DISABLED'}]}})
        with self.assertRaisesRegex(APIError, 'analytics_api_disabled'):
            fetch_report(api, {'ids': 'channel==' + CHANNEL_ID})
        self.assertEqual(api.request.call_args.args[0], 'GET')
        with self.assertRaisesRegex(ValueError, 'pinned SUBJECT ZERO'):
            fetch_report(api, {'ids': 'channel==MINE'})
        api.request.assert_called_once()

    def test_channel_snapshot_caches_and_clears_after_missing_credential(self):
        with TemporaryDirectory() as directory:
            location = Path(directory)
            credential = location / 'analytics.dpapi'
            credential.touch()
            now = datetime(2026, 11, 27, 17, tzinfo=timezone.utc)
            api = Mock()
            api.request.return_value = self.response(200, {
                'columnHeaders': [{'name': key} for key in ('day', *ADDITIVE)],
                'rows': [['2026-11-26', 0, 0, 0]],
            })
            open_api = Mock(return_value=api)
            first = channel_snapshot(location, clock=lambda: now, open_api=open_api)
            result = channel_snapshot(location, clock=lambda: now + timedelta(minutes=1), open_api=open_api)
            query = parse_qs(urlsplit(api.request.call_args.args[1]).query)
            self.assertEqual(query['endDate'], ['2026-11-26'])
            self.assertEqual(first['observed_days'], 1)
            self.assertEqual(first['metrics'], {})
            self.assertEqual(first['observed_metrics'], {'views': '0', 'engaged_views': '0', 'watch_time_minutes': '0'})
            self.assertEqual(first['latest_observed_day'], '2026-11-26')
            self.assertTrue(result.pop('cached'))
            self.assertFalse(first.pop('cached'))
            self.assertEqual(result, first)
            api.channel.assert_called_once_with(CHANNEL_ID)
            open_api.assert_called_once_with(location)
            credential.unlink()
            with self.assertRaisesRegex(APIError, 'google_consent_required'):
                channel_snapshot(location, clock=lambda: now, open_api=open_api)
            self.assertFalse(Path(first['path']).exists())
