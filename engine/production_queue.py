"""Local queue. The production CLI remains authoritative for approvals and media."""
from contextlib import contextmanager
import csv
import ctypes
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path, PurePosixPath
import re
import sqlite3
import stat
import subprocess
import sys
import time
from uuid import uuid4

from v4_cache import exclusive, read
from v74_contract import ContractError, ident
from v74_media import canonical
from v75_safety import OwnedJob, SafetyStop, Telemetry


LEASE_SECONDS = 120
MAX_ATTEMPTS = 3
FIELDS = ('episode_id', 'brief_path', 'brief_sha256', 'due_at_utc')
RUN = {'run_preview', 'run_final'}
REVIEW = {'approve_story', 'approve_preview', 'owner_final_review'}
READY = 'ready_for_local_export'
HASH = re.compile('[0-9a-f]{64}')


class MemoryStatus(ctypes.Structure):
    _fields_ = [('size', ctypes.c_uint32), ('load', ctypes.c_uint32),
                ('total_physical', ctypes.c_uint64), ('available_physical', ctypes.c_uint64),
                ('remaining', ctypes.c_uint64 * 5)]


def check_media_host():
    power = (ctypes.c_ubyte * 12)()
    if not ctypes.windll.kernel32.GetSystemPowerStatus(ctypes.byref(power)) or power[0] != 1:
        raise Deferred('AC power could not be verified')
    memory = MemoryStatus()
    memory.size = ctypes.sizeof(memory)
    if not ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(memory)) or memory.available_physical < 2 * 1024**3:
        raise Deferred('At least 2 GiB of available physical memory is required for queue dispatch')
    tasks = subprocess.check_output(['tasklist.exe', '/FO', 'CSV', '/NH'], text=True, errors='replace', timeout=10)
    if any(row and row[0].lower().startswith(('ffmpeg', 'ollama', 'llama-server', 'comfy')) for row in csv.reader(tasks.splitlines())):
        raise Deferred('An existing media or model process is active')


