"""Frozen narration labels and production gate integration without synthesis."""
from contextlib import redirect_stderr, redirect_stdout
from copy import deepcopy
from io import StringIO
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

from test_v74_contract import ROOT

sys.path.insert(0, str(ROOT))
import produce
from v4_cache import save
from v74_contract import load, norm
from v74_media import canonical
from v76_production import Episode
from v77_story_quality import DIMENSIONS, evaluate


FIXTURES = ROOT / 'stories/fixtures/story_quality'
PLOT = dict(trigger='device repeats a warning', mechanism='contact borrows final words',
            payoff='own voice warns after contact denied')

# Editorial scores were supplied separately from the frozen expected decisions.
# In production a cold reader supplies notes and selects each quote individually.
ANNOTATIONS = {
    'bunker_gap': [2, 1, 0, 1, 1, 1, 1],
    'bunker_repair': [2, 2, 2, 2, 2, 2, 2],
    'platform_last_train': [2, 2, 2, 2, 2, 2, 2],
    'bunker_station_copy': [2, 2, 2, 2, 2, 2, 2],
    'mirror_contradiction': [1, 2, 2, 0, 0, 0, 0],
    'pressure_log': [2, 2, 2, 2, 2, 2, 2],
    'missing_call': [2, 2, 2, 2, 2, 2, 2],
    'forest_interrupt': [2, 2, 2, 2, 0, 1, 1],
    'clinic_jump': [1, 0, 0, 1, 0, 0, 0],
    'pressure_station_copy': [2, 2, 2, 2, 2, 2, 2],
    'call_paraphrase': [2, 2, 2, 2, 2, 2, 2],
    'uncertain_provenance': [2, 2, 2, 2, 1, 1, 2],
}


def brief_for(case):
    # Minimal valid directions isolate narration and approval behavior in this suite.
    beats = []
    for i, text in enumerate(case['beats']):
        tokens = [norm(word) for word in text.split()]
        cue = next(word for word in tokens if word and tokens.count(word) == 1)
        beats.append(dict(id=f'beat_{i}', text=text, action_word=cue, hit_word=cue,
                          direction=dict(template='establish', environment='bunker',
                                         participants=[dict(id='zero', slot='center')], objects=[], events=[]),
                          requirements=[dict(id='show_zero', kind='show_actor', actor='zero')]))
    hook = ' '.join(case['beats'][0].split()[:6])
    return dict(schema=2, id=case['id'], title=case['id'], script=' '.join(case['beats']), beats=beats,
                hooks=[hook, 'Someone left a warning.', 'The door has a memory.', 'The signal was early.',
                       'The light came back.'], selected_hook=hook,
                publishing=dict(title=case['id'], description='Synthetic fictional fixture.', tags=[],
                                cover_brief='Show the location.'))


def assessment_for(brief, scores=None):
    case_id = brief['id']
    values = ANNOTATIONS.get(case_id) if scores is None else scores
    if values is None:
        return None
    opening, middle, ending = [beat['text'] for beat in brief['beats']]
    excerpts = [opening, opening, opening, middle, middle, ending, ending]
    assessed = {name: dict(score=value, evidence=excerpt if value else '',
                           note=('Narration evidence supplied for this fixture.' if value
                                 else 'The narrated beat leaves this element unresolved.'))
                for name, value, excerpt in zip(DIMENSIONS, values, excerpts)}
    plot = PLOT if case_id in ('missing_call', 'call_paraphrase') else {
        'trigger': 'anomaly for '+case_id, 'mechanism': 'causal rule for '+case_id,
        'payoff': 'consequence for '+case_id}
    return dict(schema=1, brief_sha256=canonical(brief), reviewer='Fixture editorial review',
                confidence='uncertain' if case_id == 'uncertain_provenance' else 'clear',
                scores=assessed, plot=plot)


def evaluate_split(name, include_assessments=True):
    cases = load(FIXTURES / f'{name}.json')['cases']
    briefs = {case['id']: brief_for(case) for case in cases}
    rows = []
    for case in cases:
        brief = briefs[case['id']]
        Episode(ROOT, brief)  # Validate through the installed compiler before scoring.
        references = []
        if case.get('reference'):
            previous = briefs[case['reference']]
            review = assessment_for(previous)
            references.append(dict(id=previous['id'], script=previous['script'],
                                   brief_sha256=canonical(previous), plot=review['plot']))
        rows.append((case, evaluate(brief, references, assessment_for(brief) if include_assessments else None)))
    return rows


