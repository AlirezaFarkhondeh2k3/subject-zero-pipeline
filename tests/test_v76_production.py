"""Real compiler/timeline/pose/QC; renderer mocked only for approval gates."""
import copy,json,shutil,tempfile,unittest
from pathlib import Path
from unittest.mock import patch
from test_v74_contract import ROOT,compile_fixture
from v74_contract import load,ContractError
from v74_media import canonical,file_entry
from v74_picture import compile_pose,node_path,source_file
from v75_qc import REQUIRED,check_production,POLICY_PATH
import v76_creative as c
import v76_production as p
from v4_cache import save,digest
BUNKER=ROOT/'stories/fixtures/v76_bunker_key.brief.json'
ORBITAL=ROOT/'stories/fixtures/v76_orbital_silence.brief.json'
class Creative(unittest.TestCase):
    def test_both_real_pose_and_qc(self):
        for path in (BUNKER,ORBITAL):
            b=load(path);original=copy.deepcopy(b);s,pub,r=c.compile_brief(b);self.assertEqual(b,original);self.assertEqual(b['script'],' '.join(x['text'] for x in s['scenes']));self.assertEqual(pub['hook_score_status'],'skipped');self.assertEqual(r['production_sha256'],canonical(s));t,cues,_,stats=compile_fixture(s);tr=compile_pose(t,node_path(ROOT));self.assertTrue(30<=stats['duration']<=60);self.assertFalse([x for x in check_production(s,t,cues,tr,load(POLICY_PATH)) if x['severity']=='error']);self.assertFalse(stats['timing_warnings'])
    def reject(self,mutator):
        b=load(BUNKER);mutator(b)
        with self.assertRaises((ContractError,ValueError)):c.compile_brief(b)
    def test_unsupported(self):
        with self.assertRaisesRegex(ContractError,'UNSUPPORTED_REQUIREMENT /unsupported/0'):c.compile_brief(load(ROOT/'stories/fixtures/v76_unsupported.brief.json'))
    def test_mixed_template(self):self.reject(lambda b:b['beats'][0].update(camera={'from':[540,910,1]}))
    def test_slot_errors(self):
        self.reject(lambda b:b['beats'][0]['direction']['participants'][0].update(x=10));self.reject(lambda b:b['beats'][0]['direction']['participants'][0].update(slot='unknown'));self.reject(lambda b:b['beats'][0]['direction']['participants'][1].update(slot='left'))
    def test_intent_reference(self):
        self.reject(lambda b:b['beats'][1]['requirements'][-1].update(actor='zero'));self.reject(lambda b:b['beats'][1]['requirements'][-1].update(event='absent'));self.reject(lambda b:b['beats'][1].update(requirements=[x for x in b['beats'][1]['requirements'] if x['kind']!='depict_event']))
    def test_hook_and_script_drift(self):
        self.reject(lambda b:b.update(script=b['script']+' extra.'));self.reject(lambda b:b.update(selected_hook=b['hooks'][1]))
        def split(b):b['hooks'][0]='Inside the bunk';b['selected_hook']='Inside the bunk'
        self.reject(split)
    def test_score_pin(self):
        b=load(BUNKER);_,pub,_=c.compile_brief(b)
        with patch.object(c.subprocess,'check_output',return_value='not-reviewed'):
            with self.assertRaisesRegex(ContractError,'HOOK_SCORER_UNAVAILABLE'):c.score(b,pub,ROOT)
        with tempfile.TemporaryDirectory() as d:
            repo=Path(d);scorer=repo/'skills/yt-script/hookscore.py';scorer.parent.mkdir(parents=True);scorer.write_text('# test stub',encoding='utf8')
            data=scorer.with_name('hooks.json');data.write_text('{}',encoding='utf8')
            revision='\n'.join([c.SCORER_COMMIT,c.SCORER_TREE])
            hashes={file.name:digest(file) for file in (scorer,data)}
            scores=[{'hook':h,'verdict':1} for h in reversed(b['hooks'])]
            with patch.object(c,'SCORER_FILES',hashes):
                with patch.object(c.subprocess,'check_output',side_effect=[revision,'',json.dumps(scores)]):
                    got=c.score(b,pub,repo);self.assertEqual(got['hook_score_status'],'measured');self.assertEqual(got['hook_score_provenance']['scorer_sha256'],digest(scorer))
                with patch.object(c.subprocess,'check_output',side_effect=[revision,'',json.dumps(scores[:-1]+[scores[0]])]):
                    with self.assertRaisesRegex(ContractError,'Unexpected score output'):c.score(b,pub,repo)
                altered=copy.deepcopy(b);altered['hooks'][1]+='\nSeparate hook'
                with patch.object(c.subprocess,'check_output',side_effect=[revision,'']):
                    with self.assertRaisesRegex(ContractError,'one line'):c.score(altered,pub,repo)
    def test_ideas_draft_unapproved(self):
        i=c.ideas(ROOT/'stories/templates/v76_research.json');self.assertNotIn('metrics',i['observations'][0]);d=c.draft(i,i['ideas'][0]['id'],'local_draft');self.assertEqual(len(d['hooks']),5);self.assertFalse(d['selected_hook'])
        with self.assertRaises(ContractError):c.compile_brief(d)
    def test_research_provenance(self):
        b=load(BUNKER);b["research_refs"]=["engineering_example"];_,pub,_=c.compile_brief(b)
        with self.assertRaises(ContractError):c.attach_research(b,pub)
        r=c.attach_research(b,pub,ROOT/"stories/templates/v76_research.json");self.assertEqual(r["research_provenance"]["observations"][0]["id"],"engineering_example")
    def test_invalid_research(self):
        with tempfile.TemporaryDirectory() as d:
            path=Path(d)/'r.json';r=load(ROOT/'stories/templates/v76_research.json');r['observations'][0]['metrics']={'views':True};save(path,r)
            with self.assertRaises(ContractError):c.research(path)
