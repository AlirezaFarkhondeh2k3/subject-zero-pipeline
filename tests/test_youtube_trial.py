import base64
from contextlib import closing
from datetime import datetime, timezone
from hashlib import sha256
import json
import os
from pathlib import Path
import sqlite3
import tempfile
from threading import Thread
import unittest
from unittest.mock import patch
from urllib.error import HTTPError, URLError
from urllib.parse import parse_qs, urlencode, urlsplit
from urllib.request import urlopen

import youtube_trial as cli
from youtube_api import APIError, Response, UPLOAD_API, YouTube, retry_seconds, session_url
from youtube_oauth import SCOPES, authorize, dpapi, refresh
from youtube_private import Upload


VIDEO = 'testVideo01'
SESSION = UPLOAD_API + '?upload_id=test-session-secret'


def response(status=200, body=None, **headers):
    return Response(status, headers, json.dumps(body).encode('utf8') if body is not None else b'')


class Server:
    def __init__(self, content):
        self.content = content
        self.offset = 0
        self.metadata = None
        self.calls = []
        self.channel = cli.CHANNEL_ID
        self.lost_at = None
        self.expired = False
        self.match = True
        self.processing = False
        self.privacy = 'private'
        self.owner_fields = True
        self.audience = False
        self.disclosure = True
        self.error = None
        self.missing_private = False

    def __call__(self, method, url, headers, body):
        parts = urlsplit(url)
        query = parse_qs(parts.query)
        resource = parts.path.rsplit('/', 1)[-1]
        self.calls.append((method, resource, headers.get('Content-Range')))
        assert headers['Authorization'] == 'Bearer mock'
        if resource == 'channels':
            assert query['mine'] == ['true']
            return response(body={'items': [{'id': self.channel, 'contentDetails': {'relatedPlaylists': {'uploads': 'uploads'}}}]})
        if resource == 'videoCategories':
            return response(body={'items': [{'id': '1', 'snippet': {'assignable': True}}]})
        if resource == 'playlistItems':
            items = [{'contentDetails': {'videoId': VIDEO}}] if self.match and self.offset == len(self.content) else []
            return response(body={'items': items})
        if method == 'GET':
            assert resource == 'videos'
            snippet = dict(**self.metadata['snippet'], channelId=self.channel)
            status = dict(self.metadata['status'], privacyStatus=self.privacy, uploadStatus='uploaded' if self.processing else 'processed')
            status['selfDeclaredMadeForKids'] = self.audience
            status['containsSyntheticMedia'] = self.disclosure
            if self.audience is None:
                status.pop('selfDeclaredMadeForKids')
            if not self.owner_fields:
                status.pop('containsSyntheticMedia')
            if self.missing_private:
                status.pop('privacyStatus')
            return response(body={'items': [{'id': VIDEO, 'snippet': snippet, 'status': status,
                                'processingDetails': {'processingStatus': 'processing' if self.processing else 'succeeded'}}]})
        if method == 'POST':
            self.metadata = json.loads(body)
            assert self.metadata['status']['privacyStatus'] == 'private' and 'publishAt' not in self.metadata['status']
            assert int(headers['X-Upload-Content-Length']) == len(self.content)
            return response(location=SESSION)
        assert url == SESSION
        if self.error:
            return self.error
        byte_range = headers['Content-Range']
        if byte_range.startswith('bytes */'):
            if self.expired:
                return response(404)
            return self.progress()
        begin, end = byte_range.split(' ')[1].split('/')[0].split('-')
        assert int(begin) == self.offset
        assert body == self.content[self.offset:int(end)+1]
        self.offset = int(end) + 1
        if self.offset == self.lost_at:
            self.lost_at = None
            raise APIError('transport_unavailable', 'retry')
        return self.progress()

    def progress(self):
        if self.offset == len(self.content):
            return response(201, {'id': VIDEO})
        if self.offset:
            return response(308, range=f'bytes=0-{self.offset-1}')
        return response(308)


