"""Retention unit tests and revision-bound integration using the V7.6A renderer stub."""
import copy, tempfile, unittest
from pathlib import Path
from test_v74_contract import ROOT
import test_v76_production as production_tests
from v74_contract import load
from v4_cache import save
from v74_media import canonical
import v76_retention as r
import v76_production as p

class Retention(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup);self.path=Path(self.tmp.name)/'retention.csv'
        self.binding=dict(brief_sha256='a'*64,story_sha256='b'*64,direction_sha256='c'*64,final_manifest_sha256='d'*64,final_media_sha256='e'*64,timeline_sha256='f'*64,duration_frames=864)
        self.timeline=dict(duration_frames=864,shots=[dict(id='opening',start_frame=0,end_frame=96,word_rows=[['hook',0.2,1.5,'kokoro'],['reveal',3.5,4,'kokoro']]),dict(id='next',start_frame=96,end_frame=864,word_rows=[['next',4.2,5.5,'kokoro']])])
    def source(self,text,axis='seconds',unit='percent',**kw):
        self.path.write_text(text,encoding='utf8');return r.parse_csv(self.path,axis,unit,864,**kw)
    def report(self,text,axis='seconds',unit='percent',**kw):return r.analyze(self.source(text,axis,unit,**kw),self.timeline,self.binding,True,r.metadata())
    def test_units_equivalent(self):
        a=self.report('position,retention\n0,120\n1.8,90\n3.6,80\n36,42\n');b=self.report('position,retention\n0,1.2\n5,.9\n10,.8\n100,.42\n','percent','ratio')
        for k in ('samples','early_retention','largest_drops','fastest_drops'):self.assertEqual(a[k],b[k]);self.assertEqual(a['samples'][0]['retention_percent'],120)
    def test_exact_interpolated_sparse_no_extrapolation(self):
        a=self.report('position,retention\n1,100\n3,80\n7,50\n');m=a['early_retention'];self.assertEqual(m['1']['status'],'exact');self.assertEqual(m['2']['retention_percent'],90);self.assertEqual(m['3']['retention_percent'],80);self.assertIsNone(m['5']['retention_percent']);self.assertEqual(m['5']['status'],'insufficient_resolution')
        b=self.report('position,retention\n2,100\n3,90\n');self.assertEqual(b['early_retention']['1']['status'],'outside_coverage');self.assertEqual(b['early_retention']['5']['status'],'outside_coverage')
    def test_multibeat_intersection(self):
        a=self.report('position,retention\n0,100\n3,98\n6,50\n36,48\n');d=a['largest_drops'][0];self.assertEqual(d['resolution'],'broad');self.assertEqual(d['drop_pp'],48);self.assertEqual(d['drop_pp_per_s'],16);self.assertEqual([s['scene'] for s in d['intersections']],['opening','next']);self.assertEqual([s['words'][0]['text'] for s in d['intersections']],['reveal','next'])
    def test_malformed_values(self):
        for rows in ('0,100\n0,90','1,100\n0,90','-1,100\n0,90','0,100\n37,90','0,NaN\n1,90','0,inf\n1,90','0,1001\n1,90','0,-1\n1,90','0,100\n1,','0,100\n1,90,extra','0,100','0,1e2\n1,90'):
            with self.subTest(rows=rows),self.assertRaises(ValueError):self.report('position,retention\n'+rows+'\n')
    def test_units_bounds(self):
        with self.assertRaises(ValueError):self.report('position,retention\n0,1\n101,.9\n','percent','ratio')
        with self.assertRaises(ValueError):self.report('position,retention\n0,10.1\n1,.9\n','seconds','ratio')
        self.assertEqual(self.report('position,retention\n0,10\n1,.9\n','seconds','ratio')['samples'][0]['retention_percent'],1000)
    def test_mapping(self):
        csv='Time,Audience,Extra\n0,100,x\n1,90,y\n'
        with self.assertRaises(ValueError):self.report(csv)
        with self.assertRaises(ValueError):self.report(csv,position_column='Time')
        self.assertEqual(self.report(csv,position_column='Time',retention_column='Audience')['source']['columns']['position'],'Time')
        with self.assertRaises(ValueError):self.report('position,position,retention\n0,0,100\n1,1,90\n')
    def test_metadata(self):
        self.assertEqual(r.metadata('subscribers','2026-11-01','2026-11-08',100)['views'],100)
        for kw in (dict(views=-1),dict(views=True),dict(start_date='2026-11-08',end_date='2026-11-01'),dict(start_date='20261108'),dict(video_url='https://example.com/x')):
            with self.assertRaises(ValueError):r.metadata(**kw)
    def test_feedback_insufficient(self):
        a=self.report('position,retention\n0,100\n10,50\n36,40\n');h=r.hypothesis(a);self.assertEqual(h['status'],'insufficient_evidence');self.assertIsNone(h['proposed_change'])
        a=self.report('position,retention\n0,100\n1,120\n2,130\n');self.assertIsNone(r.hypothesis(a)['proposed_change'])
    def test_feedback_fixture_not_claim(self):
        a=self.report('position,retention\n0,100\n1,80\n2,78\n');h=r.hypothesis(a);self.assertEqual(h['data_kind'],'synthetic_fixture');self.assertIn('owner_selection',h['status']);self.assertIn('unknown',h['reason']);self.assertEqual(h['analysis_sha256'],canonical(a))
    def test_timeline_mismatch(self):
        s=self.source('position,retention\n0,100\n1,80\n');self.timeline['duration_frames']=865
        with self.assertRaises(ValueError):r.analyze(s,self.timeline,self.binding,True,r.metadata())

