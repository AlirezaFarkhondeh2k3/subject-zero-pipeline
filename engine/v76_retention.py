"""Offline, revision-bound Shorts retention analysis; no platform operations."""
from __future__ import annotations
import csv, hashlib, io, re
from datetime import date, datetime, timezone
from decimal import Decimal, localcontext
from pathlib import Path
from v74_contract import load
from v74_media import canonical
from v76_production import Episode, require, verified, immutable, episode_lock, utc

RECIPE='v76b_1'
DECIMAL=re.compile(r'[+-]?(?:[0-9]+(?:\.[0-9]+)?|\.[0-9]+)\Z')
HEX=re.compile(r'[0-9a-f]{64}\Z')

def number(raw,where):
    require(isinstance(raw,str) and len(raw.strip())<=40 and DECIMAL.fullmatch(raw.strip()),f'Invalid decimal at {where}: {raw!r}')
    return Decimal(raw.strip())

def metadata(cohort=None,start_date=None,end_date=None,views=None,video_url=None,posted_date=None):
    out=dict(cohort=cohort,start_date=start_date,end_date=end_date,views=views,video_url=video_url,posted_date=posted_date)
    for k in ('start_date','end_date','posted_date'):
        if out[k] is not None:require(date.fromisoformat(out[k]).isoformat()==out[k],f'Expected ISO date: {k}')
    require(not start_date or not end_date or start_date<=end_date,'Date window reversed')
    require(views is None or type(views) is int and views>=0,'Views must be a nonnegative integer')
    require(cohort is None or isinstance(cohort,str) and bool(cohort.strip()),'Empty cohort')
    if video_url is not None:require(isinstance(video_url,str) and video_url.startswith(('https://www.youtube.com/','https://youtube.com/','https://youtu.be/','https://m.youtube.com/')),'Expected owner-supplied YouTube video URL')
    return out

def parse_csv(path,axis,unit,frames,position_column=None,retention_column=None):
    require(axis in ('seconds','percent') and unit in ('ratio','percent'),'Explicit axis and retention unit required')
    require(bool(position_column)==bool(retention_column),'Supply both column names or neither')
    pcol,rcol=position_column or 'position',retention_column or 'retention'
    require(pcol!=rcol,'Column mapping must be distinct')
    raw=Path(path).read_bytes();require(len(raw)<=5_000_000,'CSV exceeds 5 MB limit')
    reader=csv.DictReader(io.StringIO(raw.decode('utf-8-sig'),newline=''),strict=True)
    samples=[]
    try:
        fields=reader.fieldnames or [];require(len(fields)==len(set(fields)) and pcol in fields and rcol in fields,'Missing/duplicate CSV columns; confirm explicit mapping')
        for row in reader:
            require(None not in row and all(v is not None for v in row.values()),f'Malformed CSV row {reader.line_num}')
            samples.append([row[pcol].strip(),row[rcol].strip()])
            require(len(samples)<=20000,'Too many samples (limit 20000)')
    except csv.Error as e:raise ValueError(f'Malformed CSV: {e}') from e
    return dict(csv_sha256=hashlib.sha256(raw).hexdigest(),axis=axis,retention_unit=unit,columns=dict(position=pcol,retention=rcol),original_samples=samples)

def normalized(source,frames):
    require(type(frames) is int and frames>0,'Invalid measured frame duration')
    require(source['axis'] in ('seconds','percent') and source['retention_unit'] in ('ratio','percent'),'Invalid units')
    require(isinstance(source['csv_sha256'],str) and HEX.fullmatch(source['csv_sha256']),'Invalid source digest')
    rows=source['original_samples'];require(isinstance(rows,list) and 2<=len(rows)<=20000,'At least two samples required (limit 20000)')
    with localcontext() as ctx:
        ctx.prec=50;duration=Decimal(frames)/24;limit=duration if source['axis']=='seconds' else Decimal(100);prev=None;out=[]
        for i,row in enumerate(rows,1):
            require(isinstance(row,list) and len(row)==2,f'Invalid sample {i}')
            p=number(row[0],f'row {i} position');r=number(row[1],f'row {i} retention')
            require(0<=p<=limit and (prev is None or p>prev),f'Positions must be strictly increasing, unique and within media: row {i}')
            prev=p;t=p if source['axis']=='seconds' else p*duration/100;r=r*100 if source['retention_unit']=='ratio' else r
            require(0<=r<=1000,f'Retention outside 0–1000%: row {i}')
            out.append((float(t),float(r)))
        require(all(b[0]>a[0] for a,b in zip(out,out[1:])), 'Samples collapse at supported time precision')
    return out

