"""Read-only requests and the latest bounded SUBJECT ZERO channel snapshot."""
from datetime import datetime, timedelta, timezone
from urllib.parse import urlencode

from phase6_schedule import CHANNEL_ID, need
from v4_cache import read, save
from youtube_api import APIError, YouTube, expect
from youtube_measurement import ANALYTICS_ENDPOINT, PACIFIC, daily_metrics, daily_query
from youtube_oauth import Vault, authorize, refresh


ANALYTICS_SCOPES = ('https://www.googleapis.com/auth/youtube.readonly',
                    'https://www.googleapis.com/auth/yt-analytics.readonly')
CACHE_AGE = timedelta(days=1)


def analytics_vault(location):
    return Vault(location / 'analytics.dpapi')


def authorize_analytics(location):
    current = Vault(location / 'oauth.dpapi').load()
    client = {key: current[key] for key in ('client_id', 'client_secret')}
    record, token = authorize(client, scopes=ANALYTICS_SCOPES, exact=True)
    YouTube(token).channel(CHANNEL_ID)
    analytics_vault(location).save(record)


def analytics_client(location):
    token = refresh(analytics_vault(location).load(), scopes=ANALYTICS_SCOPES, exact=True)
    return YouTube(token)


def fetch_report(api, query):
    need(query['ids'] == 'channel==' + CHANNEL_ID, 'Analytics must target the pinned SUBJECT ZERO channel')
    response = api.request('GET', ANALYTICS_ENDPOINT + '?' + urlencode(query))
    if response.status == 403:
        error = response.json().get('error', {})
        reasons = {row.get('reason') for row in error.get('errors', []) + error.get('details', [])}
        if reasons & {'accessNotConfigured', 'SERVICE_DISABLED'}:
            raise APIError('youtube_analytics_api_disabled')
        if reasons & {'insufficientPermissions', 'ACCESS_TOKEN_SCOPE_INSUFFICIENT'}:
            raise APIError('youtube_analytics_scope_insufficient', 'auth')
    return expect(response, 200).json()


def summarize_channel(report, query):
    parsed = daily_metrics(report, query)
    return dict(channel_id=CHANNEL_ID, start_date=query['startDate'], end_date=query['endDate'],
                observed_days=28 - len(parsed['missing_days']), **parsed)


def channel_snapshot(location, *, clock=lambda: datetime.now(timezone.utc), open_api=analytics_client):
    now = clock()
    end = now.astimezone(PACIFIC).date() - timedelta(days=1)
    query = daily_query(end - timedelta(days=27), end)
    path = location / 'analytics-channel-latest.json'
    vault = analytics_vault(location)
    if not vault.path.is_file():
        path.unlink(missing_ok=True)
        raise APIError('analytics_google_consent_required', 'auth')
    if path.is_file():
        previous = read(path)
        age = now - datetime.fromisoformat(previous['observed_at_utc'])
        if timedelta(0) <= age < CACHE_AGE and previous['query'] == query:
            return dict(cached=True, path=str(path), **summarize_channel(previous['response'], query))
        if age >= CACHE_AGE or age < timedelta(0):
            path.unlink()
    try:
        api = open_api(location)
        api.channel(CHANNEL_ID)
        report = fetch_report(api, query)
    except APIError as error:
        if error.kind == 'auth':
            path.unlink(missing_ok=True)
        raise
    summary = summarize_channel(report, query)
    save(path, dict(query=query, response=report, observed_at_utc=now.isoformat(), summary=summary))
    return dict(cached=False, path=str(path), **summary)
