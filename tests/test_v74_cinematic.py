"""V7.4C: strict timing, unchanged old clocks, actual Node camera and authored fixture."""
import copy,json,math,subprocess,unittest
import numpy as np
from test_v74_contract import ROOT,example,compile_fixture,voice_fixture
from v74_contract import validate,load,ContractError
from render_v74 import frame_at,resolve_cue
from v74_picture import compile_pose,node_path,source_file

FIX=ROOT/'stories/fixtures/v74c_signal.json'
NODE=node_path(ROOT)
def timed():
    s=example();s['scenes'][0]['camera']['timing']={'at':{'word_index':2},'until':{'word_index':8}};s['scenes'][0]['camera']['shake']=0
    return s

def reject(test,fn,code,pointer=None):
    with test.assertRaises(ContractError) as c:fn()
    test.assertEqual(c.exception.code,code,str(c.exception))
    if pointer:test.assertEqual(c.exception.pointer,pointer)

class CinematicContract(unittest.TestCase):
    def test_valid_and_nonmutating(self):
        s=timed();before=copy.deepcopy(s);validate(s);compile_fixture(s);self.assertEqual(s,before)
    def test_shape(self):
        for value,code in [(None,'INVALID_TYPE'),([], 'INVALID_TYPE'),({'at':{'word_index':1}},'MISSING_FIELD'),({'at':{'word_index':1},'until':{'word_index':6},'extra':0},'UNSUPPORTED_FIELD'),({'at':{'word_index':True},'until':{'word_index':6}},'INVALID_NUMBER'),({'at':{'word_index':100},'until':{'word_index':6}},'INVALID_NUMBER'),({'at':{'word_index':1,'offset_ms':501},'until':{'word_index':6}},'INVALID_NUMBER')]:
            with self.subTest(value=value):
                s=timed();s['scenes'][0]['camera']['timing']=value;reject(self,lambda:validate(s),code)
    def test_mode_shake_endpoints(self):
        for change,remove,code in [({'mode':'track','target':'zero'},None,'INVALID_VALUE'),({'mode':'static'},None,'INVALID_VALUE'),({'shake':1},None,'INVALID_VALUE'),({},'to','MISSING_FIELD')]:
            s=timed();c=s['scenes'][0]['camera'];c.update(change)
            if remove:c.pop(remove)
            reject(self,lambda:validate(s),code)
        s=timed();c=s['scenes'][0]['camera'];c['to']=c['from'].copy();reject(self,lambda:validate(s),'INVALID_VALUE')
    def test_native_only(self):
        for k in ('at','until'):
            s=timed();v,r=voice_fixture(s);r[s['scenes'][0]['camera']['timing'][k]['word_index']][3]='estimated'
            reject(self,lambda:compile_fixture(s,v,r),'CAMERA_CUE_NOT_NATIVE','/scenes/0/camera/timing/'+k)
    def test_window_and_bounds(self):
        for a,b in [(8,2),(2,2),(2,3)]:
            s=timed();s['scenes'][0]['camera']['timing']={'at':{'word_index':a},'until':{'word_index':b}}
            reject(self,lambda:compile_fixture(s),'CAMERA_WINDOW_TOO_SHORT')
        s=timed();s['scenes'][0]['camera']['timing']['at']={'word_index':0,'offset_ms':-500};reject(self,lambda:compile_fixture(s),'EVENT_OUT_OF_SCENE')
    def test_repeated_token_signed_offsets_and_clock(self):
        s=timed();t=s['scenes'][0]['camera']['timing'];words=s['scenes'][0]['text'].split();from v74_contract import norm
        repeated=next([i for i,w in enumerate(words) if norm(w)==n] for n in map(norm,words) if sum(norm(w)==n for w in words)>1 and max(i for i,w in enumerate(words) if norm(w)==n)-min(i for i,w in enumerate(words) if norm(w)==n)>=4)
        t.update(at={'word_index':repeated[0],'offset_ms':100},until={'word_index':repeated[-1],'offset_ms':-50})
        d,_,_,_=compile_fixture(s);shot=d['shots'][0]
        for k in ('at','until'):
            ref=t[k];r=shot['camera_timing'][k+'_resolved'];self.assertEqual(r['word_index'],ref['word_index']);self.assertAlmostEqual(r['requested_seconds'],shot['word_rows'][ref['word_index']][1]+ref['offset_ms']/1000);self.assertTrue(-1e-6<=r['quantization_ms']<1000/24+1e-6)
        self.assertEqual(frame_at(10/24),10);self.assertEqual(frame_at(10/24+.0001),11)
    def test_audio_events_captions_invariant(self):
        s=timed();old=copy.deepcopy(s);old['scenes'][0]['camera'].pop('timing');v,r=voice_fixture(s)
        a,ca,va,sa=compile_fixture(s,v,r);b,cb,vb,sb=compile_fixture(old,v,r)
        self.assertEqual(ca,cb);self.assertTrue(np.array_equal(va,vb));self.assertEqual(sa,sb)
        for x,y in zip(a['shots'],b['shots']):
            for k in ('start_frame','end_frame','word_rows','legacy_cues','events','action','hit'):self.assertEqual(x[k],y[k])

