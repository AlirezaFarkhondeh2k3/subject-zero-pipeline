"""Operate the offline Subject Zero production queue."""
import argparse
from contextlib import closing, ExitStack
import json
from pathlib import Path
import re
import sqlite3
import sys

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / 'engine'))
from production_queue import Production, Queue
from v4_cache import exclusive, read, save
from v74_contract import ContractError


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--database', default='queue.sqlite3', help='Database name under ignored cache/production_queue')
    commands = parser.add_subparsers(dest='command', required=True)
    commands.add_parser('enqueue').add_argument('intent', type=Path)
    run = commands.add_parser('run-once')
    run.add_argument('--inspect-only', action='store_true', help='Check queue and approvals without launching the renderer')
    run.add_argument('--report', type=Path, help='Persist the latest result JSON under cache/production_queue')
    for verb in ('status', 'pause', 'resume'):
        commands.add_parser(verb)
    for verb in ('cancel', 'retry'):
        commands.add_parser(verb).add_argument('job_id', type=int)
    commands.add_parser('backup').add_argument('name', help='New backup database name under cache/production_queue')
    args = parser.parse_args(argv)
    cache = ROOT / 'cache/production_queue'

    def database(name):
        if not re.fullmatch(r'[a-zA-Z0-9_-]+\.sqlite3', name):
            raise ValueError('Expected a simple .sqlite3 filename')
        path = cache / name
        if path.resolve().parent != cache:
            raise ValueError('Database path escapes queue cache')
        return path

    try:
        report = getattr(args, 'report', None)
        if report is not None:
            report = (cache / report).resolve()
            if report.parent != cache or report.suffix != '.json':
                raise ValueError('Expected a .json report name in the queue cache')
        path = database(args.database)
        queue = Queue(ROOT, path)
        with closing(queue.db):
            verb = args.command
            if verb == 'enqueue':
                result = {'job_id': queue.enqueue(read(args.intent))}
            elif verb == 'status':
                result = {'paused': queue.paused(), 'jobs': [dict(row) for row in queue.db.execute(
                    'SELECT id,episode_id,brief_sha256,state,due_at_utc,next_attempt_at_utc,attempt_count,reason FROM jobs ORDER BY id')]}
            elif verb in ('pause', 'resume'):
                queue.pause(verb == 'pause')
                result = {'paused': queue.paused()}
            elif verb in ('retry', 'cancel'):
                queue.change(args.job_id, retry=verb == 'retry')
                result = {'job_id': args.job_id, 'state': 'queued' if verb == 'retry' else 'cancelled'}
            elif verb == 'backup':
                target = database(args.name)
                target.touch(exist_ok=False)
                with closing(sqlite3.connect(target)) as backup:
                    queue.db.backup(backup)
                    if backup.execute('PRAGMA integrity_check').fetchone()[0] != 'ok':
                        raise ValueError('Backup integrity check failed')
                result = {'backup': str(target)}
            else:
                with ExitStack() as locks:
                    try:
                        locks.enter_context(exclusive(cache))
                    except RuntimeError:
                        result = dict(result='idle', job_id=None, production_next=None, reason='Another queue worker owns the workspace')
                    else:
                        result = queue.run_once(Production(ROOT, cache / path.stem), args.inspect_only)
        result = dict(result, schema=1)
        if report is not None:
            save(report, result)
        print(json.dumps(result, ensure_ascii=False))
        return 3 if result.get('result') == 'blocked' else 0
    except (ContractError, ValueError, OSError, RuntimeError, sqlite3.Error) as exc:
        print(f'QUEUE_STOP: {exc}', file=sys.stderr)
        return 2


if __name__ == '__main__':
    sys.exit(main())