class PrivateTrial(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.media = self.root/'final.mp4'
        self.content = b'123456789ABC'
        self.media.write_bytes(self.content)
        self.now = 100000.0
        self.server = Server(self.content)
        self.api = YouTube('mock', transport=self.server)
        self.approval = dict(report=dict(release_sha256='a'*64, final_media_sha256=sha256(self.content).hexdigest(),
                                         media={'size':len(self.content)}), report_sha256='c'*64,
            intake=dict(metadata=dict(title='Story', description='Fiction.', tags=['film'], category_id='1',
                                       language='en', made_for_kids=False), synthetic_disclosure={'decision':'required'}))
        self.enterContext(patch('youtube_private.CHUNK_SIZE', 4))

    def advance(self, approval=None, **kwargs):
        with closing(sqlite3.connect(self.root/'trial.sqlite3', isolation_level=None)) as db:
            upload = Upload(db, lambda data: data[::-1], lambda data: data[::-1])
            return upload.advance(approval or self.approval, self.media, cli.CHANNEL_ID, self.api, clock=lambda:self.now, **kwargs)

    def starts(self):
        return sum(method == 'POST' for method, _, _ in self.server.calls)

    def reverify(self, *, video_id=VIDEO, evidence=None):
        with closing(sqlite3.connect(self.root/'trial.sqlite3', isolation_level=None)) as db:
            return Upload(db, bytes, bytes).reverify(self.approval, cli.CHANNEL_ID, video_id, self.api,
                                                    evidence=evidence, clock=lambda:self.now)

    def studio_evidence(self):
        return dict(schema=1, source='youtube_studio', channel_id=cli.CHANNEL_ID, video_id=VIDEO,
                    report_sha256=self.approval['report_sha256'], media_sha256=self.approval['report']['final_media_sha256'],
                    url=f'https://studio.youtube.com/video/{VIDEO}/edit', observer='fixture operator',
                    containsSyntheticMedia=True, observed_at_utc=datetime.fromtimestamp(self.now, timezone.utc).isoformat())

    def test_private_processing_and_reopen_reuse_same_video(self):
        self.server.processing = True
        result = self.advance()
        self.assertEqual((result['state'], result['video_id']), ('processing', VIDEO))
        self.server.processing = False
        self.now += 61
        result = self.advance()
        self.assertEqual((result['state'], result['video_id']), ('verified', VIDEO))
        self.assertEqual(self.advance()['video_id'], VIDEO)
        self.assertEqual(self.starts(), 1)
        self.assertEqual(self.server.metadata['status'], dict(privacyStatus='private', selfDeclaredMadeForKids=False, containsSyntheticMedia=True))
        with self.assertRaisesRegex(APIError, 'already_bound'):
            self.advance(dict(self.approval, report_sha256='0'*64))

    def test_lost_chunk_resumes_at_server_offset(self):
        self.server.lost_at = 4
        result = self.advance()
        self.assertEqual((result['state'], result['offset']), ('retry_wait', 0))
        self.assertNotIn('session', result)
        calls = list(self.server.calls)
        self.assertEqual(self.advance()['state'], 'retry_wait')
        self.assertEqual(self.server.calls, calls)
        self.now += 31
        self.assertEqual(self.advance()['state'], 'verified')
        self.assertIn(('PUT','videos','bytes */12'), self.server.calls)
        self.assertEqual(sum(value == 'bytes 0-3/12' for _, _, value in self.server.calls), 1)
        self.assertEqual(self.starts(), 1)

    def test_fresh_ledger_checks_existing_release_marker_before_insert(self):
        self.assertEqual(self.advance()['video_id'], VIDEO)
        with closing(sqlite3.connect(self.root/'restored.sqlite3', isolation_level=None)) as db:
            result = Upload(db, bytes, bytes).advance(self.approval, self.media, cli.CHANNEL_ID, self.api)
        self.assertEqual((result['state'], result['video_id']), ('verified', VIDEO))
        self.assertEqual(self.starts(), 1)

    def test_lost_final_response_recovers_id_from_session(self):
        self.server.lost_at = 12
        self.assertEqual(self.advance()['state'], 'retry_wait')
        self.now += 31
        self.assertEqual(self.advance()['video_id'], VIDEO)
        self.assertEqual(self.starts(), 1)

    def test_expired_session_never_reinserts_and_reconciles_marker(self):
        self.server.lost_at = 12
        self.assertEqual(self.advance()['state'], 'retry_wait')
        self.now += 31
        self.server.expired = True
        self.assertEqual(self.advance()['state'], 'needs_reconciliation')
        self.server.match = False
        self.assertEqual(self.advance()['detail'], 'remote_completion_unconfirmed')
        self.now += 61
        self.server.match = True
        self.assertEqual(self.advance()['video_id'], VIDEO)
        self.assertEqual(self.starts(), 1)

    def test_wrong_channel_auth_required_before_insert(self):
        self.server.channel = 'UC' + 'x'*22
        self.assertEqual(self.advance()['state'], 'auth_required')
        self.assertEqual(self.starts(), 0)
        self.server.channel = cli.CHANNEL_ID
        self.assertEqual(self.advance()['state'], 'verified')

    def test_quota_and_rate_limit_wait_then_hold(self):
        self.server.error = response(429, **{'retry-after':'120'})
        first = self.advance()
        self.assertEqual((first['state'],first['next_at']), ('retry_wait', self.now + 120))
        self.now += 121
        self.server.error = response(503)
        self.assertEqual(self.advance()['failures'], 2)
        self.now += 61
        self.server.error = response(403, dict(error=dict(errors=[dict(reason='quotaExceeded')])))
        third = self.advance()
        self.assertEqual((third['state'],third['next_at']), ('operator_review', self.now + 86400))
        self.now += 86401
        self.server.error = None
        self.assertEqual(self.advance()['state'], 'operator_review')
        self.assertEqual(self.advance(retry_held=True)['state'], 'verified')
        self.assertEqual(self.starts(), 1)

    def test_missing_private_is_blocking(self):
        self.server.missing_private = True
        result = self.advance()
        self.assertEqual((result['state'],result['detail'],result['video_id']),
                         ('blocked','uploaded_video_private_status_unverified',VIDEO))
        self.assertEqual(self.starts(), 1)

    def test_missing_owner_settings_is_blocking(self):
        self.server.owner_fields = False
        result = self.advance()
        self.assertEqual((result['state'],result['detail'],result['video_id']),
                         ('blocked','uploaded_synthetic_disclosure_missing',VIDEO))
        self.assertEqual(self.starts(), 1)

    def test_studio_readback_verifies_same_blocked_id_through_get_only(self):
        self.server.owner_fields = False
        self.assertEqual(self.advance()['state'], 'blocked')
        self.assertEqual(self.reverify()['detail'], 'uploaded_synthetic_disclosure_missing')
        self.server.calls.clear()
        for _ in range(2):
            result = self.reverify(evidence=self.studio_evidence())
            self.assertEqual((result['state'],result['video_id'],result['offset']), ('verified',VIDEO,len(self.content)))
            self.assertTrue(result['detail'].startswith('synthetic_disclosure_verified_in_studio:'))
        self.assertEqual(self.server.calls, [('GET','channels',None),('GET','videos',None)]*2)

    def test_studio_readback_cannot_override_api_or_missing_audience(self):
        self.server.owner_fields = False
        self.assertEqual(self.advance()['state'], 'blocked')
        self.server.owner_fields = True
        self.server.disclosure = False
        self.assertEqual(self.reverify(evidence=self.studio_evidence())['detail'], 'uploaded_synthetic_disclosure_mismatch')
        self.server.audience = True
        self.assertEqual(self.reverify(evidence=self.studio_evidence())['detail'], 'uploaded_audience_declaration_mismatch')
        self.server.audience = None
        self.assertEqual(self.reverify(evidence=self.studio_evidence())['detail'], 'uploaded_audience_declaration_missing')
        self.assertEqual(self.starts(), 1)

    def test_reverify_requires_the_saved_id_and_fresh_evidence_for_this_release(self):
        self.server.owner_fields = False
        self.assertEqual(self.advance()['state'], 'blocked')
        self.server.calls.clear()
        with self.assertRaisesRegex(APIError, 'saved_video'):
            self.reverify(video_id='wrongVideo0', evidence=self.studio_evidence())
        with self.assertRaisesRegex(APIError, 'evidence_mismatch'):
            self.reverify(evidence=dict(self.studio_evidence(), report_sha256='0'*64))
        with self.assertRaisesRegex(APIError, 'evidence_mismatch'):
            self.reverify(evidence=dict(self.studio_evidence(), containsSyntheticMedia=False))
        evidence = self.studio_evidence()
        self.now += 901
        with self.assertRaisesRegex(APIError, 'time_invalid'):
            self.reverify(evidence=evidence)
        self.assertEqual(self.server.calls, [])

    def test_changed_media_never_starts_session(self):
        self.media.write_bytes(b'changed bytes')
        self.assertEqual(self.advance()['detail'], 'approved_media_changed')
        self.assertEqual(self.starts(), 0)

    def test_foreign_session_location_is_rejected(self):
        for location in ('https://example.test/upload/youtube/v3/videos?upload_id=x', UPLOAD_API, SESSION+'#bad'):
            with self.subTest(location=location), self.assertRaisesRegex(APIError, 'invalid_upload_session'):
                session_url(location)

    def test_transport_boundary_refuses_public_and_scheduled_insert(self):
        for status in (dict(privacyStatus='public'), dict(privacyStatus='private', publishAt='future'), {}):
            with self.subTest(status=status), self.assertRaisesRegex(APIError, 'unscheduled_private'):
                self.api.start(dict(status=status), len(self.content))
        self.assertEqual(self.server.calls, [])


class OAuth(unittest.TestCase):
    def test_loopback_checks_state_and_token_exchange_uses_pkce(self):
        params, received, threads = {}, [], []

        def browser(url):
            params.update({name: values[0] for name, values in parse_qs(urlsplit(url).query).items()})

            def callback():
                for state in ('wrong-state', params['state']):
                    target = params['redirect_uri'] + '?' + urlencode({'state':state,'code':'mock-code'})
                    try:
                        with urlopen(target, timeout=5) as result:
                            received.append(result.status)
                    except HTTPError as error:
                        with error:
                            received.append(error.code)
                    except URLError as error:
                        received.append(error.reason)
                        return

            thread = Thread(target=callback, daemon=True)
            threads.append(thread)
            thread.start()
            self.addCleanup(thread.join, 5)
            return True

        def exchange(method, url, headers, body):
            value = parse_qs(body.decode('ascii'))
            verifier = value['code_verifier'][0]
            expected = base64.urlsafe_b64encode(sha256(verifier.encode('ascii')).digest()).rstrip(b'=').decode('ascii')
            self.assertEqual(params['code_challenge'], expected)
            self.assertEqual(params['code_challenge_method'], 'S256')
            self.assertEqual(value['code'], ['mock-code'])
            return response(body=dict(token_type='Bearer', access_token='mock', scope=' '.join(SCOPES), refresh_token='mock-refresh'))

        try:
            record, access = authorize(dict(client_id='mock',client_secret='mock-secret'), exchange, browser, wait_seconds=6)
        except APIError:
            if any(getattr(result, 'winerror', None) == 10013 for result in received):
                self.skipTest('Sandbox disallows Windows loopback clients')
            raise
        threads[0].join(5)
        self.assertEqual(received, [400,200])
        self.assertEqual((record['refresh_token'],access), ('mock-refresh','mock'))

    def test_refresh_scope_and_revocation(self):
        credentials = dict(client_id='mock', client_secret='mock-secret', refresh_token='mock-refresh')

        def denied(method,url,headers,body):
            self.assertIn(b'grant_type=refresh_token',body)
            return response(400, {'error':'invalid_grant'})

        with self.assertRaisesRegex(APIError, 'reauthorization'):
            refresh(credentials, denied)
        with self.assertRaisesRegex(APIError, 'scopes'):
            refresh(credentials, lambda *_:response(body=dict(token_type='Bearer',access_token='mock',scope=SCOPES[0])))
        ok = dict(token_type='Bearer', access_token='mock', scope=' '.join(SCOPES))
        self.assertEqual(refresh(credentials, lambda *_:response(body=ok)),'mock')

    @unittest.skipUnless(os.name == 'nt', 'Windows DPAPI required')
    def test_current_user_dpapi_round_trip(self):
        plain = b'phase-5-synthetic-secret'
        sealed = dpapi(plain)
        self.assertNotIn(plain,sealed)
        self.assertEqual(dpapi(sealed,decrypt=True),plain)

    def test_retry_after_http_date(self):
        now = datetime(2026,11,27,3,0,tzinfo=timezone.utc)
        self.assertGreaterEqual(retry_seconds('Fri, 27 Nov 2026 03:01:00 GMT',now),60)
