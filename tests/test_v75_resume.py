"""Stage recovery and real FFmpeg join regressions. No GPU/model downloads."""
import copy,json,shutil,subprocess,tempfile,unittest
from pathlib import Path
from test_v74_contract import ROOT,compile_fixture,example
from v74_contract import load
from v74_picture import compile_pose,node_path,prepare_film
from v75_runner import Run,status,join_pictures,verify_picture,chunk_inputs,wrap_chunk,inspect_asset
from v4_cache import Asset,save,read,digest

class Recovery(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.root=Path(self.tmp.name);self.story=example();self.calls=[]
    def tearDown(self):self.tmp.cleanup()
    def get(self,r,label='picture:a',stage='picture',value=1,fail=False):
        def build(p):
            self.calls.append(label);(p/'data').write_text(str(value))
            if fail:raise RuntimeError('injected crash')
        return r.get(stage,label,{'value':value},['data'],build)
    def run_new(self,force=()):return Run(self.root,self.story,'preview',force)
    def finish(self,r):
        p=self.root/'manifest.json';q=self.root/'qc.json';save(p,{});save(q,{});r.finish(p,q)
    def test_interruption_and_resume(self):
        a=self.run_new();first=self.get(a)
        with self.assertRaises(RuntimeError):self.get(a,'picture:b',value=2,fail=True)
        self.assertEqual(status(self.root,self.story,'preview')['stages']['picture:a']['verified'],'ready')
        b=self.run_new();self.assertEqual(a.j['attempt'],b.j['attempt']);self.assertEqual(self.get(b),first);self.get(b,'picture:b',value=2);self.assertEqual(self.calls,['picture:a','picture:b','picture:b'])
    def test_corrupt_chunk_only(self):
        a=self.run_new();x=self.get(a);y=self.get(a,'picture:b',value=2);(x/'data').write_text('bad');self.finish(a)
        b=self.run_new();self.assertNotEqual(self.get(b),x);self.assertEqual(self.get(b,'picture:b',value=2),y);self.assertEqual(len(self.calls),3)
    def test_input_manifest_mismatch(self):
        a=self.run_new();x=self.get(a);asset=Asset(a.base/'assets','picture',{'recipe':'v75b_1','value':1},['data']);m=read(asset.folder/'ready.json');m['inputs']['value']=99;save(asset.folder/'ready.json',m);self.assertEqual(inspect_asset(asset)[0],'corrupt');self.assertNotEqual(self.get(a),x)
    def test_force_resume_pins_completed_generation(self):
        a=self.run_new();x=self.get(a);self.get(a,'picture:b',value=2);self.finish(a)
        b=self.run_new(('picture',));xx=self.get(b);self.assertNotEqual(x,xx)
        with self.assertRaises(RuntimeError):self.get(b,'picture:b',value=2,fail=True)
        c=self.run_new();self.assertEqual(self.get(c),xx);self.get(c,'picture:b',value=2);self.assertEqual(len(self.calls),5)
        self.assertEqual((x/'data').read_text(),'1')
    def test_classified_retry_fresh_generation(self):
        from v75_runner import TransientRenderError
        a=self.run_new();paths=[]
        def build(p):
            paths.append(p);(p/'data').write_text('partial' if len(paths)==1 else 'good')
            if len(paths)==1:raise TransientRenderError('browser closed')
        p=a.get('picture','picture:a',{'test':'retry'},['data'],build,retry=lambda e:isinstance(e,TransientRenderError))
        self.assertEqual(len(paths),2);self.assertNotEqual(paths[0],paths[1]);self.assertEqual((p/'data').read_text(),'good');self.assertIn('retry',a.j['stages']['picture:a'])
    def test_safety_stop_not_retried(self):
        from v75_runner import safe_retry
        from v75_safety import SafetyStop
        self.assertFalse(safe_retry(SafetyStop('THERMAL_STOP')))
    def test_parent_records_interruption(self):
        from v75_runner import record_stop
        a=self.run_new();self.get(a);record_stop(self.root,self.story,'preview',130,'Ctrl+C');self.assertEqual(status(self.root,self.story,'preview')['state'],'interrupted');self.assertEqual(self.run_new().j['attempt'],a.j['attempt'])
    def test_selective_and_cross_story(self):
        a=self.run_new();x=self.get(a,stage='voice',label='voice');self.finish(a)
        s=copy.deepcopy(self.story);s['id']='other';b=Run(self.root,s,'final');self.assertEqual(self.get(b,stage='voice',label='voice'),x)
        self.assertEqual(len(self.calls),1)
    def test_status_read_only(self):
        self.assertEqual(status(self.root,self.story,'preview')['state'],'missing');self.assertFalse((self.root/'cache').exists())
        a=self.run_new();self.get(a);before=digest(a.path);status(self.root,self.story,'preview');self.assertEqual(digest(a.path),before)
    def test_failed_mux_preserves_completed_inputs(self):
        a=self.run_new();first=self.get(a)
        with self.assertRaises(RuntimeError):self.get(a,'mux','mux',fail=True)
        b=self.run_new();self.assertEqual(self.get(b),first);self.get(b,'mux','mux');self.assertEqual(len(self.calls),3)
    def test_incomplete_pointer_not_released(self):
        a=self.run_new();first=self.get(a);self.finish(a);latest=a.j['manifest'];b=self.run_new(('picture',))
        with self.assertRaises(RuntimeError):self.get(b,fail=True)
        self.assertEqual(digest(self.root/latest['path']),latest['sha256']);self.assertEqual((first/'data').read_text(),'1')

class Chunks(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.story=load(ROOT/'stories/fixtures/v74c_signal.json');cls.data,cls.cues,_,_=compile_fixture(cls.story);cls.trace=compile_pose(cls.data,node_path(ROOT))
    def key(self,i,data=None,cues=None,trace=None):return chunk_inputs(data or self.data,cues or self.cues,self.story,trace or self.trace,i,{'sig':'x'},'preview')
    def test_local_picture_change(self):
        d=copy.deepcopy(self.data);d['shots'][2]['detail']='dense';tr=compile_pose(d,node_path(ROOT));self.assertEqual(self.key(0),self.key(0,d,trace=tr));self.assertNotEqual(self.key(2),self.key(2,d,trace=tr))
    def test_dip_affects_both_sides(self):
        d=copy.deepcopy(self.data);d['shots'][2]['transition']={'kind':'dip','frames':3};tr=compile_pose(d,node_path(ROOT));self.assertNotEqual(self.key(1),self.key(1,d,trace=tr));self.assertNotEqual(self.key(2),self.key(2,d,trace=tr));self.assertEqual(self.key(0),self.key(0,d,trace=tr))
    def test_caption_change_local(self):
        c=copy.deepcopy(self.cues);c[-1]['words'][0]['text']='CHANGED';self.assertEqual(self.key(0),self.key(0,cues=c));self.assertNotEqual(self.key(len(self.data['shots'])-1),self.key(len(self.data['shots'])-1,cues=c))
    def test_wrap_after_captions(self):
        with tempfile.TemporaryDirectory() as t:
            p=Path(t);(p/'main.js').write_text('window.render=t=>t;');wrap_chunk(p,37,87);script='globalThis.window={};'+(p/'main.js').read_text()+';console.log(JSON.stringify([window.DUR,window.render(0),window.render(49/24)]));';r=subprocess.check_output([node_path(ROOT),'-e',script],text=True);self.assertEqual(json.loads(r),[50/24,37/24,86/24])
    @unittest.skipUnless(shutil.which('ffmpeg') and shutil.which('ffprobe'),'FFmpeg required')
    def test_real_join_exact_frames_and_pts(self):
        with tempfile.TemporaryDirectory() as t:
            p=Path(t);counts=[37,53,41];paths=[]
            for i,n in enumerate(counts):
                x=p/f'src{i}.mp4';subprocess.run(['ffmpeg','-y','-v','error','-f','lavfi','-i','testsrc2=size=96x170:rate=24','-frames:v',str(n),'-c:v','libx264','-threads','1','-pix_fmt','yuv420p',str(x)],check=True);verify_picture(x,n,'96x170');paths.append(x)
            out=p/'joined.mp4';join_pictures(paths,counts,out,'96x170');verify_picture(out,sum(counts),'96x170')
            def pixels(x):return subprocess.check_output(['ffmpeg','-v','error','-i',str(x),'-f','rawvideo','-pix_fmt','yuv420p','-threads','1','-'])
            self.assertEqual(pixels(out),b''.join(pixels(x) for x in paths))
    @unittest.skipUnless(shutil.which('ffmpeg') and shutil.which('ffprobe'),'FFmpeg required')
    def test_reject_wrong_picture(self):
        with tempfile.TemporaryDirectory() as t:
            p=Path(t)/'bad.mp4';subprocess.run(['ffmpeg','-y','-v','error','-f','lavfi','-i','testsrc2=size=96x170:rate=30','-frames:v','12','-c:v','libx264','-threads','1',str(p)],check=True)
            with self.assertRaises(ValueError):verify_picture(p,12,'96x170')
@unittest.skipUnless(shutil.which('ffmpeg') and shutil.which('ffprobe'),'FFmpeg required')
@unittest.skipUnless((ROOT / 'runtime/lemo_style_reference/core/audio/sfx.py').is_file(), 'External Lemo runtime required')
class WorkerIntegration(unittest.TestCase):
    def test_end_to_end_resume_qc_and_release(self):
        from unittest.mock import patch
        from test_v74_contract import voice_fixture
        import v75_runner as r
        import v75_qc
        from render_v72 import speech
        import render_v72
        story=load(ROOT/'stories/fixtures/v74c_signal.json');story['scenes']=story['scenes'][:2];story['impact_words']=[]
        with tempfile.TemporaryDirectory() as t:
            root=Path(t);(root/'engine').mkdir();source=root/'runtime/lemo_style_reference/styles/scifi-toon/demo';source.mkdir(parents=True);(source/'music').mkdir();(source.parents[2]/'core/audio').mkdir(parents=True)
            original=ROOT/'runtime/lemo_style_reference/styles/scifi-toon/demo'
            for name in ('toon.js','chars.js','music/score.py'):shutil.copyfile(original/name,source/name)
            shutil.copyfile(original.parents[2]/'core/audio/sfx.py',source.parents[2]/'core/audio/sfx.py')
            actual_source=r.source_file
            for p in (ROOT/'engine').iterdir():
                if p.is_file():shutil.copyfile(p,root/'engine'/p.name)
            bench=root/'benchmark';bench.mkdir();node=node_path(ROOT);calls=[];voice_calls=[];real_command=r.command
            def fake_speech(story,p):
                voice_calls.append(1);a,b=voice_fixture(story);return a,b,{}
            def fake_render(cmd,cwd,**kw):
                if len(cmd)>1 and Path(cmd[1]).name=='video.mjs':
                    import re
                    film=Path(cmd[2]);text=(film/'main.js').read_text();m=re.search(r'window.DUR=\((\d+)-(\d+)\)/24',text);end,start=map(int,m.groups());calls.append(start)
                    if len(calls)==2:raise RuntimeError('injected interruption before chunk 2')
                    out=Path(cmd[-1]);return real_command(['ffmpeg','-y','-v','error','-f','lavfi','-i','testsrc2=size=540x960:rate=24','-frames:v',str(end-start),'-c:v','libx264','-preset','ultrafast','-threads','1','-pix_fmt','yuv420p',out],out.parent)
                return real_command(cmd,cwd,**kw)
            # The two-shot fixture stays short because this test targets chunk recovery.
            with patch.object(r,'shorts_duration_ok',return_value=True),patch.object(r,'require_owned_worker'),patch.object(r,'preflight',return_value=(source,bench,node)),patch.object(r,'runtime_identity',return_value={'ffmpeg':'fixture','render':{}}),patch.object(r,'voice_identity',return_value={'fixture':True}),patch.object(r,'source_file',side_effect=lambda n:root/'engine'/actual_source(n).name),patch.object(render_v72,'speech',side_effect=fake_speech),patch.object(r,'command',side_effect=fake_render),patch.object(r,'render_chunk_command',side_effect=lambda cmd,cwd,log:fake_render(cmd,cwd)),patch.object(v75_qc,'node_path',return_value=node):
                with self.assertRaisesRegex(RuntimeError,'injected interruption'):r.worker(story,root,'preview')
                self.assertEqual(r.worker(story,root,'preview'),0)
                a=status(root,story,'preview');self.assertEqual(a['state'],'complete');self.assertEqual(a['stages']['qc']['verified'],'ready');self.assertEqual(len(calls),3);self.assertEqual(len(voice_calls),1)
                self.assertEqual(r.worker(story,root,'preview'),0);b=status(root,story,'preview');self.assertEqual(a['manifest'],b['manifest']);self.assertEqual(b['stages']['qc']['last'],'reused');self.assertEqual(len(calls),3)

if __name__=='__main__':unittest.main()
