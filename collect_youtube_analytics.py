"""Authorize and collect read-only SUBJECT ZERO Analytics with the existing desktop client."""
import argparse
import json
from pathlib import Path
import sqlite3
import sys


ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / 'engine'))
from phase6_schedule import CHANNEL_ID, need, require_channel
from v76_production import episode_lock
from youtube_analytics import analytics_vault, authorize_analytics, channel_snapshot
from youtube_api import APIError
from youtube_oauth import user_data_dir
from youtube_release_analytics import collect_release_windows


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action', choices=('status', 'authorize', 'collect-channel', 'collect-releases', 'collect-daily'))
    args = parser.parse_args(argv)
    try:
        require_channel()
    except ValueError as error:
        print('ANALYTICS_STOP:', error, file=sys.stderr)
        return 2
    try:
        location = user_data_dir().resolve()
        need(not location.is_relative_to(ROOT), 'Keep Analytics credentials and observations outside the repository')
        if args.action == 'status':
            result = dict(channel_id=CHANNEL_ID, analytics_credential_present=analytics_vault(location).path.is_file())
        else:
            with episode_lock(location):
                if args.action == 'authorize':
                    authorize_analytics(location)
                    result = dict(channel_id=CHANNEL_ID, state='analytics_authorized')
                elif args.action == 'collect-channel':
                    result = channel_snapshot(location)
                else:
                    releases = collect_release_windows(location, ROOT / 'cache/phase6/releases.sqlite3')
                    result = releases if args.action == 'collect-releases' else dict(
                        channel=channel_snapshot(location), release_windows=releases)
        print(json.dumps(result, indent=2))
        return 0
    except APIError as error:
        print('ANALYTICS_STOP:', error.code, file=sys.stderr)
        return 2
    except (ValueError, OSError, KeyError, TypeError, sqlite3.Error):
        print('ANALYTICS_STOP: local credential or measurement evidence could not be verified', file=sys.stderr)
        return 2


if __name__ == '__main__':
    sys.exit(main())
