"""QC on actual FFmpeg media, synthetic narration; no model or GPU needed."""
import copy,json,math,shutil,subprocess,tempfile,unittest
from pathlib import Path
import numpy as np
import soundfile as sf
from test_v74_contract import ROOT,example,compile_fixture
from v74_picture import compile_pose,node_path,source_file
from v74_audio import mix_audio
from v74_media import file_entry
from v75_qc import *
from v74_contract import ContractError

P=read_json(POLICY_PATH)
def code(result,k):return [x for x in result if x['code']==k]
def fail(result,k):return any(x['status']!='pass' for x in code(result,k))

class ProductionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.s=load(ROOT/'stories/fixtures/v74c_signal.json');cls.t,cls.c,cls.v,_=compile_fixture(cls.s);cls.tr=compile_pose(cls.t,node_path(ROOT))
    def test_approved_story_structures(self):
        for s in (self.s,example()):
            t,c,_,_=compile_fixture(s);tr=compile_pose(t,node_path(ROOT));r=check_production(s,t,c,tr,P);self.assertFalse([x for x in r if x['severity']=='error'],r)
    def test_word_and_caption_mutation(self):
        c=copy.deepcopy(self.c);c[0]['words'][0]['text']='wrong';self.assertTrue(fail(check_production(self.s,self.t,c,self.tr,P),'CAPTIONS'))
        t=copy.deepcopy(self.t);t['shots'][0]['word_rows'][0][0]='wrong';self.assertTrue(fail(check_production(self.s,t,self.c,self.tr,P),'WORD_ROWS'))
    def test_camera_endpoint_mutation(self):
        tr=copy.deepcopy(self.tr);tr['shots'][3]['frames'][0]['camera']['z']+=.5;self.assertTrue(fail(check_production(self.s,self.t,self.c,tr,P),'TIMED_CAMERA'))
    def test_rig_and_clock_mutation(self):
        tr=copy.deepcopy(self.tr);tr['shots'][0]['frames'][0]['actors'][0]['rig']='other';self.assertTrue(fail(check_production(self.s,self.t,self.c,tr,P),'TRACE_AUTHORED_CLOCK'))
        tr=copy.deepcopy(self.tr);tr['shots'][0]['frames'][0]['frame']=99;self.assertTrue(fail(check_production(self.s,self.t,self.c,tr,P),'TRACE_AUTHORED_CLOCK'))
    def test_reset_scope(self):
        s=copy.deepcopy(self.s);s['scenes'][1]['reset_entities']=['zero'];validate(s)
        for x in (['unknown'],['zero','zero'],[True]):
            s['scenes'][1]['reset_entities']=x
            with self.assertRaises(ContractError):validate(s)
    @unittest.skipUnless((ROOT / 'runtime/lemo_style_reference/core/audio/sfx.py').is_file(), 'External Lemo foley source required')
    def test_foley_component_removal_and_shift(self):
        from v74_audio import render_foley
        _,ledger,_=render_foley(ROOT/'runtime/lemo_style_reference/styles/scifi-toon/demo',self.t,self.tr,7);l=dict(fps=24,sample_rate=48000,events=ledger)
        self.assertFalse(fail(check_foley(self.t,self.tr,l),'FOLEY_LEDGER'))
        bad=copy.deepcopy(l);bad['events'][0]['actual_sample_offset']+=2001;self.assertTrue(fail(check_foley(self.t,self.tr,bad),'FOLEY_LEDGER'))
        bad=copy.deepcopy(l);bad['events'].pop();self.assertTrue(fail(check_foley(self.t,self.tr,bad),'FOLEY_LEDGER'))

