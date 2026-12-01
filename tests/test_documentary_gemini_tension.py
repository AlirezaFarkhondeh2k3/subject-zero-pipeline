"""Check the authored proof's action and evidence timing without rendering."""
from contextlib import redirect_stdout
from copy import deepcopy
from io import StringIO
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'engine'))
import documentary_gemini_tension as tension


@unittest.skipUnless((Path(__file__).resolve().parents[1] / 'stories' / 'documentary').is_dir(),
                     'Historical documentary fixtures are external')
class GeminiTensionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        doc = tension.read(tension.BRIEF)
        story = tension.chapter_story(doc, doc['chapters'][0])
        cls.node = tension.node_path(tension.ROOT)
        with redirect_stdout(StringIO()):
            cls.data, cls.cues = tension.synthetic_clock(story, cls.node)
        cls.trace = tension.compile_pose(cls.data, cls.node)

    def test_narration_clock_binds_contact_caption_and_hold(self):
        picture = tension.picture_timeline(self.data, self.cues, self.trace)
        correct = next(shot for shot in self.data['shots'] if shot['id'] == 'correct')
        self.assertGreaterEqual(correct['end_frame'] - picture['contactFrame'], 36)
        self.assertEqual(len(picture['tensionCues']), len(self.cues))
        self.assertEqual([word['text'] for cue in picture['tensionCues'] for word in cue['words']
                          if 'emphasis_frame' in word], ['lock', 'again.'])
        with tempfile.TemporaryDirectory() as directory:
            srt = Path(directory) / 'proof.srt'
            srt.write_text(tension.captions_srt(self.cues), encoding='utf8')
            self.assertEqual(tension.check_captions(srt, self.data['duration_frames']), len(self.cues))

    def test_missing_contact_stops_before_picture(self):
        trace = deepcopy(self.trace)
        next(shot for shot in trace['shots'] if shot['id'] == 'correct')['contacts'].clear()
        with self.assertRaisesRegex(ValueError, 'Control must make contact'):
            tension.picture_timeline(self.data, self.cues, trace)

    def test_horizon_holds_then_drifts_again(self):
        script = """
import assert from 'node:assert/strict';
import {rollAt} from './engine/documentary_gemini_tension.mjs';
const fps = 24;
assert.equal(rollAt({id: 'quiet', action: 1}, 50, fps), 0);
assert.equal(rollAt({id: 'drift', action: 1, end_frame: 120}, 119, fps), .33);
assert.equal(rollAt({id: 'correct', action: 5}, 130, fps, 132), .33);
assert.equal(rollAt({id: 'correct', action: 5}, 144, fps, 132), 0);
assert.equal(rollAt({id: 'return', action: 9}, 216, fps), 0);
assert.ok(rollAt({id: 'return', action: 9}, 244, fps) > 0);
"""
        subprocess.run([self.node, '--input-type=module', '--eval', script], cwd=tension.ROOT, check=True)
