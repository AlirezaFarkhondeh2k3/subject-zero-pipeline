"""Check the sourced shot plan and scoped picture inputs without rendering."""
from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'engine'))
import documentary_centralia_rebuild as rebuild


@unittest.skipUnless((Path(__file__).resolve().parents[1] / 'stories' / 'documentary').is_dir(),
                     'Historical documentary fixtures are external')
class CentraliaRebuildTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.doc = rebuild.load_brief()
        cls.block = cls.doc['chapters'][0]
        story = rebuild.chapter_story(cls.doc, cls.block)
        with redirect_stdout(StringIO()):
            cls.data, cls.cues = rebuild.synthetic_clock(story, rebuild.node_path(rebuild.ROOT))

    def picture(self, index, beat=None):
        return rebuild.picture_for_shot(beat or self.block['scenes'][index], self.data['shots'][index],
                                        self.data, self.cues)

    def test_later_shot_is_scoped_and_keeps_native_time_coordinates(self):
        picture = self.picture(2)
        shot, = picture['shots']
        self.assertEqual(shot['index'], 0)
        self.assertGreater(shot['start_frame'], 0)
        self.assertEqual(shot['start_frame'], self.data['shots'][2]['start_frame'])
        self.assertTrue(all(c['end_frame'] > shot['start_frame'] and c['start_frame'] < shot['end_frame']
                            for c in picture['hostCues']))
        self.assertNotIn('explanation', self.picture(1))

    def test_explanation_result_holds_through_the_cut(self):
        picture = self.picture(2)
        clock = picture['explanation']
        self.assertEqual(clock['shot'], 'air_below')
        self.assertEqual(clock['exit'], picture['shots'][0]['end_frame'])
        self.assertGreaterEqual(clock['exit'] - clock['result'], 18)

    def test_extra_visual_cues_require_a_unique_native_word(self):
        beat = dict(self.block['scenes'][0], visual_cues=['the'])
        with self.assertRaisesRegex(ValueError, 'expected one native onset'):
            self.picture(0, beat)


if __name__ == '__main__':
    unittest.main()
