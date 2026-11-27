"""Build and verify delivery operations for an exact private release package."""
import json
from urllib.parse import urlencode
from uuid import uuid4

from phase6_schedule import CHANNEL_ID, LEAD, aware, need, utc_text
from v74_contract import load
from v74_media import canonical
from v75_qc import safe_path
from v76_production import verified
from youtube_api import APIError, DATA_API, VIDEO_ID, expect, upload_metadata
from youtube_private import studio_observation


PREFIX = 'https://www.googleapis.com/upload/youtube/v3/'
FORCE_SSL = 'https://www.googleapis.com/auth/youtube.force-ssl'
UPLOAD = 'https://www.googleapis.com/auth/youtube.upload'
WRITE = 'https://www.googleapis.com/auth/youtube'
COST = {'channels.list':1,'videos.list':1,'videos.update':50,'thumbnails.set':50,
        'captions.list':50,'captions.insert':400}


def plan(package, release_sha256, disclosure_required=True):
    captions = package['captions']['separate_track']
    thumbnail = package.get('thumbnail')
    snippet = upload_metadata(dict(metadata=package['metadata_draft'],
                                  synthetic_disclosure=dict(decision='required' if disclosure_required else 'not_required')),
                              'szrelease-'+release_sha256)['snippet']
    actions = ['metadata'] + (['thumbnail'] if package.get('thumbnail') else []) + ['captions']
    calls = {'channels.list':8 if package.get('thumbnail') else 6,'videos.list':8 if package.get('thumbnail') else 6,
             'videos.update':2,'captions.list':2,'captions.insert':1}
    if package.get('thumbnail'):
        calls['thumbnails.set'] = 1
    return dict(channel_id=CHANNEL_ID, release_sha256=release_sha256, report_sha256=package['report_sha256'],
                media_sha256=package['final_media_sha256'], metadata=snippet,
                thumbnail=thumbnail['artifact'] if thumbnail else None,
                caption_track=dict(language=captions['language'], name=f'{captions["name"]} [{captions["artifact"]["sha256"][:12]}]',
                                   artifact=captions['artifact']), actions=actions,
                scopes={'metadata':FORCE_SSL,'thumbnail':UPLOAD,'captions':FORCE_SSL,'schedule':FORCE_SSL},
                estimate=dict(upload_bucket_calls=1, search_bucket_calls=0, other_units=sum(COST[k]*n for k,n in calls.items()),
                              call_counts=calls, excludes_retries_and_processing_polls=True))


def verified_package(root, record):
    package = load(safe_path(root, record['package_path']))
    need(canonical(package)==record['package_sha256'] and package['report_sha256']==record['report_sha256'] and
         package['final_media_sha256']==record['media_sha256'], 'Approved delivery package changed')
    config = plan(package, record['release_sha256'], record['disclosure_required'])
    for entry in (config['caption_track']['artifact'],config['thumbnail']):
        if entry:
            verified(root,entry)
    return config


def private_video(api, video_id):
    if not isinstance(video_id,str) or not VIDEO_ID.fullmatch(video_id):
        raise APIError('invalid_private_video_id')
    api.channel(CHANNEL_ID)
    video = api.video(video_id)
    status = video.get('status', {})
    if (video.get('id') != video_id or video.get('snippet',{}).get('channelId') != CHANNEL_ID or
            status.get('privacyStatus') != 'private' or 'publishAt' in status or
            status.get('uploadStatus') != 'processed' or video.get('processingDetails',{}).get('processingStatus') != 'succeeded'):
        raise APIError('delivery_requires_exact_processed_unscheduled_private_video')
    return video


def json_put(api, part, data):
    result = api.request('PUT', DATA_API+'videos?'+urlencode({'part':part}),
                         {'Content-Type':'application/json; charset=UTF-8'},
                         json.dumps(data, ensure_ascii=False).encode('utf-8'))
    return expect(result, 200).json()


