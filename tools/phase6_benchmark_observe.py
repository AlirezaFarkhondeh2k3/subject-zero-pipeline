"""Measure one guarded local benchmark dispatch, without admitting other jobs."""
import argparse
from contextlib import closing
from datetime import datetime, timezone
import json
from pathlib import Path
import re
import sqlite3
import subprocess
import sys
import time

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'engine'))
from production_queue import Production, Queue, stamp
from v4_cache import Asset, exclusive, save
from v74_contract import load
from v74_media import canonical, preflight
from v75_runner import inspect_asset, runtime_identity, signatures, version, voice_identity
from v76_production import Episode, current_candidate, episode_lock, require, verified
from v76_retention import reviewed_status


def picture_seconds(log):
    """Extract the renderer's own completed timings, keeping retries in the log."""
    elapsed = {}
    picture = None
    if not log.is_file():
        return elapsed
    for line in log.read_text(encoding='utf-8',errors='replace').splitlines():
        if line.startswith('STAGE '):
            match = re.match(r'STAGE (picture:beat_\d+):',line)
            picture = match[1] if match else None
        if picture:
            match = re.match(r'done .* \d+ frames (\d+(?:\.\d+)?)s$',line)
            if match:
                elapsed[picture] = float(match[1])
                picture = None
    return elapsed


def measure(brief_path, profile, python, resume=False):
    import psutil

    brief_path = brief_path.resolve()
    brief = load(brief_path)
    episode, revision = brief['id'], canonical(brief)
    base = ROOT / 'cache/production_queue'
    intent = dict(schema=1, episode_id=episode, brief_path=brief_path.relative_to(ROOT).as_posix(),
                  brief_sha256=revision, due_at_utc=stamp(datetime.now(timezone.utc)))
    expected = 'run_' + profile
    status = json.loads(subprocess.check_output([str(python), '-B', '-X', 'utf8', 'produce.py', 'status',
                                                 str(brief_path), '--for-queue'], cwd=ROOT, timeout=60))
    if status.get('next') != expected or status.get('evidence_note'):
        raise ValueError(f'Production approval gate requires {expected}; current stage is {status.get("next")}')
    name = f'p6_measure_{profile}_{revision[:20]}.sqlite3'
    path = base / name
    with closing((queue := Queue(ROOT, path)).db):
        rows = queue.db.execute('SELECT id,brief_sha256,state,attempt_count FROM jobs').fetchall()
        if rows:
            if not resume or len(rows)!=1 or rows[0]['brief_sha256']!=revision or rows[0]['state'] not in (
                    'queued','retry_wait','blocked','leased'):
                raise ValueError(f'Existing benchmark dispatch {name} requires reconciliation before reuse')
            if rows[0]['state']=='blocked':
                queue.change(rows[0]['id'],retry=True)
            job, prior_attempts = rows[0]['id'], rows[0]['attempt_count']
        else:
            if resume:
                raise ValueError('Resume requires an existing isolated benchmark job')
            job, prior_attempts = queue.enqueue(intent), 0
    command = [str(python), '-B', '-X', 'utf8', 'produce_queue.py', '--database', name, 'run-once']
    started = time.monotonic()
    peak_rss, min_free = 0, psutil.virtual_memory().available
    with subprocess.Popen(command, cwd=ROOT, stdout=subprocess.PIPE, stderr=subprocess.PIPE, encoding='utf8') as child:
        process = psutil.Process(child.pid)
        while child.poll() is None:
            try:
                used = 0
                for process_item in [process, *process.children(recursive=True)]:
                    try:
                        used += process_item.memory_info().rss
                    except psutil.Error:
                        pass
                peak_rss = max(peak_rss, used)
                min_free = min(min_free, psutil.virtual_memory().available)
            except psutil.Error:
                pass
            time.sleep(3)
        stdout, stderr = child.communicate()
    with closing(sqlite3.connect(path.as_uri()+'?mode=ro', uri=True)) as db:
        attempt = db.execute('''SELECT attempt_no,result,elapsed_s FROM attempts WHERE job_id=? AND attempt_no>?
                             ORDER BY attempt_no DESC LIMIT 1''',(job,prior_attempts)).fetchone()
    result = json.loads(stdout) if stdout.strip() else dict(result='wrapper_error', detail=stderr[-1000:])
    at = datetime.now(timezone.utc)
    report = dict(schema=1, episode_id=episode, brief_sha256=revision, profile=profile,
                  measured_at_utc=stamp(at), database=name, result=result,
                  attempt=attempt[0] if attempt else None, elapsed_s=attempt[2] if attempt else None,
                  observer_elapsed_s=round(time.monotonic()-started,3),
                  stage_seconds=picture_seconds(base/Path(name).stem/f'{job}-{attempt[0]}.log') if attempt else {},
                  peak_ram_mib=round(peak_rss/2**20,2) if peak_rss else None,
                  min_free_gib=round(min_free/2**30,3), peak_gpu_c=None, peak_vram_mib=None,
                  energy_wh=None, review_s=None)
    artifact = base / Path(name).with_suffix('.measurement.json')
    if artifact.exists():
        artifact = base/(Path(name).stem+'_'+at.strftime('%Y%m%dT%H%M%S%fZ')+'.measurement.json')
    save(artifact, report)
    print(json.dumps(report), flush=True)
    return child.returncode


