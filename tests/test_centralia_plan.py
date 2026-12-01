"""Validate Centralia's production story binding without synthesis or rendering."""
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'engine'))
import documentary_centralia_plan as centralia


@unittest.skipUnless((Path(__file__).resolve().parents[1] / 'stories' / 'documentary').is_dir(),
                     'Historical documentary fixtures are external')
class CentraliaPlanTests(unittest.TestCase):
    def test_script_binds_the_opening_and_ordered_chapters(self):
        plan, doc = centralia.load_story()
        self.assertEqual(list(dict.fromkeys(unit['parent'] for unit in doc['chapters'])),
                         ['road', 'fire', 'control', 'choice', 'leaving'])
        opening = centralia.read(centralia.OPENING)['opening']
        self.assertEqual(doc['chapters'][0]['scenes'][0]['scene']['text'], opening)
        ids = [entry['scene']['id'] for block in doc['chapters'] for entry in block['scenes']]
        self.assertEqual(len(ids), len(set(ids)))
        self.assertTrue(all(set(short['shots']) <= set(ids) for short in plan['short_candidates']))

    def test_each_preparation_unit_is_within_the_narration_contract(self):
        _, doc = centralia.load_story()
        for block in doc['chapters']:
            story = centralia.chapter_story(doc, block)
            centralia.validate(story)
            self.assertLessEqual(sum(len(scene['text'].split()) for scene in story['scenes']), 220)