def schedule_payload(video, channel_id, video_id, scheduled_at, now, *, disclosure, studio_disclosure=None):
    need(channel_id==CHANNEL_ID and video['id']==video_id and video['snippet']['channelId']==CHANNEL_ID,
         'Schedule must address the exact SUBJECT ZERO video')
    status = video['status']
    observed = status.get('containsSyntheticMedia', studio_disclosure)
    need(status['privacyStatus']=='private' and 'publishAt' not in status and status['uploadStatus']=='processed' and
         video['processingDetails']['processingStatus']=='succeeded' and
         status.get('selfDeclaredMadeForKids') is False and type(disclosure) is bool and observed is disclosure,
         'Scheduling needs fresh private visibility, processing and verified owner settings')
    when = aware(scheduled_at)
    need(when>now+LEAD, 'Reject late or insufficient lead time before any scheduling write')
    settings = {key:status[key] for key in ('license','embeddable','publicStatsViewable','selfDeclaredMadeForKids') if key in status}
    settings.update(privacyStatus='private', publishAt=utc_text(when), containsSyntheticMedia=disclosure)
    return dict(id=video_id, status=settings)


class YouTubeSchedule:
    """Wire adapter for an exact, already delivered video. The offline CLI does not enable it."""

    def __init__(self, api, scopes, record, video_id, clock, studio_evidence=None):
        self.api, self.scopes, self.record = api, scopes, record
        self.video_id, self.clock, self.studio_evidence = video_id, clock, studio_evidence
        need(record['channel_id']==CHANNEL_ID and VIDEO_ID.fullmatch(video_id), 'Use one exact SUBJECT ZERO video')

    def _video(self, channel_id, video_id):
        need((channel_id,video_id)==(CHANNEL_ID,self.video_id), 'Unexpected scheduled video binding')
        self.api.channel(CHANNEL_ID)
        video = self.api.video(video_id)
        need(video.get('id')==video_id and video.get('snippet',{}).get('channelId')==CHANNEL_ID,
             'Unexpected scheduled video identity')
        return video

    def _disclosure(self, video):
        status = video['status']
        expected = self.record['disclosure_required']
        if 'containsSyntheticMedia' not in status:
            studio_observation(self.studio_evidence,self.record,self.video_id,self.clock().timestamp(),expected)
        elif status['containsSyntheticMedia'] is not expected:
            raise APIError('scheduled_video_disclosure_mismatch')
        return expected

    def read(self, channel_id, video_id):
        video = self._video(channel_id,video_id)
        status = video['status']
        at = status.get('publishAt')
        published = video['snippet'].get('publishedAt')
        info = dict(channel_id=CHANNEL_ID,id=video_id,visibility=status.get('privacyStatus'),
                    publish_at=utc_text(aware(at)) if at else None,
                    published_at=utc_text(aware(published)) if published else None,eligible=False)
        if info['visibility']=='private' and not at and status.get('selfDeclaredMadeForKids') is False and (
                status.get('uploadStatus')=='processed' and video['processingDetails']['processingStatus']=='succeeded'):
            info['eligible'] = self._disclosure(video) is self.record['disclosure_required']
        return info

    def schedule(self, channel_id, video_id, when):
        allow('schedule',self.scopes,True,True)
        video = self._video(channel_id,video_id)
        disclosure = self._disclosure(video)
        body = schedule_payload(video,channel_id,video_id,when,self.clock(),disclosure=disclosure,
                                studio_disclosure=disclosure)
        if json_put(self.api,'status',body).get('id')!=video_id:
            raise APIError('schedule_update_identity_unverified')

    def cancel(self, channel_id, video_id, expected_time):
        allow('schedule',self.scopes,True,True)
        video = self._video(channel_id,video_id)
        status = video['status']
        need(status['privacyStatus']=='private' and status.get('publishAt') and
             aware(status['publishAt'])==aware(expected_time) and self.clock()<aware(expected_time) and
             status.get('selfDeclaredMadeForKids') is False, 'Cancellation needs the exact pending private schedule')
        preserved = {key:status[key] for key in ('license','embeddable','publicStatsViewable','selfDeclaredMadeForKids') if key in status}
        preserved.update(privacyStatus='private',containsSyntheticMedia=self._disclosure(video))
        if json_put(self.api,'status',dict(id=video_id,status=preserved)).get('id')!=video_id:
            raise APIError('schedule_cancel_identity_unverified')


