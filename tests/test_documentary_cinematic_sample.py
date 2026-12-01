"""Offline proof direction and V7.6 caption layout checks."""
from copy import deepcopy
import io
from contextlib import redirect_stdout
from pathlib import Path
import subprocess
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'engine'))
import documentary_cinematic_sample as sample
from documentary_prototype import synthetic_clock
from v74_picture import compile_pose


@unittest.skipUnless((Path(__file__).resolve().parents[1] / 'stories' / 'documentary').is_dir(),
                     'Historical documentary fixtures are external')
class CinematicSampleTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        brief = sample.plan()
        chapter = next(ch for ch in brief['chapters'] if ch['id'] == 'signal')
        baseline = sample.chapter_story(brief, deepcopy(chapter))
        cls.story = deepcopy(baseline)
        sample.apply_direction(cls.story)
        cls.node = sample.node_path(sample.ROOT)
        with redirect_stdout(io.StringIO()):
            cls.old, cls.old_cues = synthetic_clock(baseline, cls.node)
            cls.new, cls.new_cues = synthetic_clock(cls.story, cls.node)

    def test_visual_edit_preserves_clock_and_narration_cues(self):
        keys = ('id', 'start_frame', 'end_frame', 'action', 'hit')
        self.assertEqual([[s[k] for k in keys] for s in self.old['shots']],
                         [[s[k] for k in keys] for s in self.new['shots']])
        self.assertEqual(self.old_cues, self.new_cues)

    def test_switch_contact_activates_console(self):
        trace = compile_pose(self.new, self.node)
        bean = next(s for s in trace['shots'] if s['id'] == 'bean')
        contact, = [c for c in bean['contacts'] if c.get('event') == 'select_aux']
        self.assertTrue(contact['state']['active'])
        self.assertEqual(contact['error'], 0)

    def test_caption_adapter_has_landscape_anchors_and_valid_js(self):
        js = sample.sample_script(self.new, self.new_cues[:2], self.story)
        self.assertIn('let x=canvas.width/2-', js)
        self.assertIn('const y=canvas.height-126+', js)
        subprocess.run([self.node, '--input-type=module', '--check'], input=js, encoding='utf-8', check=True)
