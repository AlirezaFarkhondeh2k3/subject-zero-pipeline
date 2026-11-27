"""Minimal official YouTube Data API client for the private Phase 5 trial."""
from dataclasses import dataclass
from email.utils import parsedate_to_datetime
from http.client import HTTPException
import json
import re
from urllib.error import HTTPError, URLError
from urllib.parse import parse_qs, urlencode, urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener


DATA_API = 'https://www.googleapis.com/youtube/v3/'
UPLOAD_API = 'https://www.googleapis.com/upload/youtube/v3/videos'
VIDEO_ID = re.compile(r'[A-Za-z0-9_-]{11}')
CHANNEL_ID = re.compile(r'UC[A-Za-z0-9_-]{22}')
QUOTA_CODES = {'quotaExceeded', 'dailyLimitExceeded', 'uploadLimitExceeded'}
RATE_CODES = {'rateLimitExceeded', 'userRateLimitExceeded'}


class APIError(RuntimeError):
    """An error with a safe public diagnostic, never a URL or response body."""

    def __init__(self, code, kind='blocked', retry_after=None):
        super().__init__(code)
        self.code = code
        self.kind = kind
        self.retry_after = retry_after


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


@dataclass(frozen=True)
class Response:
    status: int
    headers: dict
    body: bytes = b''

    def json(self):
        try:
            result = json.loads(self.body)
        except (ValueError, UnicodeError):
            raise APIError('invalid_json_response') from None
        if not isinstance(result, dict):
            raise APIError('invalid_json_response')
        return result


def http_request(method, url, headers=None, body=None):
    req = Request(url, data=body, headers=headers or {}, method=method)
    try:
        try:
            response = build_opener(NoRedirect()).open(req, timeout=30)
        except HTTPError as error:
            response = error
        with response:
            payload = response.read(1024 * 1024 + 1)
            if len(payload) > 1024 * 1024:
                raise APIError('oversize_response')
            return Response(response.status, {k.lower(): v for k, v in response.headers.items()}, payload)
    except (OSError, URLError, ValueError, HTTPException):
        raise APIError('transport_unavailable', 'retry') from None


def expect(response, *accepted):
    if response.status in accepted:
        return response
    reason = None
    try:
        reason = response.json()['error']['errors'][0]['reason']
    except (APIError, KeyError, IndexError, TypeError):
        pass
    if response.status == 401:
        raise APIError('youtube_auth_required', 'auth')
    if isinstance(reason, str) and reason in QUOTA_CODES:
        raise APIError(reason, 'quota', response.headers.get('retry-after'))
    if (response.status == 429 or 500 <= response.status <= 599 or
            isinstance(reason, str) and reason in RATE_CODES):
        raise APIError(f'youtube_http_{response.status}', 'retry', response.headers.get('retry-after'))
    raise APIError(f'youtube_http_{response.status}')


def retry_seconds(value, now):
    if not value:
        return 0
    if re.fullmatch(r'[0-9]{1,10}', value):
        return int(value)
    try:
        return max(0, int((parsedate_to_datetime(value) - now).total_seconds()) + 1)
    except (TypeError, ValueError, OverflowError):
        return 0


def session_url(value):
    try:
        target = urlsplit(value)
        expected = urlsplit(UPLOAD_API)
        ids = parse_qs(target.query).get('upload_id', [])
        if (target.scheme, target.netloc, target.path) == (expected.scheme, expected.netloc, expected.path) and (
                not target.fragment and len(ids) == 1 and ids[0]):
            return value
    except (ValueError, TypeError, AttributeError):
        pass
    raise APIError('invalid_upload_session')


def upload_metadata(intake, marker):
    meta = intake['metadata']
    tags = [*meta['tags'], marker]
    count = sum(len(tag) + 2 * (' ' in tag) for tag in tags) + len(tags) - 1
    if count > 500 or any(tag.startswith('szrelease-') for tag in meta['tags']):
        raise APIError('reserved_upload_tag_or_tag_limit')
    return dict(snippet=dict(title=meta['title'], description=meta['description'], tags=tags,
                             categoryId=meta['category_id'], defaultLanguage=meta['language']),
                status=dict(privacyStatus='private', selfDeclaredMadeForKids=meta['made_for_kids'],
                            containsSyntheticMedia=intake['synthetic_disclosure']['decision'] == 'required'))


def acknowledged(response, total):
    if response.status in (200, 201):
        try:
            video = response.json().get('id')
        except APIError:
            video = None
        if not isinstance(video, str) or not VIDEO_ID.fullmatch(video):
            raise APIError('missing_uploaded_video_id', 'uncertain')
        return 'complete', video
    if response.status in (404, 410):
        return 'missing', None
    expect(response, 308)
    if 'range' not in response.headers:
        return 'offset', 0
    match = re.fullmatch(r'bytes=0-([0-9]{1,16})', response.headers['range'])
    if match is None or int(match[1]) + 1 >= total:
        raise APIError('invalid_acknowledged_offset', 'uncertain')
    return 'offset', int(match[1]) + 1