def allow(action, scopes, approved, remote_authorized):
    if not remote_authorized or not approved:
        raise APIError('delivery_write_requires_exact_package_and_remote_authorization')
    allowed = {UPLOAD,WRITE,FORCE_SSL} if action=='thumbnail' else {FORCE_SSL} if action=='captions' else {WRITE,FORCE_SSL}
    if not allowed.intersection(scopes):
        raise APIError('additional_oauth_scope_required')


def metadata_matches(snippet, expected):
    return all((isinstance(snippet.get(k),list) and sorted(snippet[k])==sorted(v)) if k=='tags' else snippet.get(k)==v
               for k,v in expected.items())


def deliver_metadata(api, video_id, expected, scopes, *, approved=False, remote_authorized=False, before_write=None,
                     prior_submission=False):
    allow('metadata', scopes, approved, remote_authorized)
    video = private_video(api, video_id)
    if not metadata_matches(video['snippet'], expected):
        if prior_submission:
            raise APIError('metadata_completion_needs_reconciliation')
        if before_write:
            before_write()
        if json_put(api,'snippet',dict(id=video_id,snippet=expected)).get('id') != video_id:
            raise APIError('metadata_update_identity_unverified')
    current = private_video(api, video_id)
    if not metadata_matches(current['snippet'],expected):
        raise APIError('metadata_readback_mismatch')
    if current['snippet'].get('defaultAudioLanguage') != video['snippet'].get('defaultAudioLanguage'):
        raise APIError('metadata_audio_language_changed')
    return dict(video_id=video_id,state='verified')


def deliver_thumbnail(root, api, video_id, entry, scopes, *, approved=False, remote_authorized=False, before_write=None):
    allow('thumbnail', scopes, approved, remote_authorized)
    private_video(api, video_id)
    binary = verified(root, entry).read_bytes()
    if binary.startswith(b'\xff\xd8') and binary.endswith(b'\xff\xd9'):
        mime = 'image/jpeg'
    elif binary.startswith(b'\x89PNG\r\n\x1a\n'):
        mime = 'image/png'
    else:
        raise APIError('thumbnail_jpeg_or_png_required')
    if len(binary) > 50_000_000:
        raise APIError('thumbnail_exceeds_api_size_limit')
    if before_write:
        before_write()
    result = expect(api.request('POST', PREFIX+'thumbnails/set?'+urlencode({'videoId':video_id}),
                                {'Content-Type':mime}, binary),200).json()
    returned = {part['url'] for row in result.get('items',[]) for part in row.values()
                if isinstance(part,dict) and isinstance(part.get('url'),str)}
    available = {row.get('url') for row in private_video(api,video_id)['snippet'].get('thumbnails',{}).values()}
    if not (returned & available):
        raise APIError('thumbnail_readback_unconfirmed')
    return dict(video_id=video_id,state='verified')


def caption_track(api, video_id, track, *, expected_id=None):
    rows = api.get('captions',part='snippet',videoId=video_id).get('items',[])
    matches = [row for row in rows if all(row.get('snippet',{}).get(k)==v for k,v in
               {'videoId':video_id,'language':track['language'],'name':track['name']}.items())]
    if len(matches)>1 or (matches and expected_id is not None and matches[0].get('id')!=expected_id):
        raise APIError('caption_identity_ambiguous')
    if not matches:
        return None
    row = matches[0]
    status = row['snippet'].get('status')
    if not row.get('id') or row['snippet'].get('isDraft') is not False or status not in ('syncing','serving'):
        raise APIError('caption_track_not_verified')
    return dict(video_id=video_id,caption_id=row['id'],state='verified' if status=='serving' else 'processing')


