"""Desktop OAuth with PKCE and Windows CurrentUser protected storage."""
import base64
import ctypes
from ctypes import wintypes
from hashlib import sha256
import hmac
from http.server import BaseHTTPRequestHandler, HTTPServer
import json
import os
from pathlib import Path
import secrets
from tempfile import NamedTemporaryFile
from time import monotonic
from urllib.parse import parse_qs, urlencode, urlsplit
import webbrowser

from youtube_api import APIError, expect, http_request


AUTH_URL = 'https://accounts.google.com/o/oauth2/v2/auth'
TOKEN_URL = 'https://oauth2.googleapis.com/token'
SCOPES = ('https://www.googleapis.com/auth/youtube.readonly', 'https://www.googleapis.com/auth/youtube.upload')


class Blob(ctypes.Structure):
    _fields_ = [('size', wintypes.DWORD), ('data', ctypes.c_void_p)]


def dpapi(data, decrypt=False):
    if os.name != 'nt':
        raise APIError('windows_current_user_storage_required')
    crypt = ctypes.WinDLL('crypt32', use_last_error=True)
    kernel = ctypes.WinDLL('kernel32', use_last_error=True)
    source = ctypes.create_string_buffer(data)
    input_blob, output_blob = Blob(len(data), ctypes.addressof(source)), Blob()
    operation = crypt.CryptUnprotectData if decrypt else crypt.CryptProtectData
    operation.argtypes = (ctypes.POINTER(Blob), ctypes.c_void_p, ctypes.c_void_p,
                          ctypes.c_void_p, ctypes.c_void_p, wintypes.DWORD, ctypes.POINTER(Blob))
    operation.restype = wintypes.BOOL
    kernel.LocalFree.argtypes = (ctypes.c_void_p,)
    kernel.LocalFree.restype = ctypes.c_void_p
    if not operation(ctypes.byref(input_blob), None, None, None, None, 1, ctypes.byref(output_blob)):
        raise APIError('windows_protected_storage_unavailable', 'auth')
    try:
        return ctypes.string_at(output_blob.data, output_blob.size)
    finally:
        kernel.LocalFree(output_blob.data)


def user_data_dir():
    base = os.environ.get('VIDEO_PIPELINE_YOUTUBE_DATA')
    if os.name != 'nt':
        raise APIError('windows_current_user_storage_required')
    if not base or not Path(base).is_absolute():
        raise APIError('set_VIDEO_PIPELINE_YOUTUBE_DATA_to_an_absolute_path')
    return Path(base)


class Vault:
    def __init__(self, path):
        self.path = path

    def load(self):
        if not self.path.is_file():
            raise APIError('desktop_oauth_consent_required', 'auth')
        try:
            record = json.loads(dpapi(self.path.read_bytes(), decrypt=True))
            if not all(isinstance(record.get(k), str) and record[k] for k in ('client_id', 'client_secret', 'refresh_token')):
                raise ValueError
        except (OSError, ValueError, AttributeError):
            raise APIError('stored_oauth_credentials_invalid', 'auth') from None
        return record

    def save(self, record):
        sealed = dpapi(json.dumps(record).encode('utf-8'))
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with NamedTemporaryFile(dir=self.path.parent, delete=False) as stream:
            temp = Path(stream.name)
            stream.write(sealed)
            stream.flush()
            os.fsync(stream.fileno())
        try:
            os.replace(temp, self.path)
        finally:
            temp.unlink(missing_ok=True)


def desktop_client(path):
    try:
        installed = json.loads(Path(path).read_text(encoding='utf-8-sig'))['installed']
        client = {key: installed[key] for key in ('client_id', 'client_secret')}
        if (not client['client_id'].endswith('.apps.googleusercontent.com') or
                not isinstance(client['client_secret'], str) or not client['client_secret']):
            raise ValueError
        return client
    except (OSError, ValueError, TypeError, AttributeError, KeyError):
        raise APIError('invalid_google_desktop_client_file', 'auth') from None


def token_request(client, transport=http_request, **grant):
    payload = urlencode({**client, **grant}).encode('ascii')
    response = transport('POST', TOKEN_URL, {'Content-Type': 'application/x-www-form-urlencoded'}, payload)
    if response.status == 400 and response.json().get('error') in ('invalid_grant', 'invalid_client'):
        raise APIError('desktop_oauth_reauthorization_required', 'auth')
    result = expect(response, 200).json()
    token = result.get('access_token')
    if not isinstance(token, str) or not token or result.get('token_type', '').lower() != 'bearer':
        raise APIError('invalid_google_token_response', 'auth')
    return result


def refresh(record, transport=http_request, *, scopes=SCOPES, exact=False):
    client = {key: record[key] for key in ('client_id', 'client_secret')}
    result = token_request(client, transport, grant_type='refresh_token', refresh_token=record['refresh_token'])
    granted = set(result.get('scope', '').split())
    if (exact and granted != set(scopes)) or ('scope' in result and not set(scopes) <= granted):
        raise APIError('required_oauth_scopes_missing', 'auth')
    return result['access_token']


def authorize(client, transport=http_request, open_browser=webbrowser.open, *, wait_seconds=180,
              scopes=SCOPES, exact=False):
    state, verifier = secrets.token_urlsafe(32), secrets.token_urlsafe(64)
    challenge = base64.urlsafe_b64encode(sha256(verifier.encode('ascii')).digest()).rstrip(b'=').decode('ascii')
    callback = {}

    class Handler(BaseHTTPRequestHandler):
        def setup(self):
            self.request.settimeout(5)
            super().setup()

        def log_message(self, *args):
            pass

        def do_GET(self):
            path = urlsplit(self.path)
            params = parse_qs(path.query)
            supplied = params.get('state', [''])[0]
            if path.path != '/callback' or not hmac.compare_digest(supplied.encode('utf-8'), state.encode('ascii')):
                self.send_error(400, 'Invalid authorization callback')
                return
            callback['code'] = params.get('code', [''])[0]
            self.send_response(200)
            self.send_header('Content-Type', 'text/plain; charset=UTF-8')
            self.send_header('Cache-Control', 'no-store')
            self.end_headers()
            self.wfile.write(b'Authorization response received. Return to the Subject Zero terminal.')

    with HTTPServer(('127.0.0.1', 0), Handler) as server:
        server.timeout = 1
        redirect = f'http://127.0.0.1:{server.server_port}/callback'
        url = AUTH_URL + '?' + urlencode(dict(client_id=client['client_id'], redirect_uri=redirect,
            response_type='code', scope=' '.join(scopes), state=state, code_challenge=challenge,
            code_challenge_method='S256', access_type='offline', prompt='consent'))
        if not open_browser(url):
            raise APIError('could_not_open_oauth_browser', 'auth')
        deadline = monotonic() + wait_seconds
        while not callback and monotonic() < deadline:
            server.handle_request()
    if not callback.get('code'):
        raise APIError('desktop_oauth_denied_or_timed_out', 'auth')
    result = token_request(client, transport, grant_type='authorization_code', code=callback['code'],
                           redirect_uri=redirect, code_verifier=verifier)
    granted = set(result.get('scope', '').split())
    if (not isinstance(result.get('refresh_token'), str) or not result['refresh_token'] or
            not set(scopes) <= granted or (exact and granted != set(scopes))):
        raise APIError('refresh_token_or_required_scopes_missing', 'auth')
    return {**client, 'refresh_token': result['refresh_token']}, result['access_token']