class Gates(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup);self.root=Path(self.temp.name).resolve();self.b=load(BUNKER);self.e=p.Episode(self.root,self.b);self.calls=[];self.latest={};self.new_preview=False;self.fail_final=False;self.fail_preview=False
        eng=self.root/'engine';eng.mkdir();self.deps={}
        for n in ('v74_pose.mjs','v74_scene_engine.js','v75_runner.py','v75_qc.py','v75_qc_policy.json'):
            src=source_file(n);dst=eng/src.name;shutil.copyfile(src,dst);self.deps[dst.relative_to(self.root).as_posix()]=digest(dst)
        self.policy=eng/'v75_qc_policy.json';self.patch=patch.multiple(p,source_file=lambda n:eng/source_file(n).name,POLICY_PATH=self.policy,invoke_renderer=self.render,render_status=self.status);self.patch.start();self.addCleanup(self.patch.stop);self.t,self.cues,_,_=compile_fixture(self.e.story)
    def status(self,root,story,profile):
        return dict(state='complete',manifest=self.latest[profile],stages={'qc':{'verified':'ready'}}) if profile in self.latest else dict(state='missing',stages={})
    def render(self,root,story_path,profile):
        self.calls.append(profile)
        if profile=='final' and self.fail_final or profile=='preview' and self.fail_preview:return 5
        if profile in self.latest and not (profile=='preview' and self.new_preview):return 0
        self.new_preview=False;d=self.root/'renders'/profile/str(len(self.calls));d.mkdir(parents=True)
        for k in set(REQUIRED)|{'picture'}:
            if k=='story.json':save(d/k,load(story_path))
            elif k=='timeline.json':save(d/k,self.t)
            elif k=='cues.json':save(d/k,self.cues)
            elif k in ('media','picture'):(d/k).write_bytes((profile+str(len(self.calls))).encode())
            else:(d/k).write_bytes(k.encode())
        m=dict(schema=1,path_base='workspace',recipe=p.RECIPE,profile=profile,production_sha256=self.e.hashes['story_sha256'],duration_frames=self.t['duration_frames'],dependencies=self.deps,runtime={'fixture':True},artifacts={k:file_entry(d/k,self.root) for k in set(REQUIRED)|{'picture'}})
        mp=d/'manifest.json';save(mp,m);q=dict(schema=1,profile=profile,overall='warn',production_sha256=m['production_sha256'],build_sha256=digest(mp),policy_sha256=digest(self.policy),qc_source_sha256=digest(self.root/'engine/v75_qc.py'),findings=[dict(severity='warning',status='fail')]);save(d/'qc.json',q);(d/'qc.md').write_text('fixture',encoding='utf8');self.latest[profile]=file_entry(mp,self.root);return 0
    def preview(self):self.e.approve_story();return self.e.run()
    def approve(self):s=self.preview();return self.e.approve_preview(s['preview_sha256'])
    def test_story_required(self):
        with self.assertRaises(p.GateError):self.e.run()
        self.assertEqual(self.calls,[]);self.assertEqual(self.e.status()['next'],'approve_story')
    def test_first_run_preview_only_then_final(self):
        s=self.preview();self.assertEqual(self.calls,['preview']);self.assertEqual(s['next'],'approve_preview')
        with self.assertRaises(p.GateError):self.e.approve_preview('0'*64)
        a=self.e.approve_preview(s['preview_sha256']);self.assertEqual(a,self.e.approve_preview(s['preview_sha256']));r=self.e.run();self.assertEqual(self.calls,['preview','preview','final']);self.assertEqual(r['next'],'owner_final_review');release=load(Path(r['release']));self.assertEqual(release['approval_sha256'],canonical(a));self.assertTrue(p.verified(self.root,release['captions']).read_text().startswith('1\n00:00:00,180 -->'));self.assertEqual(r['release'],self.e.run()['release'])
    def test_changed_preview_requires_reapproval(self):
        self.approve();self.new_preview=True;s=self.e.run();self.assertEqual(s['next'],'approve_preview');self.assertNotIn('final',self.calls)
    def test_changed_revision(self):
        self.e.approve_story();b=copy.deepcopy(self.b);b['publishing']['title']='Changed title';new=p.Episode(self.root,b);self.assertNotEqual(self.e.dir,new.dir)
        with self.assertRaises(p.GateError):new.run()
    def test_tampered_snapshot(self):
        self.e.approve_story();b=load(self.e.dir/'publishing.json');b['title']='wrong';save(self.e.dir/'publishing.json',b)
        with self.assertRaises(p.GateError):self.e.run()
    def test_tampered_media(self):
        s=self.preview();Path(s['preview']).write_bytes(b'corrupted')
        with self.assertRaises(p.GateError):self.e.approve_preview(s['preview_sha256'])
    def test_changed_policy(self):
        s=self.preview();self.policy.write_text('{}',encoding='utf8')
        with self.assertRaisesRegex(p.GateError,'policy'):self.e.approve_preview(s['preview_sha256'])
    def test_failed_qc_cannot_release(self):
        self.approve();self.fail_final=True
        with self.assertRaises(p.RenderError):self.e.run()
        self.assertEqual(self.e.status()['run']['state'],'failed');self.assertFalse(list((self.e.dir/'final').glob('*/release.json')));self.fail_final=False;self.assertEqual(self.e.run()['next'],'owner_final_review')
    def test_concurrent_episode_lock(self):
        with p.episode_lock(self.e.dir):
            with self.assertRaises((RuntimeError,p.GateError)):self.e.approve_story()
    def test_status_read_only(self):
        self.assertFalse(self.e.dir.exists());self.e.status();self.assertFalse(self.e.dir.exists())
    def test_queue_distinguishes_cold_and_corrupt_preview(self):
        self.e.approve_story()
        with patch.object(p,'legacy_approval',return_value=True):
            self.assertNotIn('evidence_note',self.e.status(quality_required=True))
            ready=self.e.run(quality_required=True,stage='run_preview')
            self.e.approve_preview(ready['preview_sha256'])
            with self.assertRaisesRegex(p.GateError,'stage or evidence changed'):
                self.e.run(quality_required=True,stage='run_preview')
            (self.e.dir/'preview/current.json').unlink()
            self.assertIn('evidence_note',self.e.status(quality_required=True))
        self.assertEqual(self.calls,['preview'])
    def test_windows_dependency_paths(self):
        self.deps={k.replace('/','\\'):v for k,v in self.deps.items()}
        self.approve();self.assertEqual(self.e.run()['next'],'owner_final_review')
    def test_dependency_alias_rejected(self):
        k=next(iter(self.deps));self.deps[k.replace('/','\\')]=self.deps[k]
        with self.assertRaisesRegex(p.GateError,'Duplicate render dependency'):self.preview()
    def test_active_pose_shadow_rejected(self):
        s=self.preview();original=p.source_file('v74_pose.mjs')
        other=original.with_name('v74_pose.mjs.txt' if original.name=='v74_pose.mjs' else 'v74_pose.mjs')
        shutil.copyfile(original,other);resolver=p.source_file
        with patch.object(p,'source_file',side_effect=lambda n:other if n=='v74_pose.mjs' else resolver(n)):
            with self.assertRaisesRegex(p.GateError,'Active render source changed'):self.e.approve_preview(s['preview_sha256'])
    def test_dependency_bytes_changed(self):
        s=self.preview();p.source_file('v74_pose.mjs').write_bytes(b'changed')
        with self.assertRaisesRegex(p.GateError,'Render dependency changed'):self.e.approve_preview(s['preview_sha256'])
    def test_tampered_qc(self):
        s=self.preview();ref=self.e.candidate('preview');q=p.verified(self.root,ref['qc']);data=load(q);data['overall']='fail';save(q,data)
        with self.assertRaises(p.GateError):self.e.approve_preview(s['preview_sha256'])
if __name__=='__main__':unittest.main()