def interval(timeline,a,b):
    hits=[]
    for s in timeline['shots']:
        if s['start_frame']/24<b and s['end_frame']/24>a:
            words=[{'text':w[0],'start_s':w[1],'end_s':w[2]} for w in s['word_rows'] if w[1]<b and w[2]>a]
            hits.append(dict(scene=s['id'],words=words))
    return hits

def at(samples,t):
    for a,b in zip(samples,samples[1:]):
        if t==a[0]:return dict(status='exact',retention_percent=a[1],bracket_s=[a[0],a[0]])
        if t==b[0]:return dict(status='exact',retention_percent=b[1],bracket_s=[b[0],b[0]])
        if a[0]<t<b[0]:
            if b[0]-a[0]>2:return dict(status='insufficient_resolution',retention_percent=None,bracket_s=[a[0],b[0]])
            return dict(status='interpolated',retention_percent=a[1]+(b[1]-a[1])*(t-a[0])/(b[0]-a[0]),bracket_s=[a[0],b[0]])
    return dict(status='outside_coverage',retention_percent=None,bracket_s=None)

def analyze(source,timeline,binding,fixture,meta):
    require(type(fixture) is bool,'Fixture flag must be boolean');require(meta==metadata(**meta),'Invalid metadata')
    frames=binding['duration_frames'];require(timeline['duration_frames']==frames,'Timeline duration differs from final')
    samples=normalized(source,frames);drops=[]
    for a,b in zip(samples,samples[1:]):
        if b[1]<a[1]:
            delta=a[1]-b[1];span=b[0]-a[0];rate=delta/span
            # Absurdly close decimal positions must not produce nonfinite rates.
            require(rate<float('inf'),'Drop rate exceeds numeric precision')
            drops.append(dict(start_s=a[0],end_s=b[0],drop_pp=delta,drop_pp_per_s=rate,retention_start_percent=a[1],retention_end_percent=b[1],resolution='broad' if span>2 else 'local',intersections=interval(timeline,a[0],b[0])))
    drops.sort(key=lambda d:(-d['drop_pp'],d['start_s']))
    return dict(schema=1,recipe=RECIPE,**binding,data_kind='synthetic_fixture' if fixture else 'owner_supplied_observation',metadata=meta,source=source,duration_s=frames/24,coverage_s=[samples[0][0],samples[-1][0]],sample_count=len(samples),samples=[dict(seconds=t,retention_percent=r) for t,r in samples],early_retention={str(t):at(samples,t) for t in (1,2,3,5)},largest_drops=drops[:10],fastest_drops=sorted(drops,key=lambda d:(-d['drop_pp_per_s'],d['start_s']))[:10],comparability='Not established; match cohort, observation age/window, traffic mix and format; do not pool fixtures and observations.',limitations=['Adjacent changes are associations, not causes.','Sparse brackets cannot locate the exact drop within the interval.','Views and cohort are owner supplied; no platform verification.','Retention above 100% may reflect rewatches, not unique viewers.'])

def final_evidence(e):
    status=e.status();require(status.get('next')=='owner_final_review',f'Verified final release required: {status.get("evidence_note",status.get("next"))}')
    release_path=verified(e.root,status['run']['release']);release=load(release_path);f=release['final'];m=load(verified(e.root,f['manifest']));timeline=load(verified(e.root,m['artifacts']['timeline.json']))
    require(m['duration_frames']==f['duration_frames']==timeline['duration_frames'],'Final duration mismatch')
    require(all(release.get(k)==v for k,v in e.hashes.items()),'Release revision mismatch')
    return dict(**e.hashes,final_manifest_sha256=f['manifest']['sha256'],final_media_sha256=f['media']['sha256'],timeline_sha256=m['artifacts']['timeline.json']['sha256'],duration_frames=f['duration_frames']),timeline