def warm(brief_path, profile):
    episode = Episode(ROOT,load(brief_path))
    revision = episode.hashes['brief_sha256']
    base = ROOT/'cache/production_queue'
    name = f'p6_warm_{profile}_{revision[:20]}'
    with exclusive(base):
        saved = [load(path) for path in base.glob(name+'*.measurement.json')]
        require(not any(row.get('exact_reuse') is True for row in saved),
                'Preserve the existing warm measurement for this revision and profile')
        attempt = 1
        while True:
            label = name if attempt==1 else f'{name}_{attempt:03d}'
            evidence = base/(label+'.measurement.json')
            log = base/(label+'.log')
            if not evidence.exists() and not log.exists():
                break
            attempt += 1
        Production(ROOT,base).preflight(dict(episode_id=episode.brief['id'],brief_sha256=revision))
        with episode_lock(episode.dir):
            episode.require_story(quality_required=True)
            if profile=='final':
                require(reviewed_status(episode,episode.status(quality_required=True))['next']=='ready_for_local_export',
                        'Warm final measurement requires an existing exact owner-approved final')
            candidate = episode.candidate(profile)
            require(candidate==current_candidate(ROOT,episode.story,profile), 'Current renderer candidate differs')
            manifest_path = verified(ROOT,candidate['manifest'])
            manifest = load(manifest_path)
            require(load(manifest_path.parent.parent/'latest.json')['manifest']==candidate['manifest'],
                    'The renderer latest pointer differs from the exact candidate')
            journal = load(ROOT/'cache/v75/runs'/episode.story['id']/candidate['production_sha256']/profile/'run.json')
            _, runtime, node = preflight(ROOT,profile)
            require(manifest['runtime']==runtime_identity(runtime,node,ROOT,profile)
                    and journal['stages']['voice']['inputs']['model']==voice_identity(episode.story),
                    'Renderer or narration runtime changed since the exact candidate')
            for label, stage in journal['stages'].items():
                if label=='qc':
                    continue
                inputs = stage['inputs']
                if 'code' in inputs:
                    require(signatures(inputs['code'])==inputs['code'],f'{label} dependencies changed')
                if 'packages' in inputs:
                    require(all(version(package)==saved for package,saved in inputs['packages'].items()),
                            f'{label} packages changed')
                asset = Asset(ROOT/'cache/v75/assets',stage['stage'],inputs,stage['names'])
                require(inspect_asset(asset)[0]=='ready' and load(asset.folder/'ready.json')==stage['manifest'],
                        f'{label} must reuse the recorded cache generation')
            started = time.monotonic()
            with log.open('xb') as stream:
                result = subprocess.run([sys.executable,'-B',str(ROOT/'engine/render_v74.py'),str(episode.story_path),
                                         '--'+profile,'--resume','--root',str(ROOT)],cwd=ROOT,stdout=stream,
                                        stderr=subprocess.STDOUT)
            elapsed = round(time.monotonic()-started,3)
            lines = [line for line in log.read_text(encoding='utf8',errors='replace').splitlines() if line.startswith('STAGE ')]
            stages = {line.split(': ',1)[0][6:] for line in lines if line.endswith(': reused')}
            matched = (result.returncode==0 and len(lines)==len(stages) and stages==journal['stages'].keys() and
                       current_candidate(ROOT,episode.story,profile)==candidate)
            report = dict(schema=1,episode_id=episode.brief['id'],brief_sha256=revision,profile=profile,cache_mode='warm',
                          attempt=attempt,elapsed_s=elapsed,stage_seconds={},peak_ram_mib=None,peak_gpu_c=None,peak_vram_mib=None,
                          energy_wh=None,review_s=None,outcome=candidate['qc_status'] if matched else 'failed',
                          exact_reuse=matched,media_sha256=candidate['media']['sha256'],manifest_sha256=candidate['manifest']['sha256'],
                          measured_at_utc=stamp(datetime.now(timezone.utc)),log=log.name,reused_stages=sorted(stages))
            save(evidence,report)
            print(json.dumps(report),flush=True)
            return 0 if matched else 3


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('brief', type=Path)
    parser.add_argument('--profile', choices=('preview','final'), default='preview')
    parser.add_argument('--python', type=Path, default=Path(sys.executable), help='Installed voiceover interpreter for the guarded queue')
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument('--resume', action='store_true', help='Resume the matching isolated queue after reconciliation')
    modes.add_argument('--warm', action='store_true', help='Measure guarded reuse of an existing exact candidate with voiceover Python')
    options = parser.parse_args()
    try:
        result = warm(options.brief,options.profile) if options.warm else measure(
            options.brief,options.profile,options.python.resolve(),options.resume)
    except (ValueError,RuntimeError,OSError,KeyError,subprocess.SubprocessError) as error:
        print('BENCHMARK_STOP:',error,file=sys.stderr)
        result = 2
    sys.exit(result)