class Integration(unittest.TestCase):
    # Reuse only setup/helpers, not inherited test methods.
    setUp=production_tests.Gates.setUp
    status=production_tests.Gates.status
    render=production_tests.Gates.render
    preview=production_tests.Gates.preview
    approve=production_tests.Gates.approve
    def ready(self):self.approve();self.e.run()
    def imported(self):return r.import_retention(self.e,ROOT/'stories/fixtures/v76_retention.csv','percent','percent',True,r.metadata())
    def test_final_required(self):
        self.preview()
        with self.assertRaises(ValueError):self.imported()
    def test_final_bundle_and_idempotency(self):
        self.ready();calls=list(self.calls);state=self.e.state.read_bytes();a=self.imported();self.assertEqual(a,self.imported());h=r.feedback(self.e,Path(a['path']));self.assertEqual(h,r.feedback(self.e,Path(a['path'])));self.assertEqual(self.calls,calls);self.assertEqual(self.e.state.read_bytes(),state);self.assertEqual(a['report']['data_kind'],'synthetic_fixture');self.assertEqual(a['report']['final_manifest_sha256'],self.e.candidate('final')['manifest']['sha256']);self.assertTrue(Path(h['path']).is_file())
        release=load(Path(self.e.status()['release']));self.assertTrue(p.verified(self.root,release['captions']).is_file());self.assertTrue(p.verified(self.root,release['publishing']).is_file());self.assertTrue(p.verified(self.root,release['final']['media']).is_file())
    def test_final_review_binds_exact_release(self):
        self.ready();s=r.reviewed_status(self.e);self.assertEqual(s['next'],'owner_final_review')
        with self.assertRaises(ValueError):r.final_review(self.e,'0'*64)
        a=r.final_review(self.e,s['final_sha256']);self.assertEqual(a,r.final_review(self.e,s['final_sha256']));self.assertEqual(r.reviewed_status(self.e)['next'],'ready_for_local_export');self.assertEqual(r.history(self.root)['episodes'][0]['next'],'ready_for_local_export')
        path=r.review_path(self.e,a['final_manifest_sha256']);a['release_sha256']='0'*64;save(path,a);self.assertEqual(r.reviewed_status(self.e)['next'],'owner_final_review')
    def test_fixture_label_required(self):
        self.ready()
        with self.assertRaisesRegex(ValueError,"requires --fixture"):r.import_retention(self.e,ROOT/"stories/fixtures/v76_retention.csv","percent","percent",False,r.metadata())
    def test_tampered_analysis(self):
        self.ready();a=self.imported();data=a['report'];data['early_retention']['1']['retention_percent']=99;path=self.root/'fake.json';save(path,data)
        with self.assertRaises(ValueError):r.feedback(self.e,path)
    def test_tampered_final(self):
        self.ready();Path(self.e.status()['final']).write_bytes(b'bad')
        with self.assertRaises(ValueError):self.imported()
    def test_history_order_and_read_only(self):
        self.ready();self.imported();b=copy.deepcopy(self.b);b['publishing']['title']='Revision two';e2=p.Episode(self.root,b);e2.approve_story();s=load(e2.state);s['updated_at_utc']='2026-01-01T10:00:00+01:00';save(e2.state,s);s=load(self.e.state);s['updated_at_utc']='2026-01-01T09:30:00+00:00';save(self.e.state,s);files={str(p):p.stat().st_mtime_ns for p in self.root.rglob('*') if p.is_file()};h=r.history(self.root,self.b['id']);self.assertEqual([x['brief_sha256'] for x in h['episodes']],[e2.hashes['brief_sha256'],self.e.hashes['brief_sha256']]);self.assertEqual(h['episodes'][1]['retention'][0]['data_kind'],'synthetic_fixture');self.assertEqual(files,{str(p):p.stat().st_mtime_ns for p in self.root.rglob('*') if p.is_file()});self.assertEqual(r.history(self.root,'not_present')['episodes'],[])
    def test_other_revision_rejected(self):
        self.ready();a=self.imported();b=copy.deepcopy(self.b);b['publishing']['title']='Revision two';e2=p.Episode(self.root,b);e2.approve_story()
        with self.assertRaises(ValueError):r.feedback(e2,Path(a['path']))
if __name__=='__main__':unittest.main()