def review_path(e,manifest_hash):
    require(isinstance(manifest_hash,str) and HEX.fullmatch(manifest_hash),'Invalid final manifest digest')
    return e.approvals/('final_'+manifest_hash+'.json')

def final_review(e,media_hash,approver='owner'):
    with episode_lock(e.dir):
        binding,_=final_evidence(e);require(binding['final_media_sha256']==media_hash,'Final hash differs; review the current final')
        require(isinstance(approver,str) and bool(approver.strip()),'Final reviewer required')
        release=e.status()['run']['release'];expected=dict(schema=1,**binding,release_sha256=release['sha256'],decision='accepted_for_local_export')
        path=review_path(e,binding['final_manifest_sha256'])
        if path.exists():
            old=load(path);require(all(old.get(k)==v for k,v in expected.items()),'Final review does not bind exact release');return old
        result=dict(**expected,approved_at_utc=utc(),approver=approver);immutable(path,result);return result

def reviewed_status(e,status=None):
    s=e.status() if status is None else status
    if s['next']!='owner_final_review':return s
    try:
        release=load(verified(e.root,s['run']['release']));f=release['final'];require(f==s['run']['final'],'Final state differs from verified release');path=review_path(e,f['manifest']['sha256'])
        s['final_sha256']=f['media']['sha256']
        if not path.is_file():return s
        a=load(path);m=load(verified(e.root,f['manifest']))
        expected=dict(schema=1,**e.hashes,final_manifest_sha256=f['manifest']['sha256'],final_media_sha256=f['media']['sha256'],timeline_sha256=m['artifacts']['timeline.json']['sha256'],duration_frames=f['duration_frames'],release_sha256=s['run']['release']['sha256'],decision='accepted_for_local_export')
        require(all(a.get(k)==v for k,v in expected.items()),'Final review evidence changed')
        require(isinstance(a.get('approver'),str) and a['approver'].strip() and datetime.fromisoformat(a['approved_at_utc']).tzinfo is not None,'Invalid final review metadata')
        s.update(next='ready_for_local_export',final_review=str(path),final_review_sha256=canonical(a))
    except (OSError,ValueError,KeyError,TypeError) as exc:s['final_review_error']=str(exc)
    return s

def record(e,kind,data,out):
    path=e.dir/'analysis'/kind/(canonical(data)+'.json');immutable(path,data)
    if out is not None:immutable(Path(out),data)
    return dict(path=str(path),export=str(out) if out is not None else None,report=data)

def import_retention(e,path,axis,unit,fixture,meta,out=None,position_column=None,retention_column=None):
    with episode_lock(e.dir):
        binding,timeline=final_evidence(e);source=parse_csv(path,axis,unit,binding['duration_frames'],position_column,retention_column)
        # The shipped fixture must never be accidentally labeled as a real observation.
        shipped=Path(__file__).resolve().parent.parent/'stories/fixtures/v76_retention.csv'
        if shipped.is_file() and hashlib.sha256(shipped.read_bytes()).hexdigest()==source['csv_sha256']:
            require(fixture,'Shipped synthetic data requires --fixture')
        return record(e,'retention',analyze(source,timeline,binding,fixture,meta),out)

