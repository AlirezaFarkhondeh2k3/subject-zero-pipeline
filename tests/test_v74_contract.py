"""V7.4A tests: schema, real legacy clock, no model/media execution."""
import contextlib
import copy
import io
import json
import math
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'engine'))
from v74_contract import CATALOG, ContractError, load, norm, validate
from render_v74 import FPS, SR, LEAD, compile_timeline, frame_at, resolve_cue

FIXTURE=ROOT/'stories/fixtures/v74_contact.json'


def example(): return load(FIXTURE)


def voice_fixture(story, spacing=.36, gap=.04):
    """Deterministic synthetic samples/tokens; not a Kokoro quality measurement."""
    import numpy as np
    words=' '.join(s['text'] for s in story['scenes']).split()
    rows=[]
    for i,w in enumerate(words):
        a=.12+i*spacing; b=a+spacing-gap
        rows.append([w,a,b,'kokoro'])
    voice=np.zeros(math.ceil((rows[-1][2]+.3)*SR),dtype=np.float32)
    for _,a,b,_ in rows:
        st,en=round(a*SR),round(b*SR); voice[st:en]=.08*np.sin(np.arange(en-st)*2*np.pi*190/SR)
    return voice,rows


def compile_fixture(s,voice=None,rows=None):
    if voice is None: voice,rows=voice_fixture(s)
    with contextlib.redirect_stdout(io.StringIO()): return compile_timeline(s,voice,rows)


class ContractTests(unittest.TestCase):
    def reject(self,s,code,pointer=None):
        with self.assertRaises(ContractError) as c: validate(s)
        self.assertEqual(c.exception.code,code)
        if pointer is not None:self.assertEqual(c.exception.pointer,pointer)

    def test_valid_and_nonmutating(self):
        s=example(); before=copy.deepcopy(s); self.assertIs(validate(s),s);self.assertEqual(s,before)

    def test_legacy_catalog(self):
        from render_v72 import OBJECTS, ENVIRONMENTS, SOUNDS, EFFECTS
        self.assertEqual(set(CATALOG['objects'])-set(OBJECTS),{'keycard','canister','chair','console'})
        for k,v in OBJECTS.items():self.assertEqual(set(CATALOG['objects'][k]['motions']),v)
        self.assertEqual(set(CATALOG['environments']),ENVIRONMENTS)
        self.assertEqual(set(CATALOG['sounds']),SOUNDS)
        self.assertEqual(set(CATALOG['effects']),EFFECTS)

    def test_unknown_field(self):
        s=example();s['scenes'][0]['actors'][0]['costume']='blue';self.reject(s,'UNSUPPORTED_FIELD','/scenes/0/actors/0/costume')

    def test_bad_types(self):
        for value in (True,'1',float('nan'),float('inf'),-float('inf')):
            with self.subTest(value=value):
                s=example();s['scenes'][0]['actors'][0]['x']=value;self.reject(s,'INVALID_NUMBER','/scenes/0/actors/0/x')
        s=example();s['scenes'][0]['events'][0]['at']['word_index']=True;self.reject(s,'INVALID_NUMBER')

    def test_duplicate_key_and_nonfinite_loader(self):
        for raw,code,p in [(' {"scenes":[{"x":1,"x":2}]} ','DUPLICATE_KEY','/scenes/0/x'),
                           ('{"x": NaN}','INVALID_NUMBER','/x'),('{"x":1e400}','INVALID_NUMBER','/x')]:
            with tempfile.TemporaryDirectory() as d:
                f=Path(d)/'story.json';f.write_text(raw)
                with self.assertRaises(ContractError) as c:load(f)
                self.assertEqual((c.exception.code,c.exception.pointer),(code,p))

    def test_unique_namespace(self):
        s=example();s['scenes'][0]['objects'][0]['id']='zero';self.reject(s,'DUPLICATE_ID')
        s=example();s['scenes'][1]['id']=s['scenes'][0]['id'];self.reject(s,'DUPLICATE_ID')
        s=example();s['scenes'][0]['events'][0]['id']='zero';self.reject(s,'DUPLICATE_ID')

    def test_recurring_identity(self):
        s=example();s['scenes'][1]['objects'][0]['id']='card';self.reject(s,'IDENTITY_CONFLICT')

    def test_unsupported_action_and_extra_fields(self):
        self.reject(load(ROOT/'stories/fixtures/v74_invalid.json'),'UNSUPPORTED_ACTION')
        s=example();s['scenes'][0]['events'][0]['to']=[0,0];self.reject(s,'UNSUPPORTED_FIELD')

    def test_references(self):
        s=example();s['scenes'][0]['events'][0]['actor']='ghost';self.reject(s,'BAD_REFERENCE')
        s=example();s['scenes'][0]['events'][2]['other']='zero';self.reject(s,'BAD_REFERENCE')
        s=example();s['scenes'][0]['events'][0]['at']['word_index']=999;self.reject(s,'INVALID_NUMBER')
        s=example();s['scenes'][0]['camera']={'mode':'track','from':[0,0,1],'target':'ghost'};self.reject(s,'BAD_REFERENCE')

    def test_legacy_unique_action_hit(self):
        s=example();s['scenes'][0]['action_word']='it';self.reject(s,'BAD_REFERENCE')
        s=example();s['scenes'][0]['action_word']='dropped';s['scenes'][0]['hit_word']='reached';self.reject(s,'INVALID_ORDER')

    def test_prop_restrictions(self):
        s=example();s['scenes'][0]['objects'][0]['type']='chair';self.reject(s,'UNSUPPORTED_ACTION')
        s=example();s['scenes'][0]['objects'][0]['layer']='front';self.reject(s,'UNREACHABLE_CONTACT')
        s=example();s['scenes'][0]['objects'][0]['open']=True;self.reject(s,'UNSUPPORTED_FIELD')
        s=example();s['scenes'][0]['objects'][0].update(type='phone',motion='ring',lines=['HELP']);self.reject(s,'STATE_CONFLICT')

    def test_camera_and_transition(self):
        s=example();s['scenes'][0]['transition']={'kind':'dip','frames':3};self.reject(s,'INVALID_VALUE')
        s=example();s['scenes'][1]['transition']['frames']=7;self.reject(s,'INVALID_NUMBER')
        s=example();s['scenes'][0]['camera']['mode']='static';self.reject(s,'INVALID_VALUE')

    def test_cli_no_media(self):
        for f,flag,code in [(FIXTURE,'--validate-only',0),(ROOT/'stories/fixtures/v74_invalid.json','--validate-only',2),(FIXTURE,'--preview',3)]:
            with tempfile.TemporaryDirectory() as d:
                p=subprocess.run([sys.executable,'-B',str(ROOT/'engine/render_v74.py'),str(f),flag,'--root',d],cwd=d,capture_output=True,text=True)
                self.assertEqual(p.returncode,code,p.stdout+p.stderr);self.assertEqual(list(Path(d).iterdir()),[])