class YouTube:
    def __init__(self, access_token, transport=http_request):
        self.token = access_token
        self.transport = transport

    def request(self, method, url, headers=None, body=None):
        return self.transport(method, url, {'Authorization': f'Bearer {self.token}', **(headers or {})}, body)

    def get(self, resource, **query):
        return expect(self.request('GET', DATA_API + resource + '?' + urlencode(query)), 200).json()

    def channel(self, expected_id):
        data = self.get('channels', part='id,contentDetails,snippet', mine='true', maxResults=2)
        rows = data.get('items')
        if not isinstance(rows, list) or len(rows) != 1 or data.get('nextPageToken') or rows[0].get('id') != expected_id:
            raise APIError('authenticated_channel_mismatch', 'auth')
        return rows[0]

    def category(self, expected_id):
        rows = self.get('videoCategories', part='snippet', id=expected_id).get('items', [])
        if (len(rows) != 1 or rows[0].get('id') != expected_id or
                rows[0].get('snippet', {}).get('assignable') is not True):
            raise APIError('video_category_not_assignable')

    def start(self, metadata, total):
        status = metadata.get('status', {})
        if status.get('privacyStatus') != 'private' or 'publishAt' in status:
            raise APIError('only_unscheduled_private_uploads_are_allowed')
        body = json.dumps(metadata, ensure_ascii=False).encode('utf-8')
        response = expect(self.request('POST', UPLOAD_API + '?uploadType=resumable&part=snippet,status',
                                       {'Content-Type': 'application/json; charset=UTF-8',
                                        'X-Upload-Content-Type': 'video/mp4',
                                        'X-Upload-Content-Length': str(total)}, body), 200, 201)
        return session_url(response.headers.get('location'))

    def query(self, session, total):
        return acknowledged(self.request('PUT', session_url(session),
                                         {'Content-Range': f'bytes */{total}', 'Content-Length': '0'}, b''), total)

    def chunk(self, session, offset, total, chunk):
        end = offset + len(chunk) - 1
        return acknowledged(self.request('PUT', session_url(session), {'Content-Type': 'video/mp4',
                            'Content-Range': f'bytes {offset}-{end}/{total}', 'Content-Length': str(len(chunk))},
                            chunk), total)

    def video(self, video_id):
        rows = self.get('videos', part='snippet,status,processingDetails', id=video_id).get('items', [])
        if len(rows) != 1 or rows[0].get('id') != video_id:
            raise APIError('video_readback_not_available', 'retry')
        return rows[0]

    def reconcile(self, channel, marker):
        playlist = channel.get('contentDetails', {}).get('relatedPlaylists', {}).get('uploads')
        if not isinstance(playlist, str) or not playlist:
            raise APIError('channel_uploads_playlist_unavailable')
        matches = set()
        query = dict(part='contentDetails', playlistId=playlist, maxResults=50)
        for _ in range(3):
            data = self.get('playlistItems', **query)
            ids = [r.get('contentDetails', {}).get('videoId') for r in data.get('items', [])]
            ids = [v for v in ids if isinstance(v, str) and VIDEO_ID.fullmatch(v)]
            if ids:
                result = self.get('videos', part='snippet', id=','.join(ids))
                matches.update(r['id'] for r in result.get('items', []) if r.get('id') in ids and
                               marker in r.get('snippet', {}).get('tags', []))
            page = data.get('nextPageToken')
            if not page:
                break
            query['pageToken'] = page
        if len(matches) > 1:
            raise APIError('ambiguous_remote_release_marker', 'uncertain')
        return next(iter(matches), None)


def verify_video(video, channel_id, video_id, metadata, *, studio_disclosure=None):
    snippet, status = video.get('snippet', {}), video.get('status', {})
    if video.get('id') != video_id or snippet.get('channelId') != channel_id:
        raise APIError('uploaded_video_identity_mismatch')
    if status.get('privacyStatus') != 'private' or 'publishAt' in status:
        raise APIError('uploaded_video_private_status_unverified')
    if status.get('uploadStatus') in ('failed', 'rejected', 'deleted') or video.get('processingDetails', {}).get(
            'processingStatus') in ('failed', 'terminated'):
        raise APIError('youtube_processing_failed')
    if (status.get('uploadStatus'), video.get('processingDetails', {}).get('processingStatus')) != ('processed', 'succeeded'):
        return False
    for key, value in metadata['snippet'].items():
        actual = snippet.get(key)
        if (sorted(actual) if key == 'tags' and isinstance(actual, list) else actual) != (sorted(value) if key == 'tags' else value):
            raise APIError('uploaded_metadata_mismatch')
    declared_audience = metadata['status']['selfDeclaredMadeForKids']
    if 'selfDeclaredMadeForKids' not in status:
        raise APIError('uploaded_audience_declaration_missing')
    if status['selfDeclaredMadeForKids'] is not declared_audience:
        raise APIError('uploaded_audience_declaration_mismatch')
    if 'madeForKids' in status and status['madeForKids'] is not declared_audience:
        raise APIError('uploaded_audience_override')
    expected_disclosure = metadata['status']['containsSyntheticMedia']
    if 'containsSyntheticMedia' in status:
        if status['containsSyntheticMedia'] is not expected_disclosure:
            raise APIError('uploaded_synthetic_disclosure_mismatch')
    elif studio_disclosure is not expected_disclosure:
        raise APIError('uploaded_synthetic_disclosure_missing')
    return True
