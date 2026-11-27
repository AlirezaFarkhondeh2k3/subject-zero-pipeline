"""Prepare and normalize the daily, additive metrics used for release windows."""
from datetime import date, timedelta, timezone
from decimal import Decimal
from zoneinfo import ZoneInfo

from phase6_schedule import CHANNEL_ID, need
from youtube_api import VIDEO_ID


WINDOW_HOURS = {'72h': 72, '7d': 168, '28d': 672}
PACIFIC = ZoneInfo('America/Los_Angeles')
ADDITIVE = dict(views='views', engagedViews='engaged_views', estimatedMinutesWatched='watch_time_minutes')
ANALYTICS_ENDPOINT = 'https://youtubeanalytics.googleapis.com/v2/reports'


def daily_query(start, end):
    return dict(ids='channel==' + CHANNEL_ID, dimensions='day', metrics=','.join(ADDITIVE), sort='day',
                startDate=start.isoformat(), endDate=end.isoformat())


def query_plan(video_id, published, window):
    need(VIDEO_ID.fullmatch(video_id) and published.utcoffset() is not None, 'Use an exact video ID and publication instant')
    target = published.astimezone(timezone.utc) + timedelta(hours=WINDOW_HOURS[window])
    start = published.astimezone(PACIFIC).date()
    end = target.astimezone(PACIFIC).date() - timedelta(days=1)
    return dict(endpoint=ANALYTICS_ENDPOINT, query=dict(daily_query(start, end), filters='video==' + video_id),
                window_due_utc=target.isoformat())


def daily_metrics(report, query):
    headers = [column['name'] for column in report['columnHeaders']]
    need(len(headers) == len(ADDITIVE) + 1 and set(headers) == {'day', *ADDITIVE},
         'Unexpected Analytics columns for the planned report')
    start, end = (date.fromisoformat(query[key]) for key in ('startDate', 'endDate'))
    dates = {(start + timedelta(days=offset)).isoformat() for offset in range((end - start).days + 1)}
    sums = dict.fromkeys(ADDITIVE, Decimal(0))
    missing_values = set()
    seen = set()
    for row in report.get('rows', []):
        need(isinstance(row, list) and len(row) == len(headers), 'Malformed Analytics row')
        values = dict(zip(headers, row))
        day = values.pop('day')
        need(isinstance(day, str) and day in dates and day not in seen, 'Duplicate or unexpected Analytics day')
        seen.add(day)
        for key, value in values.items():
            if value is None:
                missing_values.add(key)
                continue
            need(type(value) in (int, float), 'Analytics supplied a nonnumeric metric')
            number = Decimal(str(value))
            need(number.is_finite() and number >= 0 and
                 (key == 'estimatedMinutesWatched' or number == number.to_integral_value()),
                 'Analytics supplied an invalid count or watch-time value')
            sums[key] += number
    missing_days = sorted(dates - seen)
    observed_metrics = {ADDITIVE[key]: str(value) for key, value in sums.items()
                        if seen and key not in missing_values}
    return dict(metrics={} if missing_days else observed_metrics,
                observed_metrics=observed_metrics, latest_observed_day=max(seen, default=None),
                missing_days=missing_days, missing_values=sorted(missing_values))