def hypothesis(report):
    drops=report['largest_drops'];local=next((d for d in drops if d['resolution']=='local'),None)
    if not local:
        change=None;metric=None;reason='No sufficiently localized decline; collect denser samples before selecting a creative change.'
    elif local['start_s']<3:
        change='Make the opening anomaly visually legible earlier; change only opening clarity.';metric='Retention at 3 seconds (percentage points)';reason='A measured decline overlaps the opening; the cause is unknown.'
    else:
        change='Test moving the next visible reveal earlier, while preserving the hook, narration style and captions.';metric=f'Retention change across a matched narrative beat; compare 3-second retention as a guard.';reason='A localized decline overlaps a later beat; timing is a hypothesis, not a diagnosis.'
    return dict(schema=1,recipe=RECIPE,analysis_sha256=canonical(report),brief_sha256=report['brief_sha256'],final_manifest_sha256=report['final_manifest_sha256'],data_kind=report['data_kind'],status='candidate_only_owner_selection_required' if change else 'insufficient_evidence',evidence=local,proposed_change=change,reason=reason,metric=metric,comparison_conditions=['Use real observations only for creative decisions; synthetic fixtures demonstrate tooling only.','Use matched cohort, traffic mix, format, duration and observation age; report views and uncertainty.','Change one creative factor and preserve other major factors when possible.','Owner must select the hypothesis and author/approve a new brief revision; never alter approved media.'])

def feedback(e,analysis_path,out=None):
    with episode_lock(e.dir):
        binding,timeline=final_evidence(e);report=load(analysis_path)
        require(report.get('data_kind') in ('synthetic_fixture','owner_supplied_observation'),'Invalid data kind')
        expected=analyze(report['source'],timeline,binding,report['data_kind']=='synthetic_fixture',report['metadata'])
        require(canonical(report)==canonical(expected),'Analysis does not match verified final, inputs or current recipe')
        # Require original import in this revision; external edits are not accepted.
        original=e.dir/'analysis'/'retention'/(canonical(report)+'.json');require(original.is_file() and canonical(load(original))==canonical(report),'Analysis not imported for this revision')
        return record(e,'feedback',hypothesis(report),out)

def history(root,episode_id=None):
    root=Path(root).resolve();base=root/'output/episodes';rows=[]
    for brief_path in base.glob('*/*/brief.json'):
        if episode_id is not None and brief_path.parent.parent.name!=episode_id:continue
        item=dict(id=brief_path.parent.parent.name,brief_sha256=brief_path.parent.name,revision=str(brief_path.parent),updated_at_utc=None)
        try:
            b=load(brief_path);e=Episode(root,b);require(e.dir==brief_path.parent,'Revision path mismatch');s=reviewed_status(e);r=s.get('run',{});item.update(updated_at_utc=r.get('updated_at_utc'),state=r.get('state'),next=s['next'],title=b['title'],final=s.get('final'),final_qc=s.get('final_qc'),release=s.get('release'),final_review=s.get('final_review'),evidence_note=s.get('evidence_note') or s.get('story_gate'),resume_error=r.get('error'))
            if item['updated_at_utc']:require(datetime.fromisoformat(item['updated_at_utc']).tzinfo is not None,'Timestamp missing timezone')
            observations=[]
            for ap in (e.dir/'analysis/retention').glob('*.json'):
                try:
                    a=load(ap);require(ap.stem==canonical(a) and a['brief_sha256']==e.hashes['brief_sha256'],'Analysis digest/revision mismatch');observations.append(dict(path=str(ap),data_kind=a['data_kind'],final_manifest_sha256=a['final_manifest_sha256'],metadata=a['metadata'],early_retention=a['early_retention']))
                except (ValueError,OSError,KeyError,TypeError) as exc:observations.append(dict(path=str(ap),error=str(exc)))
            item['retention']=sorted(observations,key=lambda x:x['path'])
        except (ValueError,OSError,KeyError,TypeError) as exc:item['evidence_note']=str(exc);item['updated_at_utc']=None
        rows.append(item)
    def sortkey(r):return (datetime.fromisoformat(r['updated_at_utc']).astimezone(timezone.utc) if r['updated_at_utc'] else datetime.min.replace(tzinfo=timezone.utc),r['id'],r['brief_sha256'])
    return dict(schema=1,order='oldest_to_newest_utc',episodes=sorted(rows,key=sortkey),note='Read-only history; observations listed separately, no automatic cross-cohort ranking or platform verification.')
