"""Summarize real queue observations and evaluate a matched sustained trial."""
from collections import defaultdict
from contextlib import closing
from math import ceil, floor, isfinite
import sqlite3

from phase6_schedule import DIGEST
from v74_contract import load


def nearest_rank(values, quantile):
    return sorted(values)[ceil(quantile*len(values))-1] if values else None


def history(root):
    base = root/'cache/production_queue'
    result = []
    for path in (base/'phase3_live.sqlite3', base/'phase3_finals.sqlite3', *sorted(base.glob('p6_measure_*.sqlite3'))):
        if not path.exists():
            continue
        with closing(sqlite3.connect(path.resolve().as_uri()+'?mode=ro', uri=True)) as db:
            db.row_factory = sqlite3.Row
            rows = db.execute('''SELECT j.episode_id,j.brief_sha256,j.state,a.stage,a.attempt_no,a.result,a.elapsed_s
                             FROM jobs j LEFT JOIN attempts a ON j.id=a.job_id ORDER BY j.id,a.attempt_no''')
            result.extend(dict(row, database=path.name) for row in rows)
    observations = [load(path) for path in sorted(base.glob('p6_measure_*.measurement.json'))]
    warm = [load(path) for path in sorted(base.glob('p6_warm_*.measurement.json'))]
    counted = {profile: len({row['brief_sha256'] for row in result if row['stage']=='run_'+profile and
                            row['result']=='waiting_review' and row['elapsed_s'] is not None})
               for profile in ('preview','final')}
    warmed = {profile: len({row['brief_sha256'] for row in warm if row['profile']==profile and
                           row['exact_reuse'] is True and row['elapsed_s'] is not None})
              for profile in ('preview','final')}
    local_approved = len({row['brief_sha256'] for row in result if row['database']=='phase3_finals.sqlite3' and row['state']=='ready'})
    return dict(preview_timed=counted['preview'], final_timed=counted['final'], approved_final_history=local_approved,
                warm_preview_timed=warmed['preview'], warm_final_timed=warmed['final'],
                attempts=result, controlled_measurements=observations, warm_measurements=warm,
                accepted_capacity=None, state='sustained_matched_trial_pending')


def evaluate(rows, approvals, serial_minutes, review_minutes, *, prior_revisions=None):
    """Use separately recorded review labor and include failed/revised technical time."""
    if not all(type(value) in (int,float) and isfinite(value) and value > 0 for value in (serial_minutes,review_minutes)):
        raise ValueError('Record positive available serial and owner-review minutes')
    if (not isinstance(approvals, list) or any(not isinstance(r,str) or not DIGEST.fullmatch(r) for r in approvals) or
            len(approvals)!=len(set(approvals))):
        raise ValueError('Approved benchmark revisions must be distinct exact SHA-256 digests')
    grouped = {revision: [] for revision in approvals}
    prior_revisions = prior_revisions or {}
    stages = defaultdict(list)
    observed = defaultdict(list)
    revised_attempts = 0
    seen = set()
    resources = ('peak_ram_mib','peak_gpu_c','peak_vram_mib','energy_wh')
    for row in rows:
        revision, profile, mode, attempt = (row[key] for key in ('brief_sha256','profile','cache_mode','attempt'))
        accepted = revision if revision in grouped else prior_revisions.get(revision)
        key = (revision,profile,mode,attempt)
        if (accepted not in grouped or profile not in ('preview','final') or mode not in ('cold','warm') or
                type(attempt) is not int or attempt < 1 or key in seen or
                row['outcome'] not in ('pass','warn','failed','blocked')):
            raise ValueError('Each observation needs a verified revision lineage and an exact attempt, profile and outcome')
        for field in ('elapsed_s','review_s',*resources):
            value = row.get(field)
            if value is not None and (type(value) not in (int,float) or not isfinite(value) or value < 0):
                raise ValueError('Observations must be nonnegative and unknown values null')
            if value is not None and field in resources:
                observed[field].append(value)
        timings = row.get('stage_seconds',{})
        if not isinstance(timings,dict):
            raise ValueError('Stage timings must map a stage name to seconds')
        for label, seconds in timings.items():
            if not isinstance(label,str) or not label or type(seconds) not in (int,float) or not isfinite(seconds) or seconds < 0:
                raise ValueError('Instrumented stage timings must be finite nonnegative seconds')
            stages[f'{profile}_{mode}:{label}'].append(seconds)
        seen.add(key)
        grouped[accepted].append(row)
        revised_attempts += revision != accepted
    profiles = {(p,m) for p in ('preview','final') for m in ('cold','warm')}
    missing, technical, review = [], [], []
    for revision, attempts in grouped.items():
        successful = {(r['profile'],r['cache_mode']) for r in attempts if r['brief_sha256']==revision and
                      r['outcome'] in ('pass','warn') and r.get('elapsed_s') is not None}
        readings = [r['review_s'] for r in attempts if r.get('review_s') is not None]
        if successful != profiles or any(r.get('elapsed_s') is None for r in attempts) or not readings or not sum(readings):
            missing.append(revision)
        else:
            # Warm diagnostic replays are reported separately from normal cold production labor.
            technical.append(sum(r['elapsed_s'] for r in attempts if r['cache_mode']=='cold') / 60)
            review.append(sum(readings) / 60)
    p95 = nearest_rank(technical,.95)
    reviews_p95 = nearest_rank(review,.95)
    stage = {}
    for p,m in sorted(profiles):
        values = [r['elapsed_s'] for r in rows if (r['profile'],r['cache_mode'])==(p,m) and r.get('elapsed_s') is not None]
        stage[p+'_'+m] = dict(count=len(values), p50_seconds=nearest_rank(values,.5), p95_seconds=nearest_rank(values,.95))
    complete = len(grouped) >= 10 and not missing and p95 is not None and p95>0
    capacity = min(floor(serial_minutes*.8/p95),floor(review_minutes/reviews_p95)) if complete else None
    return dict(state='measured' if complete else 'incomplete', matched=len(technical), target=10,
                missing=missing, profile_summary=stage, cold_p95_minutes=p95, review_p95_minutes=reviews_p95,
                revised_attempts=revised_attempts,
                stage_summary={name:dict(count=len(values), p50_seconds=nearest_rank(values,.5),
                                    p95_seconds=nearest_rank(values,.95)) for name,values in sorted(stages.items())},
                resource_maxima={field:max(observed[field],default=None) for field in resources},
                accepted_capacity=capacity, meets_five=capacity >= 5 if capacity is not None else None)