class CinematicPose(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.story=load(FIX);cls.data,cls.cues,_,cls.stats=compile_fixture(cls.story);cls.trace=compile_pose(cls.data,NODE)
    def test_hold_ease_endpoints(self):
        shot=self.data['shots'][3];tr=self.trace['shots'][3];frames=tr['frames'];t=shot['camera_timing'];a=t['at_frame']-tr['start_frame'];b=t['until_frame']-tr['start_frame'];cams=[f['camera'] for f in frames]
        self.assertTrue(all(c==cams[0] for c in cams[:a+1]));self.assertTrue(all(c==cams[-1] for c in cams[b:]));self.assertEqual([cams[a][k] for k in ('x','y','z')],shot['camera']['from']);self.assertEqual([cams[b][k] for k in ('x','y','z')],shot['camera']['to']);self.assertTrue(all(x['z']<=y['z'] for x,y in zip(cams,cams[1:])))
        mid=(a+b)//2;self.assertGreater(cams[mid]['z'],cams[a]['z']);self.assertLess(cams[mid]['z'],cams[b]['z']);self.assertLess(cams[a+1]['z']-cams[a]['z'],cams[mid]['z']-cams[mid-1]['z']);self.assertEqual(self.trace,compile_pose(copy.deepcopy(self.data),NODE))
    def test_fixture_visibility_hold_and_cut(self):
        # Actual JS project(), using the active pose source (including .txt fallback).
        import base64
        module='data:text/javascript;base64,'+base64.b64encode(source_file('v74_pose.mjs').read_bytes()).decode('ascii')
        script="""import fs from 'node:fs';const x=JSON.parse(fs.readFileSync(0,'utf8'));const {project}=await import(x.module);console.log(JSON.stringify(x.points.map(p=>[project(p.world,p.camera),project(p.world,p.camera,.5)])));"""
        pts=[]
        for i,world in [(0,[660,760]),(1,[300,887]),(4,[660,760]),(5,[1080,850]),(5,[450,887])]:pts.append(dict(world=world,camera=self.trace['shots'][i]['frames'][0]['camera']))
        for i,idx in [(2,-1),(3,0)]:pts.append(dict(world=[450,887],camera=self.trace['shots'][i]['frames'][idx]['camera']))
        r=subprocess.run([NODE,'--input-type=module','-e',script],input=json.dumps(dict(module=module,points=pts)),text=True,capture_output=True,check=True,timeout=20);p=json.loads(r.stdout)
        for full,half in p:
            self.assertTrue(54<=full[0]<=1026 and 96<=full[1]<=1824,full);self.assertEqual(half,[v*.5 for v in full])
        self.assertLessEqual(math.dist(p[-1][0],p[-2][0]),108)
        shot=self.data['shots'][4];tr=self.trace['shots'][4];f=frame_at(shot['action']);i=f-shot['start_frame'];self.assertGreaterEqual(i,12);self.assertGreaterEqual(shot['end_frame']-f,18);self.assertTrue(all(a['camera']==tr['frames'][i]['camera'] for a in tr['frames'][i-12:i+1]))
        self.assertEqual(self.stats['timing_warnings'],[]);self.assertTrue(30<=self.stats['duration']<=60)
    def test_legacy_trace_same_without_timing(self):
        # Exact legacy glide equation on unchanged V7.4B fixture, including track offsets.
        s=example();data,_,_,_=compile_fixture(s);trace=compile_pose(data,NODE)
        for shot,tr in zip(data['shots'],trace['shots']):
            self.assertNotIn('camera_timing',shot);c=shot['camera'];start=c['from'];end=c.get('to',start)
            for f in tr['frames']:
                q=0 if c.get('mode')=='static' else (f['frame']-shot['start_frame'])/max(1,shot['end_frame']-shot['start_frame']-1);q=q*q*(3-2*q)
                expected=[a+(b-a)*q for a,b in zip(start,end)]
                if c.get('mode')=='track':
                    a=next(a for a in f['actors']+f['objects'] if a['id']==c['target']);expected[0]+=a['x'];expected[1]+=a['y']
                for k,v in zip(('x','y','z'),expected):self.assertAlmostEqual(f['camera'][k],v,places=8)

if __name__=='__main__':unittest.main()