class QualityFixtures(unittest.TestCase):
    def test_labeled_splits(self):
        for split in ('development', 'heldout'):
            for case, result in evaluate_split(split):
                with self.subTest(split=split, case=case['id']):
                    self.assertEqual(result['decision'], case['expected'])
                    if case['id']=='call_paraphrase':
                        self.assertEqual(result['matches'][0]['kinds'], ['SIMILAR_PLOT'])

    def test_unassessed_story_never_passes(self):
        for split in ('development', 'heldout'):
            self.assertNotIn('PASS', [result['decision'] for _, result in evaluate_split(split, False)])

    def test_hidden_context_or_changed_brief_does_not_bind(self):
        fixture = load(FIXTURES / 'development.json')['cases'][1]
        brief = brief_for(fixture)
        brief['editorial_notes'] = 'The secret mission is to rescue the lighthouse keeper.'
        review = assessment_for(brief)
        review['scores']['character_goal']['evidence'] = brief['editorial_notes']
        self.assertEqual(evaluate(brief, assessment=review)['decision'], 'REVISE')
        review = assessment_for(brief)
        brief['publishing']['title'] = 'Changed revision'
        status = evaluate(brief, assessment=review)
        self.assertEqual(status['decision'], 'REVISE')
        self.assertIn('different brief', status['reasons'][0])


class QualityCLI(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.cases = load(FIXTURES/'development.json')['cases']
        self.brief = brief_for(self.cases[1])
        self.b = self.root/'brief.json'
        self.a = self.root/'assessment.json'
        save(self.b, self.brief)
        save(self.a, assessment_for(self.brief))

    def cli(self, *args):
        out, err = StringIO(), StringIO()
        with patch.object(produce, 'ROOT', self.root), redirect_stdout(out), redirect_stderr(err):
            code = produce.main([str(a) for a in args])
        return code, out.getvalue(), err.getvalue()

    def test_no_approval_until_review_passes(self):
        self.assertEqual(self.cli('story-qc', self.b)[0], 2)
        self.assertEqual(self.cli('approve', self.b, '--story')[0], 2)
        with patch('v76_production.invoke_renderer') as render:
            self.assertEqual(self.cli('run', self.b)[0], 2)
            render.assert_not_called()

    def test_pass_binds_review_and_preserves_explicit_owner_gate(self):
        code, out, _ = self.cli('story-qc', self.b, '--assessment', self.a)
        self.assertEqual((code, json.loads(out)['decision']), (0, 'PASS'))
        episode = Episode(self.root, self.brief)
        self.assertFalse((episode.approvals/'story.json').is_file())
        status = self.cli('approve', self.b, '--story', '--assessment', self.a)
        self.assertEqual(status[0], 0, status[2])
        self.assertEqual(json.loads(status[1])['quality_sha256'], canonical(load(episode.dir/'story_quality.json')))
        self.assertEqual(self.cli('approve', self.b, '--story')[0], 0)
        altered = load(episode.dir/'story_quality.json')
        altered['assessment']['reviewer'] = 'Tampered reviewer'
        save(episode.dir/'story_quality.json', altered)
        with patch('v76_production.invoke_renderer') as render:
            self.assertEqual(self.cli('run', self.b)[0], 2)
            render.assert_not_called()

    def test_rejected_duplicate_never_reaches_renderer(self):
        self.assertEqual(self.cli('approve', self.b, '--story', '--assessment', self.a)[0], 0)
        duplicate = deepcopy(self.brief)
        duplicate['id'] = 'another_episode'
        save(self.b, duplicate)
        code, out, _ = self.cli('story-qc', self.b)
        self.assertEqual((code, json.loads(out)['decision']), (2, 'REJECT'))
        self.assertEqual(self.cli('approve', self.b, '--story')[0], 2)
        self.assertFalse((Episode(self.root, duplicate).approvals/'story.json').is_file())
        with patch('v76_production.invoke_renderer') as render:
            self.assertEqual(self.cli('run', self.b)[0], 2)
            render.assert_not_called()

    def test_existing_legacy_style_approval_cannot_bypass_new_cli(self):
        Episode(self.root, self.brief).approve_story()
        with patch('v76_production.invoke_renderer') as render:
            self.assertEqual(self.cli('run', self.b)[0], 2)
            render.assert_not_called()

    def test_unsupported_scene_returns_reject(self):
        code, out, _ = self.cli('story-qc', ROOT/'stories/fixtures/v76_unsupported.brief.json')
        result = json.loads(out)
        self.assertEqual((code, result['decision']), (2, 'REJECT'))
        self.assertIn('UNSUPPORTED_REQUIREMENT', result['reasons'][0])