@unittest.skipUnless((ROOT / 'runtime/lemo_style_reference/core/audio/sfx.py').is_file() and shutil.which('ffmpeg') and shutil.which('ffprobe'), 'External Lemo runtime and FFmpeg required')
class MediaTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp=tempfile.TemporaryDirectory(dir=ROOT);cls.d=Path(cls.tmp.name);cls.s=load(ROOT/'stories/fixtures/v74c_signal.json');cls.t,cls.c,voice,_=compile_fixture(cls.s);cls.tr=compile_pose(cls.t,node_path(ROOT));cls.mix,_=mix_audio(ROOT/'runtime/lemo_style_reference/styles/scifi-toon/demo',cls.d,cls.t,voice,cls.tr)
        for name,x in [('story',cls.s),('timeline',cls.t),('cues',cls.c),('trace',cls.tr),('report',{})]:save(cls.d/(name+'.json'),x)
        from render_v72 import loudnorm
        cls.pic=cls.d/'picture.mp4';cls.media=cls.d/'preview.mp4'
        run(['ffmpeg','-y','-v','error','-f','lavfi','-i','testsrc2=size=540x960:rate=24','-frames:v',cls.t['duration_frames'],'-c:v','libx264','-preset','ultrafast','-threads','1','-pix_fmt','yuv420p',cls.pic],timeout=120,stdout=subprocess.DEVNULL)
        run(['ffmpeg','-y','-v','error','-i',cls.pic,'-i',cls.mix,'-map','0:v:0','-map','1:a:0','-c:v','copy','-af',loudnorm(cls.mix),'-c:a','aac','-b:a','320k','-ar','48000',cls.media],stdout=subprocess.DEVNULL)
        cls.paths={k:cls.d/k for k in REQUIRED if k!='media'};cls.paths.update(media=cls.media,picture=cls.pic)
        cls.manifest=cls.d/'manifest.json';m=dict(schema=1,profile='preview',path_base='workspace',production_sha256=canonical(cls.s),duration_frames=cls.t['duration_frames'],recipe='v75a_1',dependencies={str(source_file(n).relative_to(ROOT)):digest(source_file(n)) for n in ('test_zero_scifi_scene.py','v74_pose.mjs','v74_scene_engine.js')},artifacts={k:file_entry(p,ROOT) for k,p in cls.paths.items()});save(cls.manifest,m)
    @classmethod
    def tearDownClass(cls):cls.tmp.cleanup()
    def test_complete_manifest_and_actual_media(self):
        r=audit_manifest(self.manifest,ROOT);self.assertNotEqual(r['overall'],'fail',[f for f in r['findings'] if f['severity']=='error']);self.assertTrue((self.d/'qc.md').is_file());self.assertEqual(r['measurements']['FRAME_PTS']['decoded'],self.t['duration_frames']);self.assertFalse(fail(r['findings'],'LOUDNESS'))
    def test_missing_and_tampered_digest(self):
        m=read_json(self.manifest);m['artifacts']['media']['sha256']='0'*64;del m['artifacts']['score.wav'];p=self.d/'bad.json';save(p,m);r=audit_manifest(p,ROOT,self.d/'bad_qc.json');self.assertEqual(r['overall'],'fail');self.assertTrue(fail(r['findings'],'ARTIFACT_DIGEST'));self.assertTrue(fail(r['findings'],'ARTIFACT_MISSING'))
    def test_silent_score_and_bad_stem_length(self):
        paths=dict(self.paths);p=self.d/'silent.wav';sf.write(p,np.zeros((self.t['duration_frames']*2000,2),np.float32),48000,subtype='PCM_24');paths['score.wav']=p;r=check_stems(paths,self.t,P);self.assertTrue(fail(r,'STEM_CONTINUITY'));self.assertTrue(fail(r,'STEM_SIGNAL'))
        p=self.d/'short.wav';sf.write(p,np.ones((4800,2),np.float32)*.01,48000,subtype='PCM_24');paths['score.wav']=p;self.assertTrue(fail(check_stems(paths,self.t,P),'STEM_FORMAT'))
    def test_blank_and_freeze_with_motion(self):
        p=self.d/'black.mp4';run(['ffmpeg','-y','-v','error','-f','lavfi','-i','color=black:size=96x170:rate=24','-frames:v','48','-c:v','libx264','-threads','1',p],stdout=subprocess.DEVNULL)
        f=copy.deepcopy(self.tr['shots'][0]['frames'][:48]);f[-1]['camera']['x']+=100;r=scan_gray(p,f,P);self.assertTrue(fail(r,'BLANK_FRAMES'));self.assertTrue(fail(r,'FREEZE_MOTION'))
        for x in f:x['dip']=1
        r=scan_gray(p,f,P);self.assertFalse(fail(r,'BLANK_FRAMES'));self.assertFalse(fail(r,'FREEZE_MOTION'))
    def test_report_never_overwrites_input(self):
        with self.assertRaises(ValueError):audit_manifest(self.manifest,ROOT,self.manifest)
    def test_path_escape(self):
        with self.assertRaises(ValueError):safe_path(ROOT,'../outside')

if __name__=='__main__':unittest.main()
