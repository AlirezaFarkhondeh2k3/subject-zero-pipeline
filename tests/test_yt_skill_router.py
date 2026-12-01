from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import youtube_skills as cli
from v4_cache import save
from v74_contract import load
from v76_production import Episode
from yt_local_package import caption_at, metadata_draft, thumbnail_frame, title_candidates
from yt_skill_router import Checkout, ROUTES, record_contribution, record_creative, route


@unittest.skipUnless((Path(__file__).resolve().parents[1] / 'tools/youtube-agent-skill/.git').exists(), 'External reviewed skill checkout required')
class Routes(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.repo = Checkout(cli.ROOT/'tools/youtube-agent-skill')

    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name).resolve()

    def input(self, name, data):
        path = self.root/(name+'.json')
        save(path,data)
        return path

    def transcript(self):
        path = self.root/'test.srt'
        path.write_text('\n\n'.join(f'{i+1}\n00:00:{i*8:02d},000 --> 00:00:{i*8+6:02d},000\n'
                                        f'Section evidence number {i}' for i in range(7)),encoding='utf8')
        return path

    def test_exact_eleven_skills_select_stage_and_skip_missing_sources(self):
        names = {name for stage in ROUTES.values() for name in stage}
        self.assertEqual(names, {'yt-viral','yt-plan','yt-script','yt-package','yt-seo','yt-edit','yt-retention',
                                 'yt-audit','yt-comment','yt-chapters','yt-shorts'})
        for name in names:
            self.assertIn(f'name: {name}'.encode(), self.repo.blob(f'{name}/SKILL.md'))
        with patch.object(self.repo,'blob',side_effect=AssertionError('should not load guidance')):
            report = route(self.root,self.repo,'analytics',{})['report']
        self.assertEqual(set(row['skill'] for row in report['results']), {'yt-retention','yt-audit','yt-comment'})
        self.assertTrue(all(row['state']=='skipped' for row in report['results']))

    def test_only_supplied_batch_tools_run_and_reuse_cache(self):
        source = self.input('observations',dict(observed_at_utc='2026-11-27T03:00:00Z',cohort='synthetic Shorts fixture',
            videos=[dict(channel='Fixture',title=f'Signal {n}',views=v,url=f'https://youtu.be/{n:011}',duration=42)
                    for n,v in enumerate((10,11,12,55))]))
        planning = self.input('plan',dict(available_minutes=120,candidates=[
            dict(id='anchor',title='Anchor',format='short',promise='One reveal',existing_assets=['draft'],estimated_minutes=70),
            dict(id='other',title='Other',format='short',promise='A second reveal',existing_assets=[],estimated_minutes=75)]))
        supplied = {'research':source, 'planning':planning}
        first = route(self.root,self.repo,'idea-batch',supplied)
        self.assertEqual([r['state'] for r in first['report']['results']],['advisory','advisory'])
        score = load(first['report']['results'][0]['output'])['result']['outliers'][0]
        self.assertGreater(score['multiple'], 2)
        plan = load(first['report']['results'][1]['output'])['result']
        self.assertEqual(([r['id'] for r in plan['selected']],[r['id'] for r in plan['deferred']],plan['unallocated_minutes']),
                         (['anchor'],['other'],50))
        with patch('yt_skill_router.deterministic',side_effect=AssertionError('cache miss')):
            self.assertEqual(route(self.root,self.repo,'idea-batch',supplied),first)

    def test_missing_metrics_block_instead_of_becoming_zero(self):
        source = self.input('bad',dict(observed_at_utc='2026-11-27T03:00:00Z',cohort='synthetic',
            videos=[dict(channel='Fixture',title='Missing views',url='https://youtu.be/fixture0001',duration=42)]))
        row = route(self.root,self.repo,'idea-batch',{'research':source})['report']['results'][0]
        self.assertEqual(row['state'],'blocked_input')

    def test_actual_scored_hooks_titles_chapters_and_trimming_tools(self):
        hook = 'The ship sees a sunrise indoors.'
        hooks = self.input('hooks',[hook])
        titles = self.input('titles',[dict(title='The Orange Window',thumbnail_text='WINDOW')])
        result = route(self.root,self.repo,'long-form',{'hooks':hooks,'title_pairs':titles,'transcript':self.transcript()})
        got = {item['skill']:item for item in result['report']['results']}
        self.assertEqual(got['yt-seo']['state'],'skipped')
        outputs = {name:load(row['output'])['result'] for name,row in got.items() if 'output' in row}
        self.assertEqual(outputs['yt-script'][0]['hook'],hook)
        self.assertTrue(any(issue[0]=='duplicate' for issue in outputs['yt-package'][0]['issues']))
        self.assertTrue(outputs['yt-chapters']['valid'])
        self.assertEqual(outputs['yt-chapters']['chapters'][0]['start'],0)
        self.assertTrue(any(cut['kind']=='DEAD' for cut in outputs['yt-edit']['cuts']))

    def test_contribution_needs_explicit_review_and_exact_episode_binding(self):
        snapshot = self.input('snapshot',{'observations':[]})
        binding = dict(episode_id='fixture',brief_sha256='a'*64,report_sha256='c'*64,final_media_sha256='b'*64)
        result = route(self.root,self.repo,'analytics',{'channel_snapshot':snapshot},binding=binding)
        self.assertFalse((self.root/'cache/youtube_skills/contributions').exists())
        evidence = record_contribution(self.root,Path(result['path']),'yt-audit',snapshot,'owner')['contribution']
        self.assertEqual(evidence['binding'],binding)
        with self.assertRaisesRegex(ValueError,'routed skill'):
            record_contribution(self.root,Path(result['path']),'yt-comment',snapshot,'owner')

    def test_shorts_handoff_routes_parent_transcript_and_only_supplied_hooks(self):
        transcript = self.transcript()
        earlier = route(self.root,self.repo,'shorts-extraction',{'parent_transcript':transcript})
        self.assertEqual([x['state'] for x in earlier['report']['results']],['editorial_handoff','skipped'])
        hooks = self.input('extract_hooks',['That monitor already has your answer.'])
        reroute = route(self.root,self.repo,'shorts-extraction',{'parent_transcript':transcript,'hooks':hooks})
        self.assertEqual([x['state'] for x in reroute['report']['results']],['editorial_handoff','advisory'])

    def test_creative_record_requires_exact_draft_and_unchanged_inputs(self):
        episode = Episode(self.root, load(cli.ROOT/'stories/fixtures/v76_bunker_key.brief.json'))
        binding = dict(episode_id=episode.brief['id'], brief_sha256=episode.hashes['brief_sha256'])
        hooks = self.input('hooks', episode.brief['hooks'])
        notes = self.input('sources', dict(observed_on='2026-11-27', ranking_status='Fixture without rankings',
            observations=[dict(url='https://example.com/source', observation='Fixture only')]))
        plan = self.input('retention-plan', dict(opening='Open on the double',
            hypothesis='Move the reaction earlier if needed', measurement='Check five-second retention'))
        topic = route(self.root, self.repo, 'topic-research', {'source_notes':notes})
        story = route(self.root, self.repo, 'creative-story', {'hooks':hooks, 'retention_plan':plan}, binding=binding)
        paths = [Path(topic['path']), Path(story['path'])]
        review = self.input('review', dict(author='Codex', decisions=[
            dict(stage='topic-research', skill='yt-viral', field='/beats/0/text',
                 guidance='Check evidence quality', effect='Keep the premise fictional'),
            dict(stage='creative-story', skill='yt-script', field='/selected_hook',
                 guidance='Score alternate openings', effect='Use the strongest direct premise'),
            dict(stage='creative-story', skill='yt-retention', field='/beats/0',
                 guidance='Measure opening clarity', effect='Open on the double'),
        ]))
        out = self.root/'evidence.json'
        evidence = record_creative(self.root, self.repo, episode, review, paths, out)
        self.assertEqual(evidence, load(out))
        self.assertEqual(evidence['binding'], binding)
        self.assertIsNotNone(evidence['contributions'][1]['result_sha256'])
        self.assertIsNone(evidence['contributions'][2]['result_sha256'])
        changed = dict(episode.brief, title='Different draft')
        with self.assertRaisesRegex(ValueError, 'exact draft'):
            record_creative(self.root, self.repo, Episode(self.root, changed), review, paths, out)
        result_path = Path(story['report']['results'][0]['output'])
        original_result = result_path.read_bytes()
        save(result_path, {'result': []})
        with self.assertRaisesRegex(ValueError, 'Routed output changed'):
            record_creative(self.root, self.repo, episode, review, paths, out)
        result_path.write_bytes(original_result)
        save(hooks, ['A changed input'])
        with self.assertRaisesRegex(ValueError, 'Routed input changed'):
            record_creative(self.root, self.repo, episode, review, paths, out)

    def test_synthetic_retention_cannot_support_creative_changes(self):
        episode = Episode(self.root, load(cli.ROOT/'stories/fixtures/v76_bunker_key.brief.json'))
        prior = dict(episode_id='prior_short', brief_sha256='a'*64)
        csv = self.root/'retention.csv'
        csv.write_text('seconds,retention\n0,100\n1,75\n', encoding='utf8')
        options = self.input('options', dict(axis='seconds', unit='percent', fixture=True))
        report = self.input('retention', dict(data_kind='synthetic_fixture'))
        with patch('yt_skill_router.import_retention', return_value={'path':str(report)}):
            result = route(self.root, self.repo, 'analytics', {'retention':csv,'retention_options':options},
                           episode=episode, binding=prior)
        review = self.input('review', dict(author='GPT', decisions=[
            dict(stage='analytics', skill='yt-retention', field='/beats/0',
                 guidance='Inspect the first second', effect='Move the reveal earlier'),
        ]))
        with self.assertRaisesRegex(ValueError, 'Synthetic retention'):
            record_creative(self.root, self.repo, episode, review, [Path(result['path'])], self.root/'record.json')

        save(options, dict(axis='seconds', unit='percent', fixture=False))
        save(report, dict(data_kind='owner_supplied_observation'))
        with patch('yt_skill_router.import_retention', return_value={'path':str(report)}):
            result = route(self.root, self.repo, 'analytics', {'retention':csv,'retention_options':options},
                           episode=episode, binding=prior)
        evidence = record_creative(self.root, self.repo, episode, review,
                                   [Path(result['path'])], self.root/'record.json')
        self.assertEqual(evidence['contributions'][0]['source_binding'], prior)

    def test_draft_preserves_credits_and_deduplicates_hashtags(self):
        original = dict(title='The Orange Window',description='Fiction. Credit. #SubjectZero',
                        tags=['Subject Zero','science fiction','animated horror'],category_id='1',
                        language='en',made_for_kids=False)
        draft, hashes = metadata_draft(dict(metadata=original,content_kind='fiction'))
        self.assertTrue(draft['description'].startswith(original['description']))
        self.assertEqual(hashes,['#ScienceFiction','#AnimatedHorror'])
        self.assertEqual(draft['tags'],original['tags'])
        self.assertEqual(title_candidates(original['title'],'The ship sees sunrise.'),[original['title'],'The ship sees sunrise.'])
        self.assertEqual(thumbnail_frame(dict(shots=[dict(start_frame=0,end_frame=100,action=2)]),900,24),48)
        self.assertEqual(caption_at([dict(t0=1,t1=3,words=[dict(text='Window')])],2),'Window')