class TimelineTests(unittest.TestCase):
    def test_clock_matches_legacy(self):
        import numpy as np
        from render_v72 import timeline
        from render_snow_globe_v62 import compact_pauses
        s=example(); voice,rows=voice_fixture(s); before=copy.deepcopy(rows); orig=voice.copy()
        data,cues,padded,stats=compile_fixture(s,voice,rows)
        with contextlib.redirect_stdout(io.StringIO()):
            compact,r,removed=compact_pauses(orig.copy(),copy.deepcopy(rows));old,old_cues,old_voice,old_stats=timeline(compact,r,s)
        self.assertEqual(cues,old_cues);self.assertEqual(data['duration'],old['duration']);self.assertEqual(stats['words'],len(rows))
        np.testing.assert_array_equal(padded,old_voice);np.testing.assert_array_equal(voice,orig);self.assertEqual(rows,before)
        self.assertEqual(len(padded),data['duration_frames']*2000);self.assertEqual(data['shots'][0]['start_frame'],0)
        self.assertEqual(data['shots'][-1]['end_frame'],data['duration_frames'])
        for i,(shot,legacy) in enumerate(zip(data['shots'],old['shots'])):
            if i:self.assertEqual(shot['start_frame'],data['shots'][i-1]['end_frame'])
            self.assertEqual((shot['action'],shot['hit']),(legacy['action'],legacy['hit']))
            self.assertEqual(shot['pose_status'],'pending');self.assertEqual(shot['gait_contacts'],[])
            for e in shot['events']:
                self.assertLessEqual(shot['start_frame'],e['at_frame']);self.assertLess(e['at_frame'],shot['end_frame'])
                for key in ['at_resolved','until_resolved']:
                    if key in e:self.assertTrue(-1e-5<=e[key]['quantization_ms']<=1000/FPS+1e-5)

    def test_repeated_word_index(self):
        g=[['it',1.,1.1,'kokoro'],['it',1.5,1.6,'kokoro']]
        self.assertEqual(resolve_cue({'word_index':1},g,0,60,'/cue')['frame'],36)
        self.assertEqual(frame_at(10/24),10);self.assertEqual(frame_at(10/24+.00001),11)

    def test_offset_out_of_scene(self):
        s=example();s['scenes'][0]['events'][0]['at']={'word_index':0,'offset_ms':-500}
        with self.assertRaisesRegex(ContractError,'EVENT_OUT_OF_SCENE'):compile_fixture(s)

    def test_completion_not_next_scene(self):
        g=[['end',2.0,2.1,'kokoro']]
        with self.assertRaisesRegex(ContractError,'EVENT_OUT_OF_SCENE'):resolve_cue({'word_index':0},g,0,48,'/until')
        self.assertEqual(resolve_cue({'word_index':0,'offset_ms':-42},g,0,48,'/until')['frame'],47)

    def test_reversed_or_short_event(self):
        s=example();e=s['scenes'][0]['events'][0];e['until']=dict(e['at'])
        with self.assertRaisesRegex(ContractError,'EVENT_TOO_SHORT'):compile_fixture(s)

    def test_overlapping_event(self):
        s=example();e=copy.deepcopy(s['scenes'][0]['events'][0]);e['id']='second_grab';e['actor']='double';s['scenes'][0]['events'].append(e)
        with self.assertRaisesRegex(ContractError,'EVENT_CONFLICT'):compile_fixture(s)

    def test_estimated_contact_report(self):
        s=example();voice,rows=voice_fixture(s);idx=s['scenes'][0]['events'][0]['at']['word_index'];rows[idx][3]='estimated'
        d,c,v,stats=compile_fixture(s,voice,rows);self.assertTrue(any(w['code']=='ESTIMATED_CONTACT_CUE' for w in stats['timing_warnings']))

    def test_word_drift_and_timing(self):
        s=example();voice,rows=voice_fixture(s);rows[0][0]='wrong'
        with self.assertRaisesRegex(ContractError,'WORD_ALIGNMENT'):compile_fixture(s,voice,rows)
        voice,rows=voice_fixture(s);rows[1][1]=rows[0][1]
        with self.assertRaisesRegex(ContractError,'WORD_ALIGNMENT'):compile_fixture(s,voice,rows)

    def test_short_shot(self):
        s=example();voice,rows=voice_fixture(s,spacing=.05,gap=.01)
        with self.assertRaisesRegex(ContractError,'SHOT_TOO_SHORT'):compile_fixture(s,voice,rows)


if __name__=='__main__': unittest.main()
