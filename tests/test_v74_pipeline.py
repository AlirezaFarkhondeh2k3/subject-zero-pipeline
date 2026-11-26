"""V7.4B regression checks: actual legacy timing, actual Node pose and local audio.
Synthetic voice fixture only: no Kokoro model calls or full video rendering.
"""
import copy
import json
import math
from pathlib import Path
import tempfile
import unittest
import sys
import numpy as np
import soundfile as sf
from test_v74_contract import example,compile_fixture
from v74_contract import CATALOG,ContractError
from v74_picture import compile_pose,node_path,film_js
from v74_audio import foley_schedule,render_foley,mix_audio
from v75_safety import parse_temperature,SafetyStop,monitor

ROOT=Path(__file__).resolve().parents[1]
NODE=node_path(ROOT)
SOURCE=ROOT/'runtime/lemo_style_reference/styles/scifi-toon/demo'


def actor(frame,id):return next(a for a in frame['actors'] if a['id']==id)
def prop(frame,id):return next(o for o in frame['objects'] if o['id']==id)
def at(shot,f):return shot['frames'][f-shot['start_frame']]
def contact(shot,kind):return next(x for x in shot['contacts'] if x['kind']==kind)
def socket(o):
    x,y=CATALOG['objects'][o['type']]['grip'];z=o['scale'];r=o['angle']
    return [o['x']+z*(x*math.cos(r)-y*math.sin(r)),o['y']+z*(x*math.sin(r)+y*math.cos(r))]


class PoseTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.story=example();cls.data,cls.cues,cls.voice,cls.stats=compile_fixture(cls.story)
        cls.trace=compile_pose(cls.data,NODE)
    def reject(self,story,code):
        d,_,_,_=compile_fixture(story)
        with self.assertRaises(ContractError) as c:compile_pose(d,NODE)
        self.assertEqual(c.exception.code,code,str(c.exception))
    def test_exact_clock_and_reproducibility(self):
        self.assertEqual(self.trace,compile_pose(copy.deepcopy(self.data),NODE))
        self.assertEqual(sum(len(x['frames']) for x in self.trace['shots']),self.data['duration_frames'])
        self.assertEqual(self.data['pose_status'],'validated')
    def test_grab_handoff_release_and_landing(self):
        s=self.trace['shots'][0];g=contact(s,'grab');h=contact(s,'handoff');r=contact(s,'release');l=contact(s,'landing')
        self.assertIsNone(prop(at(s,g['frame']-1),'card')['owner']);self.assertEqual(prop(at(s,g['frame']),'card')['owner'],'zero')
        old=prop(at(s,h['frame']-1),'card');new=prop(at(s,h['frame']),'card')
        self.assertEqual((old['owner'],new['owner']),('zero','double'))
        self.assertAlmostEqual(math.dist([old['x'],old['y']],[new['x'],new['y']]),0,places=6)
        self.assertAlmostEqual(old['angle'],new['angle'],places=7)
        self.assertIsNone(prop(at(s,r['frame']),'card')['owner']);self.assertEqual(prop(at(s,l['frame']),'card')['y'],1176)
        self.assertGreater(l['frame'],r['frame'])
        last=prop(s['frames'][-1],'card');self.assertEqual(last['y'],1176);self.assertIsNone(last['owner'])
    def test_held_hand_socket_every_frame_and_profiles(self):
        n=0;worst=0
        for s in self.trace['shots']:
            for f in s['frames']:
                for o in f['objects']:
                    if not o['owner']:continue
                    a=actor(f,o['owner']);hand=a['hands'][o['hand']]['world'];err=math.dist(socket(o),hand);worst=max(worst,err);n+=1
                    self.assertEqual(a['held'][o['hand']],o['id']);self.assertLessEqual(err,2)
                    for profile in (.5,1):self.assertLessEqual(err*f['camera']['z']*profile,2*f['camera']['z']*profile+1e-8)
        self.assertGreater(n,100);self.assertLess(worst,1e-6)
    def test_gait_stance_and_contacts(self):
        count=0
        for s in self.trace['shots']:
            count+=len([x for x in s['contacts'] if x['kind']=='gait'])
            for x,y in zip(s['frames'],s['frames'][1:]):
                for a in x['actors']:
                    b=actor(y,a['id'])
                    for hand in ('left','right'):
                        p,q=a['feet'][hand],b['feet'][hand]
                        if p['planted'] and q['planted']:
                            self.assertLessEqual(math.dist(p['world'],q['world']),2+1e-6)
        self.assertGreater(count,8)
    def test_interact_seat_fall_camera_dip(self):
        _,console,door,seat,fall=self.trace['shots'];e=contact(console,'interact')
        self.assertFalse(prop(at(console,e['frame']-1),'console_a')['state']['active']);self.assertTrue(prop(at(console,e['frame']),'console_a')['state']['active'])
        self.assertEqual(console['frames'][0]['dip'],1);self.assertEqual(self.trace['shots'][0]['frames'][-1]['dip'],1)
        for f in door['frames']:
            self.assertAlmostEqual(f['camera']['x'],actor(f,'zero')['x'])
        sit=contact(seat,'sit');stand=contact(seat,'stand');self.assertEqual(actor(at(seat,sit['frame']),'zero')['seat'],'seat_a');self.assertIsNone(actor(at(seat,stand['frame']),'zero')['seat'])
        self.assertEqual(prop(at(seat,sit['frame']),'seat_a')['occupied'],'zero');self.assertIsNone(prop(at(seat,stand['frame']),'seat_a')['occupied'])
        self.assertTrue(actor(fall['frames'][-1],'zero')['fallen']);self.assertAlmostEqual(actor(fall['frames'][-1],'zero')['angle'],1.45)
    def test_closed_door_rejected(self):
        s=example();s['scenes'][2]['objects'][0]['open']=False;self.reject(s,'COLLISION')
    def test_unreachable_grab_rejected(self):
        s=example();s['scenes'][0]['objects'][0]['x']=900;self.reject(s,'UNREACHABLE_CONTACT')
    def test_release_without_ownership_rejected(self):
        s=example();s['scenes'][0]['events'][3]['actor']='zero';self.reject(s,'OWNERSHIP_CONFLICT')
    def test_unreleased_prop_rejected(self):
        s=example();s['scenes'][0]['events'].pop();self.reject(s,'UNRELEASED_PROP')
    def test_bad_initial_chair_placement_rejected(self):
        s=example();s['scenes'][3]['actors'][0].update(x=510,y=1210);self.reject(s,'COLLISION')
    def test_film_assembly_uses_catalog_and_pose(self):
        js=film_js(self.data,self.cues,self.story)
        self.assertIn("import {compileTimeline} from './v74_pose.mjs'",js)
        self.assertIn('const RESOLVED=compileTimeline(DATA,CATALOG)',js)
        self.assertIn('function zero74(',js);self.assertNotIn('__CUES__',js);self.assertNotIn('__DATA__',js)
        for p in CATALOG['objects']:self.assertIn(p+':',js)
    def test_foley_schedule_and_integer_placement(self):
        requests=foley_schedule(self.data,self.trace);self.assertTrue(any(q['origin']=='gait' for q in requests))
        r=next(q for q in requests if q['id']=='drop_card');self.assertEqual(r['hit_frame'],contact(self.trace['shots'][0],'landing')['frame'])
        if not SOURCE.is_dir():self.skipTest('Installed Lemo reference not available')
        x,ledger,_=render_foley(SOURCE,self.data,self.trace,7);self.assertTrue(np.isfinite(x).all())
        self.assertEqual(x.shape,(self.data['duration_frames']*2000,2));self.assertTrue(ledger)
        for e in ledger:self.assertEqual(e['actual_sample_offset'],2000*e['scheduled_frame']);self.assertGreater(e['written_samples'],0)
    def test_synthetic_audio_mix(self):
        if not SOURCE.is_dir():self.skipTest('Installed Lemo reference not available')
        with tempfile.TemporaryDirectory() as folder:
            p=Path(folder);mix,stats=mix_audio(SOURCE,p,self.data,self.voice,self.trace)
            self.assertTrue(mix.exists());self.assertGreater(stats['minimum_music_250ms_rms_dbfs'],-50.5)
            for n in ('narration','score','foley','ambience','mix'):
                i=sf.info(p/(n+'.wav'));self.assertEqual((i.samplerate,i.channels,i.frames),(48000,2,self.data['duration_frames']*2000))
            ledger=json.loads((p/'sfx_events.json').read_text());self.assertEqual(stats['sfx_components'],len(ledger['events']))


class SafetyTests(unittest.TestCase):
    def test_decimal_and_threshold(self):
        self.assertEqual(parse_temperature('81.9'),81.9)
        for x in ('82','87.3','[N/A]','nan','inf','', '-1','65\n66'):
            with self.subTest(x=x),self.assertRaises(SafetyStop):parse_temperature(x)
    def test_monitor_terminates_owned_job_on_thermal_failure(self):
        class Job:
            stopped=None
            def wait(self,ms):return None
            def terminate(self,code):self.stopped=code
        class Telemetry:
            def temperature(self):return parse_temperature('82')
        job=Job()
        with self.assertRaises(SafetyStop):monitor(job,Telemetry(),cadence=0)
        self.assertEqual(job.stopped,3)
    def test_monitor_returns_normal_exit(self):
        class Job:
            def wait(self,ms):return 0
            def terminate(self,c):raise AssertionError('Do not terminate successful job')
        self.assertEqual(monitor(Job(),None),0)

if __name__=='__main__':unittest.main()
