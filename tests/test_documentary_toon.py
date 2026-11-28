"""Check shared-style geometry, exact evidence and historical profile isolation."""
from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'engine'))
import documentary_centralia_rebuild as road
from documentary_toon import load_toon_brief
from v4_cache import save

BRIEFS = ROOT / 'stories' / 'documentary'


class DocumentaryToonTests(unittest.TestCase):
    def test_both_formats_use_one_profile_and_native_cue_contract(self):
        for name in ('notorious_murderers', 'the_forged_will', 'the_pharmacy_receipt'):
            with self.subTest(edition=name), redirect_stdout(StringIO()):
                doc = load_toon_brief(BRIEFS / (name + '.json'))
                pictures = []
                for chapter in doc['chapters']:
                    story = road.chapter_story(doc, chapter)
                    data, cues = road.synthetic_clock(story, road.node_path(ROOT))
                    pictures.extend(road.checked_pictures([(chapter, story, None, data, cues, None)]))
                explains = [p for p in pictures if 'explanation' in p]
                self.assertEqual(len(explains), 10 if doc['format'] == 'documentary' else 1)
                for picture in explains:
                    self.assertEqual(picture['rebuild']['layout'], 'desk')
                    phases = picture['explanation']
                    self.assertLess(phases['reveal'], phases['action'])
                    self.assertLess(phases['action'], phases['result'])
                    self.assertGreaterEqual(phases['exit'] - phases['result'], 18)

    def test_rejects_unrelated_style_and_wrong_parent(self):
        path = BRIEFS / 'the_forged_will.json'
        for name, bad, message in (
            ('profile', 'visual-investigation', 'shared Sci-Fi Toon'),
            ('parent', {'id': 'notorious_murderers', 'shots': ['same', 'same']}, 'parent shots'),
        ):
            with self.subTest(field=name), TemporaryDirectory() as folder:
                doc = load_toon_brief(path)
                doc[name] = bad
                edited = Path(folder) / 'draft.json'
                save(edited, doc)
                with self.assertRaisesRegex(ValueError, message):
                    load_toon_brief(edited)


if __name__ == '__main__':
    unittest.main()
