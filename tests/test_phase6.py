from copy import deepcopy
from datetime import datetime, timezone
import json
from pathlib import Path
import sqlite3
import sys
from tempfile import TemporaryDirectory
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/'engine'))
from phase6_capacity import evaluate
from phase6_delivery import FORCE_SSL, UPLOAD, YouTubeSchedule, deliver_package, plan, schedule_payload, verified_package
from phase6_schedule import CHANNEL_ID, ReleaseLedger, local_time
from v74_media import canonical, file_entry
from youtube_api import APIError, Response


REPORT, MEDIA, RELEASE, VIDEO = 'a'*64, 'b'*64, 'c'*64, 'wxqwr0QwVBw'
NOW = datetime(2026,11,27,10,tzinfo=timezone.utc)
DAY, WHEN, DEADLINE = '2026-11-28','2026-11-28T17:00:00+01:00','2026-11-28T14:00:00+01:00'


class MockYouTube:
    def __init__(self):
        self.calls = []
        self.track = None
        self.caption_status = 'serving'
        self.lose = None
        self.data = dict(id=VIDEO, snippet=dict(channelId=CHANNEL_ID, defaultAudioLanguage='en'),
                         status=dict(privacyStatus='private',uploadStatus='processed',selfDeclaredMadeForKids=False,
                                     containsSyntheticMedia=True,license='youtube',embeddable=True,publicStatsViewable=True),
                         processingDetails=dict(processingStatus='succeeded'))

    def channel(self, channel_id):
        assert channel_id == CHANNEL_ID

    def video(self, video_id):
        assert video_id == VIDEO
        return deepcopy(self.data)

    def get(self, resource, **params):
        assert resource == 'captions' and params['videoId'] == VIDEO
        return dict(items=[deepcopy(self.track)] if self.track else [])

    def request(self, method, url, headers, body):
        self.calls.append((method,url,headers,body))
        if 'part=snippet' in url and method == 'PUT':
            self.data['snippet'].update(json.loads(body)['snippet'])
            data, action = dict(id=VIDEO), 'metadata'
        elif 'part=status' in url and method == 'PUT':
            self.data['status'].pop('publishAt',None)
            self.data['status'].update(json.loads(body)['status'])
            data, action = dict(id=VIDEO), 'schedule'
        elif 'thumbnails/set' in url:
            thumbnail = dict(url='https://i.ytimg.com/example.jpg')
            self.data['snippet']['thumbnails'] = dict(high=thumbnail)
            data, action = dict(items=[dict(high=thumbnail)]), 'thumbnail'
        else:
            metadata = json.loads(body.split(b'\r\n\r\n')[1].split(b'\r\n')[0])
            metadata['snippet']['status'] = self.caption_status
            self.track = dict(id='captionID',**metadata)
            data, action = dict(id='captionID'), 'captions'
        if self.lose == action:
            raise ConnectionError('Response lost')
        return Response(200,{},json.dumps(data).encode())


class MockSchedule:
    def __init__(self):
        self.state = dict(channel_id=CHANNEL_ID,id=VIDEO,visibility='private',eligible=True)
        self.writes = 0
        self.lose = False

    def read(self, channel_id, video_id):
        assert (channel_id,video_id)==(CHANNEL_ID,VIDEO)
        return dict(self.state)

    def schedule(self, channel_id, video_id, when):
        assert (channel_id,video_id)==(CHANNEL_ID,VIDEO)
        self.writes += 1
        self.state.update(publish_at=when)
        if self.lose:
            raise ConnectionError('Response lost')

    def cancel(self, channel_id, video_id, expected_time):
        assert (channel_id,video_id)==(CHANNEL_ID,VIDEO)
        assert self.state['publish_at']==expected_time
        self.writes += 1
        self.state.pop('publish_at')