def deliver_captions(root, api, video_id, track, scopes, *, approved=False, remote_authorized=False, prior_submission=False,
                     before_write=None, expected_id=None):
    allow('captions', scopes, approved, remote_authorized)
    private_video(api, video_id)
    existing = caption_track(api,video_id,track,expected_id=expected_id)
    if existing:
        if not prior_submission:
            raise APIError('preexisting_caption_requires_manual_reconciliation')
        return existing
    if prior_submission:
        raise APIError('caption_completion_needs_reconciliation')
    binary = verified(root, track['artifact']).read_bytes()
    if len(binary)>100_000_000:
        raise APIError('caption_exceeds_api_size_limit')
    boundary = uuid4().hex
    meta = dict(snippet=dict(videoId=video_id,language=track['language'],name=track['name'],isDraft=False))
    body = (f'--{boundary}\r\nContent-Type: application/json; charset=UTF-8\r\n\r\n'.encode() +
            json.dumps(meta,ensure_ascii=False).encode('utf-8') +
            f'\r\n--{boundary}\r\nContent-Type: application/octet-stream\r\n\r\n'.encode() + binary +
            f'\r\n--{boundary}--\r\n'.encode())
    if before_write:
        before_write()
    data = expect(api.request('POST', PREFIX+'captions?uploadType=multipart&part=snippet',
                             {'Content-Type':f'multipart/related; boundary={boundary}'},body),200,201).json()
    result = caption_track(api,video_id,track,expected_id=data.get('id'))
    if not data.get('id') or result is None:
        raise APIError('caption_completion_needs_reconciliation')
    return result


def deliver_package(root, ledger, slot_id, api, scopes, *, remote_authorized=False):
    """Deliver only the package bound to a separately approved daily slot."""
    if not remote_authorized or ledger.paused():
        raise APIError('private_delivery_disabled_or_paused')
    db = ledger.db
    current = db.execute("""SELECT s.state,s.video_id,s.report_sha256,i.record,b.draft,b.digest,b.reviewer
        FROM slots s JOIN inventory i ON i.report_sha256=s.report_sha256 JOIN batches b ON b.local_date=s.day
        WHERE s.id=? AND s.video_id=i.video_id""",(slot_id,)).fetchone()
    need(current and current['state']=='approved' and current['reviewer'] and current['video_id'],
         'Delivery needs an approved daily slot and a verified existing private ID')
    report, video = current['report_sha256'], current['video_id']
    record = json.loads(current['record'])
    draft = json.loads(current['draft'])
    need(canonical(draft)==current['digest'] and any(s['release'] and s['release']['report_sha256']==report and
         s['release']['package_sha256']==record['package_sha256'] for s in draft['slots']),
         'Delivery package does not match the exact daily approval')
    config = verified_package(root,record)
    for action in config['actions']:
        allow(action,scopes,True,remote_authorized)

    def guard():
        state = db.execute('SELECT state FROM slots WHERE id=?',(slot_id,)).fetchone()
        if ledger.paused() or not state or state['state']!='approved':
            raise APIError('private_delivery_halted')

    for action in config['actions']:
        guard()
        saved = db.execute('SELECT state,evidence FROM delivery WHERE report_sha256=? AND action=?',(report,action)).fetchone()
        if saved and saved['state']=='verified':
            continue
        if saved and action=='thumbnail':
            raise APIError('thumbnail_completion_needs_manual_reconciliation')

        def claim_write():
            with ledger.transaction():
                guard()
                changed = db.execute('INSERT OR IGNORE INTO delivery VALUES(?,?,?,NULL)',(report,action,'submitting')).rowcount
                if not changed:
                    raise APIError('delivery_concurrent_write_requires_reconciliation')
            guard()

        flags = dict(approved=True,remote_authorized=True,before_write=claim_write)
        if action=='metadata':
            result = deliver_metadata(api,video,config['metadata'],scopes,prior_submission=saved is not None,**flags)
        elif action=='thumbnail':
            result = deliver_thumbnail(root,api,video,config['thumbnail'],scopes,**flags)
        else:
            expected_id = json.loads(saved['evidence'])['caption_id'] if saved and saved['evidence'] else None
            result = deliver_captions(root,api,video,config['caption_track'],scopes,prior_submission=saved is not None,
                                      expected_id=expected_id,**flags)
        db.execute("""INSERT INTO delivery VALUES(?,?,?,?) ON CONFLICT(report_sha256,action) DO UPDATE
                   SET state=excluded.state, evidence=excluded.evidence WHERE delivery.state!='verified'""",
                   (report,action,result['state'],json.dumps(result,sort_keys=True)))
        if result['state']!='verified':
            return result['state']
    with ledger.transaction():
        guard()
        db.execute("INSERT OR IGNORE INTO delivery VALUES(?, 'package', 'verified', ?)",
                   (report,json.dumps(dict(video_id=video,package_sha256=record['package_sha256']))))
    return 'verified'