def stamp(instant):
    return instant.astimezone(timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')


def validate_intent(root, intent):
    if not isinstance(intent, dict) or set(intent) != {*FIELDS, 'schema'} or type(intent['schema']) is not int or intent['schema'] != 1:
        raise ValueError('Expected schema-1 queue intent')
    due = intent['due_at_utc']
    if not isinstance(due, str) or not re.fullmatch(r'[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}Z', due):
        raise ValueError('Expected UTC due_at_utc with seconds and Z')
    datetime.strptime(due, '%Y-%m-%dT%H:%M:%SZ')
    episode = intent['episode_id']
    ident(episode, '/episode_id')
    rel = intent['brief_path']
    if not isinstance(rel, str) or not rel.startswith('stories/') or '\\' in rel or ':' in rel or any(
            part in ('', '..', '.') for part in rel.split('/')):
        raise ValueError('Expected a forward-slash stories path')
    path = root
    for part in PurePosixPath(rel).parts:
        path = path / part
        info = path.lstat()
        if path.is_symlink() or getattr(info, 'st_file_attributes', 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT:
            raise ValueError('Queue brief path must not contain links or junctions')
    path = path.resolve(strict=True)
    if not path.is_relative_to(root / 'stories') or not path.is_file() or path.suffix.lower() != '.json':
        raise ValueError('Invalid brief path')
    brief = read(path)
    if not isinstance(brief, dict) or type(brief.get('schema')) is not int or brief['schema'] != 2 or brief.get('id') != episode or canonical(brief) != intent['brief_sha256']:
        raise ValueError('Brief ID, digest or schema changed')
    return path


class Deferred(RuntimeError):
    """Pre-dispatch resource check did not authorize work."""


class Queue:
    def __init__(self, root, database, clock=lambda: datetime.now(timezone.utc)):
        self.root = root.resolve()
        self.clock = clock
        database.parent.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(database, timeout=5, isolation_level=None)
        self.db.row_factory = sqlite3.Row
        self.db.execute('PRAGMA foreign_keys=ON')
        self.db.execute('PRAGMA synchronous=FULL')
        try:
            with self.transaction():
                version = self.db.execute('PRAGMA user_version').fetchone()[0]
                if version == 0:
                    if self.db.execute('SELECT 1 FROM sqlite_schema LIMIT 1').fetchone():
                        raise ValueError('Unexpected unversioned queue database')
                    statement = ''
                    for line in Path(__file__).with_suffix('.sql').read_text(encoding='utf8').splitlines():
                        statement += line + '\n'
                        if sqlite3.complete_statement(statement):
                            self.db.execute(statement)
                            statement = ''
                elif version != 1:
                    raise ValueError(f'Unsupported queue schema {version}')
        except BaseException:
            self.db.close()
            raise

    @contextmanager
    def transaction(self):
        self.db.execute('BEGIN IMMEDIATE')
        try:
            yield
            self.db.commit()
        except BaseException:
            self.db.rollback()
            raise

    def now(self, delay=0):
        return stamp(self.clock() + timedelta(seconds=delay))

    def enqueue(self, intent):
        validate_intent(self.root, intent)
        with self.transaction():
            key = (intent['episode_id'], intent['brief_sha256'])
            old = self.db.execute('SELECT id FROM jobs WHERE episode_id=? AND brief_sha256=?', key).fetchone()
            if old:
                return old['id']
            return self.db.execute("INSERT INTO jobs(episode_id,brief_path,brief_sha256,due_at_utc,next_attempt_at_utc,state) VALUES(?,?,?,?,?,'queued')",
                                   (*[intent[k] for k in FIELDS], intent['due_at_utc'])).lastrowid

    def paused(self):
        return self.db.execute("SELECT value FROM settings WHERE key='paused'").fetchone()[0] == '1'

    def pause(self, value):
        with self.transaction():
            self.db.execute("UPDATE settings SET value=? WHERE key='paused'", ('1' if value else '0',))

    def change(self, job_id, retry):
        with self.transaction():
            where = "state='blocked'" if retry else "state IN ('queued','waiting_review','retry_wait','blocked')"
            if self.db.execute(f'UPDATE jobs SET state=?,next_attempt_at_utc=?,reason=? WHERE id=? AND {where}',
                               ('queued' if retry else 'cancelled', self.now(), '', job_id)).rowcount != 1:
                raise ValueError('Job does not allow this transition')

    def claim(self):
        with self.transaction():
            if self.paused():
                return None, False
            now = self.now()
            job = self.db.execute("SELECT * FROM jobs WHERE state='leased'").fetchone()
            recovering = job is not None
            if recovering and job['lease_until_utc'] > now:
                return None, False
            if not recovering:
                job = self.db.execute("SELECT * FROM jobs WHERE state IN ('queued','waiting_review','retry_wait') AND due_at_utc<=? AND next_attempt_at_utc<=? ORDER BY next_attempt_at_utc,due_at_utc,id LIMIT 1", (now, now)).fetchone()
            if job is None:
                return None, False
            token = uuid4().hex
            self.db.execute("UPDATE jobs SET state='leased',lease_token=?,lease_until_utc=? WHERE id=?", (token, self.now(LEASE_SECONDS), job['id']))
            return dict(job, lease_token=token), recovering

    def owned(self, job):
        row = self.db.execute("SELECT * FROM jobs WHERE id=? AND state='leased' AND lease_token=? AND lease_until_utc>?",
                              (job['id'], job['lease_token'], self.now())).fetchone()
        if row is None:
            raise RuntimeError('Queue lease lost')
        return row

    def renew(self, job):
        with self.transaction():
            self.owned(job)
            self.db.execute('UPDATE jobs SET lease_until_utc=? WHERE id=? AND lease_token=?',
                            (self.now(LEASE_SECONDS), job['id'], job['lease_token']))

    def stage_attempts(self, job, stage):
        return self.db.execute('SELECT count(*) FROM attempts WHERE job_id=? AND stage=?', (job['id'], stage)).fetchone()[0]

    def begin(self, job, stage):
        with self.transaction():
            current = self.owned(job)
            if self.paused():
                return None
            if self.stage_attempts(job, stage) >= MAX_ATTEMPTS:
                raise ValueError('Stage attempt limit reached')
            number = current['attempt_count'] + 1
            self.db.execute('UPDATE jobs SET attempt_count=? WHERE id=? AND lease_token=?', (number, job['id'], job['lease_token']))
            self.db.execute('INSERT INTO attempts(job_id,attempt_no,stage,started_at_utc) VALUES(?,?,?,?)', (job['id'], number, stage, self.now()))
            return number

    def finish(self, job, state, reason, *, delay=0, result=None, code=None, evidence=None, elapsed=None):
        with self.transaction():
            self.owned(job)
            self.db.execute('UPDATE attempts SET finished_at_utc=?,result=?,exit_code=?,evidence_json=?,elapsed_s=? WHERE job_id=? AND finished_at_utc IS NULL',
                            (self.now(), result or state, code, json.dumps(evidence), elapsed, job['id']))
            self.db.execute('UPDATE jobs SET state=?,next_attempt_at_utc=?,reason=?,lease_token=NULL,lease_until_utc=NULL WHERE id=? AND lease_token=?',
                            (state, self.now(delay), reason, job['id'], job['lease_token']))

    def inspect(self, job, adapter):
        path = validate_intent(self.root, dict(schema=1, **{k: job[k] for k in FIELDS}))
        status = adapter.status(path)
        target = self.root / 'output/episodes' / job['episode_id'] / job['brief_sha256']
        if (status['brief_sha256'] != job['brief_sha256'] or Path(status['episode']).resolve() != target.resolve()
                or any(not HASH.fullmatch(status[k]) for k in ('story_sha256', 'direction_sha256'))):
            raise ValueError('Status revision or episode binding differs')
        if status.get('evidence_note') or status.get('final_review_error'):
            raise ValueError(status.get('evidence_note') or status['final_review_error'])
        stage = status['next']
        if stage not in RUN | REVIEW | {READY}:
            raise ValueError('Unrecognized production stage')
        if stage == READY and (not HASH.fullmatch(status['final_review_sha256']) or not Path(status['release']).is_file()):
            raise ValueError('Verified local release evidence required')
        return path, status

    def run_once(self, adapter, inspect_only=False):
        def report(result, job=None, stage=None, reason=''):
            return dict(schema=1, result=result, job_id=job['id'] if job else None, production_next=stage, reason=reason)

        if self.paused():
            return report('paused')
        job, recovering = self.claim()
        if job is None:
            return report('paused' if self.paused() else 'idle')
        stage = None
        evidence = None
        code = elapsed = None

        def finish(state, reason='', delay=0, result=None):
            self.finish(job, state, reason, delay=delay, result=result, code=code, evidence=evidence, elapsed=elapsed)
            return report(result or state, job, stage, reason)

        try:
            if recovering:
                adapter.check_ownership(job)
            path, evidence = self.inspect(job, adapter)
            stage = evidence['next']
            pending = self.db.execute('SELECT stage FROM attempts WHERE job_id=? AND finished_at_utc IS NULL', (job['id'],)).fetchone()
            if stage == READY:
                return finish('ready', 'Verified local release')
            if stage in REVIEW:
                return finish('waiting_review', delay=30)
            if recovering and pending and pending['stage'] == stage:
                return finish('blocked', 'Interrupted attempt has no verified advance. Inspect before retry.')
            if recovering or inspect_only:
                return finish('queued', 'Status reconciled without dispatch', delay=30, result='advanced')
            adapter.preflight(job)
            attempt = self.begin(job, stage)
            if attempt is None:
                return finish('queued', result='paused')
            code, elapsed = adapter.run(path, job, stage, attempt, lambda: self.renew(job))
            _, after = self.inspect(job, adapter)
            if any(after[k] != evidence[k] for k in ('brief_sha256', 'story_sha256', 'direction_sha256')):
                raise ValueError('Production digests changed across dispatch')
            before, evidence, stage = stage, after, after['next']
            if code == 0 and stage == READY:
                return finish('ready', 'Verified local release')
            if code == 0 and stage in REVIEW:
                return finish('waiting_review', delay=30)
            if code == 0 and before == 'run_preview' and stage == 'run_final':
                return finish('queued', 'Preview complete and review verified', result='advanced')
            if code == 130 and stage == before and after.get('run', {}).get('state') == 'interrupted':
                count = self.stage_attempts(job, before)
                if count < MAX_ATTEMPTS:
                    return finish('retry_wait', 'Confirmed owned interruption', delay=30 * 2**(count-1))
            return finish('blocked', f'Production run needs review (exit {code})')
        except Deferred as exc:
            if recovering:
                # Persist the outstanding attempt until ownership can be reconciled.
                return report('blocked', job, stage, str(exc))
            return finish('retry_wait', str(exc), delay=60)
        except (ContractError, ValueError, KeyError, TypeError, OSError, subprocess.SubprocessError, SafetyStop) as exc:
            return finish('blocked', str(exc))


class Production:
    def __init__(self, root, logs):
        self.root = root
        self.logs = logs

    def command(self, verb, path, *args):
        return [str(Path(sys.executable).resolve()), '-B', '-X', 'utf8', str(self.root / 'produce.py'), verb, str(path), *args]

    def status(self, path):
        result = subprocess.run(self.command('status', path, '--for-queue'), cwd=self.root, capture_output=True,
                                encoding='utf8', timeout=60)
        if result.returncode:
            raise ValueError(f'Production status failed ({result.returncode}): {result.stderr[-1000:].strip()}')
        return json.loads(result.stdout)

    def check_ownership(self, job):
        revision = self.root / 'output/episodes' / job['episode_id'] / job['brief_sha256']
        try:
            with exclusive(revision), exclusive(self.root / 'cache/v74'):
                pass
        except (OSError, RuntimeError) as exc:
            raise Deferred('Episode or renderer writer ownership could not be cleared') from exc

    def preflight(self, job):
        self.check_ownership(job)
        check_media_host()
        try:
            Telemetry().preflight()
        except SafetyStop as exc:
            raise Deferred(str(exc)) from exc

    def run(self, path, job, stage, attempt, renew):
        self.logs.mkdir(parents=True, exist_ok=True)
        log = self.logs / f'{job["id"]}-{attempt}.log'
        # The shim only redirects output. The owned child still enters the normal CLI.
        shim = ('import subprocess,sys; from pathlib import Path; '
                'f=Path(sys.argv[1]).open("xb"); '
                'sys.exit(subprocess.run(sys.argv[2:],stdout=f,stderr=subprocess.STDOUT).returncode)')
        command = self.command('run', path, '--queue-stage', stage, '--expected-brief-sha256', job['brief_sha256'])
        started = time.monotonic()
        with OwnedJob([command[0], '-I', '-B', '-c', shim, str(log), *command], self.root) as child:
            while (exit_code := child.wait(5000)) is None:
                renew()
        return exit_code, round(time.monotonic() - started, 3)