class OfflinePhase6(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.path = self.root/'test.db'
        self.open()
        srt = self.root/'caption.srt'
        srt.write_bytes(b'1\r\n00:00:00,000 --> 00:00:01,000\r\nTest\r\n')
        jpg = self.root/'thumbnail.jpg'
        jpg.write_bytes(b'\xff\xd8test\xff\xd9')
        package = dict(report_sha256=REPORT,final_media_sha256=MEDIA,
                       metadata_draft=dict(title='Episode title',description='Episode #Shorts',tags=['Subject Zero','Fiction'],
                                           language='en',category_id='1',made_for_kids=False),
                       thumbnail=dict(artifact=file_entry(jpg,self.root)), captions=dict(separate_track=dict(
                           name='Subject Zero English',language='en',artifact=file_entry(srt,self.root))))
        (self.root/'package.json').write_text(json.dumps(package),encoding='utf-8')
        self.record = dict(report_sha256=REPORT,media_sha256=MEDIA,channel_id=CHANNEL_ID,episode_id='example',
                           package_sha256=canonical(package),package_path='package.json',release_sha256=RELEASE,disclosure_required=True)
        self.ledger.register(self.record)
        self.draft = dict(schema=1,date=DAY,slots=[dict(at=WHEN,deadline=DEADLINE,report_sha256=REPORT)])
        self.api = MockYouTube()

    def open(self):
        self.db = sqlite3.connect(self.path,isolation_level=None)
        self.addCleanup(self.db.close)
        self.ledger = ReleaseLedger(self.db)

    def trial(self):
        self.ledger.link_private(dict(state='verified',channel_id=CHANNEL_ID,video_id=VIDEO,
                                      offset=99,size=99,report_sha256=REPORT,media_sha256=MEDIA))

    def approved(self, *, delivered=False):
        batch = self.ledger.store_draft(self.draft,NOW)
        self.ledger.review(DAY,batch['digest'],'Owner',NOW)
        self.trial()
        self.db.execute('UPDATE controls SET paused=0')
        if delivered:
            self.assertEqual(deliver_package(self.root,self.ledger,1,self.api,{FORCE_SSL},remote_authorized=True),'verified')

    def test_dst_gap_and_distinct_fold_offsets(self):
        now = NOW.date().fromisoformat('2026-03-29')
        with self.assertRaises(ValueError):
            local_time('2026-03-29T02:30:00+01:00',now)
        day = now.fromisoformat('2026-10-25')
        self.assertEqual((local_time('2026-10-25T02:30:00+01:00',day)-
                          local_time('2026-10-25T02:30:00+02:00',day)).total_seconds(),3600)

    def test_review_hash_revision_channel_and_duplicates(self):
        batch = self.ledger.store_draft(self.draft,NOW)
        with self.assertRaisesRegex(ValueError,'exact saved batch'):
            self.ledger.review(DAY,'0'*64,'Owner',NOW)
        with self.assertRaisesRegex(ValueError,'SUBJECT ZERO'):
            self.ledger.register({**self.record,'channel_id':'other'})
        self.ledger.register({**self.record,'package_sha256':'1'*64})
        with self.assertRaisesRegex(ValueError,'changed since'):
            self.ledger.review(DAY,batch['digest'],'Owner',NOW)
        self.ledger.register(self.record)
        self.approved()
        with self.assertRaisesRegex(ValueError,'daily approval'):
            self.ledger.register({**self.record,'package_sha256':'1'*64})
        request = dict(schema=1,date='2026-11-29',slots=[dict(at=WHEN.replace('-28T','-29T'),
                                deadline=DEADLINE.replace('-28T','-29T'),report_sha256=REPORT)])
        other = self.ledger.store_draft(request,NOW)
        with self.assertRaises(sqlite3.IntegrityError):
            self.ledger.review(request['date'],other['digest'],'Owner',NOW)
        self.assertEqual(self.ledger.status()['approved_local_inventory'],1)
        self.assertEqual(self.ledger.status()['publish_ready_inventory'],0)

    def test_public_gate_pause_delivery_and_expiry(self):
        self.approved()
        backend = MockSchedule()
        self.assertEqual(self.ledger.run_once(backend,lambda:NOW),'public_disabled')
        self.assertEqual(self.ledger.run_once(backend,lambda:NOW,public_authorized=True),'delivery_required')
        self.ledger.pause()
        self.assertEqual(self.ledger.run_once(backend,lambda:NOW,public_authorized=True),'paused')
        self.db.execute('UPDATE controls SET paused=0')
        expiry = datetime.fromisoformat(DEADLINE)
        self.assertEqual(self.ledger.run_once(backend,lambda:expiry,public_authorized=True),'expired')
        self.assertEqual(backend.writes,0)

    def test_recovery_public_observation_and_inventory(self):
        self.approved(delivered=True)
        backend = MockSchedule()
        backend.lose = True
        with self.assertRaises(ConnectionError):
            self.ledger.run_once(backend,lambda:NOW,public_authorized=True)
        self.db.close()
        self.open()
        self.assertEqual(self.ledger.run_once(backend,lambda:NOW,public_authorized=True),'scheduled')
        self.assertEqual(self.ledger.status()['publish_ready_inventory'],1)
        backend.state.update(visibility='public',published_at='2026-11-28T16:01:00Z')
        after = datetime.fromisoformat('2026-11-28T18:00:00+01:00')
        self.assertEqual(self.ledger.run_once(backend,lambda:after,public_authorized=True),'published')
        self.assertEqual(self.ledger.status()['published_on_time'],1)
        self.assertEqual(self.ledger.status()['approved_local_inventory'],0)
        self.assertEqual(backend.writes,1)

    def test_emergency_pause_and_explicit_remote_cancellation(self):
        self.approved(delivered=True)
        backend = MockSchedule()
        self.ledger.run_once(backend,lambda:NOW,public_authorized=True)
        self.ledger.pause()
        self.assertEqual(self.ledger.status()['remote_pause_review'],[1])
        self.ledger.cancel(1)
        self.assertEqual(self.ledger.reconcile_cancel(1,backend,lambda:NOW),'remote_writes_disabled')
        self.assertEqual(self.ledger.reconcile_cancel(1,backend,lambda:NOW,remote_authorized=True),'cancelling')
        self.assertEqual(self.ledger.reconcile_cancel(1,backend,lambda:NOW,remote_authorized=True),'cancelled')
        self.assertEqual(backend.writes,2)
        self.assertEqual(self.ledger.status()['publish_ready_inventory'],1)

    def test_externally_created_caption_cannot_be_claimed_on_retry(self):
        self.approved()
        config = plan(json.loads((self.root/'package.json').read_text()),RELEASE)
        self.api.track = dict(id='manualTrack',snippet=dict(videoId=VIDEO,language='en',
                              name=config['caption_track']['name'],status='serving',isDraft=False))
        for _ in range(2):
            with self.assertRaisesRegex(APIError,'preexisting_caption'):
                deliver_package(self.root,self.ledger,1,self.api,{FORCE_SSL},remote_authorized=True)
        self.assertEqual(len(self.api.calls),2)
        self.assertFalse(self.ledger.delivery_verified(REPORT))

    def test_verification_requires_exact_package_and_artifact_bytes(self):
        self.assertEqual(verified_package(self.root,self.record)['report_sha256'],REPORT)
        with self.assertRaisesRegex(ValueError,'Approved delivery package changed'):
            verified_package(self.root,{**self.record,'media_sha256':'0'*64})
        (self.root/'caption.srt').write_text('changed',encoding='utf-8')
        with self.assertRaisesRegex(ValueError,'changed'):
            verified_package(self.root,self.record)

    def test_delivery_approval_oauth_pause_and_wire_format(self):
        with self.assertRaisesRegex(APIError,'disabled_or_paused'):
            deliver_package(self.root,self.ledger,1,self.api,{FORCE_SSL},remote_authorized=True)
        self.approved()
        with self.assertRaisesRegex(APIError,'additional_oauth_scope_required'):
            deliver_package(self.root,self.ledger,1,self.api,{UPLOAD},remote_authorized=True)
        self.assertEqual(self.api.calls,[])
        self.assertEqual(deliver_package(self.root,self.ledger,1,self.api,{FORCE_SSL},remote_authorized=True),'verified')
        self.assertEqual(deliver_package(self.root,self.ledger,1,self.api,{FORCE_SSL},remote_authorized=True),'verified')
        self.assertEqual(len(self.api.calls),3)
        self.assertEqual(self.api.calls[0][0],'PUT')
        self.assertNotIn('defaultAudioLanguage',json.loads(self.api.calls[0][3])['snippet'])
        self.assertEqual(self.api.video(VIDEO)['snippet']['defaultAudioLanguage'],'en')
        self.assertEqual(self.api.calls[1][2]['Content-Type'],'image/jpeg')
        self.assertNotIn('sync=',self.api.calls[2][1])
        self.assertIn(b'00:00:01,000',self.api.calls[2][3])
        self.assertTrue(self.ledger.delivery_verified(REPORT))

    def test_caption_lost_reply_and_delayed_serving(self):
        self.approved()
        self.api.caption_status = 'syncing'
        self.api.lose = 'captions'
        with self.assertRaises(ConnectionError):
            deliver_package(self.root,self.ledger,1,self.api,{FORCE_SSL},remote_authorized=True)
        self.assertEqual(deliver_package(self.root,self.ledger,1,self.api,{FORCE_SSL},remote_authorized=True),'processing')
        self.assertEqual(self.ledger.status()['publish_ready_inventory'],0)
        self.api.track['snippet']['status'] = 'serving'
        self.assertEqual(deliver_package(self.root,self.ledger,1,self.api,{FORCE_SSL},remote_authorized=True),'verified')
        self.assertEqual(len(self.api.calls),3)

    def test_thumbnail_lost_reply_requires_manual_reconciliation(self):
        self.approved()
        self.api.lose = 'thumbnail'
        with self.assertRaises(ConnectionError):
            deliver_package(self.root,self.ledger,1,self.api,{FORCE_SSL},remote_authorized=True)
        with self.assertRaisesRegex(APIError,'thumbnail_completion_needs_manual_reconciliation'):
            deliver_package(self.root,self.ledger,1,self.api,{FORCE_SSL},remote_authorized=True)
        self.assertEqual(len(self.api.calls),2)

    def test_schedule_status_preserves_settings_and_requires_exact_disclosure(self):
        video = self.api.video(VIDEO)
        video['status'].pop('containsSyntheticMedia')
        when = '2026-11-28T16:00:00Z'
        with self.assertRaisesRegex(ValueError,'verified owner settings'):
            schedule_payload(video,CHANNEL_ID,VIDEO,when,NOW,disclosure=True)
        with self.assertRaisesRegex(ValueError,'late'):
            schedule_payload(video,CHANNEL_ID,VIDEO,NOW.isoformat(),NOW,disclosure=True,studio_disclosure=True)
        output = schedule_payload(video,CHANNEL_ID,VIDEO,when,NOW,disclosure=True,studio_disclosure=True)
        self.assertEqual(output['status'],dict(privacyStatus='private',publishAt=when,selfDeclaredMadeForKids=False,
                                              containsSyntheticMedia=True,license='youtube',embeddable=True,publicStatsViewable=True))

    def test_schedule_delivery_through_scoped_wire_adapter(self):
        self.approved(delivered=True)
        self.api.calls.clear()
        backend = YouTubeSchedule(self.api,{FORCE_SSL},self.record,VIDEO,lambda:NOW)
        self.assertEqual(self.ledger.run_once(backend,lambda:NOW,public_authorized=True),'submitting')
        self.assertEqual(self.ledger.run_once(backend,lambda:NOW,public_authorized=True),'scheduled')
        self.ledger.cancel(1)
        self.assertEqual(self.ledger.reconcile_cancel(1,backend,lambda:NOW,remote_authorized=True),'cancelling')
        self.assertEqual(self.ledger.reconcile_cancel(1,backend,lambda:NOW,remote_authorized=True),'cancelled')
        self.assertEqual(len(self.api.calls),2)
        scheduled,cancelled = [json.loads(call[3])['status'] for call in self.api.calls]
        self.assertEqual(scheduled['publishAt'],'2026-11-28T16:00:00Z')
        self.assertEqual(cancelled['privacyStatus'],'private')
        self.assertNotIn('publishAt',cancelled)

    def test_estimate_excludes_polling_and_uses_separate_upload_bucket(self):
        output = plan(json.loads((self.root/'package.json').read_text()),RELEASE)['estimate']
        self.assertEqual(output['upload_bucket_calls'],1)
        self.assertEqual(output['other_units'],666)

    def test_benchmark_requires_ten_matched_samples_and_real_review_labor(self):
        revisions = [f'{x:064x}' for x in range(10)]
        rows = [dict(brief_sha256=revision,profile=profile,cache_mode=mode,attempt=1,outcome='pass',elapsed_s=600,
                     review_s=60 if mode=='cold' else None) for revision in revisions
                for profile in ('preview','final') for mode in ('cold','warm')]
        partial = evaluate(rows[:-1],revisions,360,30)
        self.assertIsNone(partial['accepted_capacity'])
        self.assertEqual(partial['matched'],9)
        complete = evaluate(rows,revisions,360,30)
        self.assertEqual(complete['accepted_capacity'],14)
        self.assertTrue(complete['meets_five'])
        extra = {**rows[0],'attempt':2,'outcome':'failed','elapsed_s':12_000}
        self.assertEqual(evaluate(rows+[extra],revisions,360,30)['accepted_capacity'],1)
        prior = {**extra,'brief_sha256':'f'*64,'stage_seconds':{'picture:beat_1':12},'peak_ram_mib':30}
        measured = evaluate(rows+[prior],revisions,360,30,prior_revisions={'f'*64:revisions[0]})
        self.assertEqual(measured['revised_attempts'],1)
        self.assertEqual(measured['accepted_capacity'],1)
        self.assertEqual(measured['stage_summary']['preview_cold:picture:beat_1']['p95_seconds'],12)
        self.assertEqual(measured['resource_maxima']['peak_ram_mib'],30)


if __name__=='__main__':
    unittest.main()
