import json
from pathlib import Path
import subprocess
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'engine'))
from v76_creative import compile_brief, creative_review, ideas, load

STORIES = ROOT / 'stories'
MISSING_GUARD = STORIES / 'creative_trials/creative_missing_guard.brief.json'
ORBITAL = STORIES / 'fixtures/v76_orbital_silence.brief.json'
PHASE3 = sorted((STORIES / 'phase3_acceptance').glob('*.brief.json'))


def compile_fixture(path):
    story, _, direction = compile_brief(load(path))
    return story, direction


class CreativeReviewTests(unittest.TestCase):
    @unittest.skipUnless(PHASE3, 'Historical acceptance briefs are external')
    def test_phase3_pattern(self):
        examples = [compile_fixture(path) for path in PHASE3]
        self.assertEqual(len(examples), 10)
        for story, direction in examples:
            with self.subTest(story=story['id']):
                result = creative_review(story, direction, (s for s, _ in examples))
                self.assertEqual({f['code'] for f in result['findings']}, {
                    'MONITOR_DEPENDENCE', 'REPEATED_COMPOSITION', 'REUSED_SHOT_SEQUENCE',
                    'LITTLE_PHYSICAL_PROGRESSION', 'TEXT_LED_BOOKENDS',
                })
                self.assertEqual(len(result['matching_episode_ids']), 9)
                self.assertEqual(len(result['monitor_evidence_scenes']), 5)
                self.assertEqual(result['physical_action_scenes'], [])

    def test_positive_references_with_holds_and_selective_display_text(self):
        comparisons = [compile_fixture(path)[0] for path in PHASE3]
        references = [(ORBITAL, 2)]
        if MISSING_GUARD.is_file():
            references.append((MISSING_GUARD, 0))
        for path, monitor_count in references:
            story, direction = compile_fixture(path)
            with self.subTest(story=story['id']):
                result = creative_review(story, direction, comparisons)
                self.assertEqual(result['findings'], [])
                self.assertEqual(len(result['monitor_evidence_scenes']), monitor_count)
                self.assertEqual(len(result['physical_action_scenes']), 3)
                self.assertNotIn(story['scenes'][-1]['id'], result['physical_action_scenes'])

    def test_distinct_static_shots_have_no_motion_requirement(self):
        brief = load(ORBITAL)
        brief['beats'] = [brief['beats'][i] for i in (0, 4, 5)]
        brief['script'] = ' '.join(beat['text'] for beat in brief['beats'])
        brief['impact_words'] = []
        story, _, direction = compile_brief(brief)
        result = creative_review(story, direction)
        self.assertEqual(result['physical_action_scenes'], [])
        self.assertEqual(result['findings'], [])

    @unittest.skipUnless(len(PHASE3) >= 2, 'Historical acceptance briefs are external')
    def test_cli_comparison_is_advisory(self):
        result = subprocess.run(
            [sys.executable, '-B', str(ROOT / 'produce.py'), 'check', str(PHASE3[0]),
             '--compare', str(PHASE3[1])],
            cwd=ROOT, capture_output=True, text=True, check=True,
        )
        review = json.loads(result.stdout)['creative_review']
        self.assertEqual(review['matching_episode_ids'], [load(PHASE3[1])['id']])

    def test_local_ideas_have_distinct_editorial_prompts(self):
        entries = ideas(STORIES / 'templates/v76_research.json')['ideas']
        self.assertEqual(len({entry['outline'] for entry in entries}), len(entries))
        hooks = [hook for entry in entries for hook in entry['hook_candidates']]
        self.assertEqual(len(hooks), len(set(hooks)))
