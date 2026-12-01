"""Verify the synthetic opening and its drawing routes without a render."""
from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path
import subprocess
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'engine'))
import documentary_gemini_opening as opening


@unittest.skipUnless((Path(__file__).resolve().parents[1] / 'stories' / 'documentary').is_dir(),
                     'Historical documentary fixtures are external')
class GeminiOpeningTests(unittest.TestCase):
    def test_cinematic_cut_proves_contacts_and_keeps_faces_clear_of_the_windows(self):
        node = opening.node_path(opening.ROOT)
        with redirect_stdout(StringIO()):
            _, clock, _, report = opening.inputs(node, cinematic=True)
        self.assertEqual([shot['id'] for shot in clock['shots']], ['correct', 'separate', 'regain'])
        self.assertEqual(report['cut_frames'], [68, 123])
        trace = opening.compile_pose(clock, node)
        for shot, expected_window in ((trace['shots'][0], (1250, 1778)), (trace['shots'][2], (128, 656))):
            for frame in shot['frames']:
                actor, = frame['actors']
                camera = frame['camera']
                center_x = 960 + (actor['x'] - camera['x']) * camera['z']
                half_width = 110 * camera['z'] * actor['scale']
                self.assertTrue(center_x + half_width < expected_window[0]
                                or center_x - half_width > expected_window[1])
            contact, = shot['contacts']
            self.assertEqual(contact['frame'], report['contacts'][shot['id']])
            self.assertEqual(contact['error'], 0)

    def test_compiled_opening_binds_both_shots_and_captions(self):
        with redirect_stdout(StringIO()):
            story, clock, captions, report = opening.inputs(opening.node_path(opening.ROOT))
        self.assertEqual((report['clock'], report['audio']), ('synthetic', 'silent'))
        self.assertEqual([shot['id'] for shot in clock['shots']], ['cabin', 'exterior'])
        self.assertEqual(report['cut_frame'], clock['shots'][0]['end_frame'])
        self.assertEqual(report['frames'], clock['shots'][1]['end_frame'])
        self.assertEqual(report['caption_count'], len(clock['openingCues']))
        self.assertEqual(' '.join(line for line in captions.splitlines() if line and line[0].isalpha()),
                         ' '.join(shot['text'] for shot in story['scenes']))

    def test_opening_draws_the_cabin_then_accelerating_exterior_motion(self):
        script = """
import assert from 'node:assert/strict';
import {correctionRoll, installTreatment, motionAt} from './engine/documentary_gemini_opening.mjs';
const labels = [];
const rotations = [];
const blank = () => {};
const ctx = Object.assign(Object.fromEntries(['save', 'restore', 'fillRect', 'beginPath', 'closePath',
    'moveTo', 'lineTo', 'fill', 'stroke', 'clip', 'rect', 'translate', 'scale'].map(key => [key, blank])), {
    createLinearGradient: () => ({addColorStop: blank}),
    fillText: text => labels.push(text), measureText: text => ({width: text.length * 27}),
    rotate: angle => rotations.push(angle),
});
let cabinPictures = 0;
globalThis.window = {render() { cabinPictures++; }};
installTreatment({width: 1920, height: 1080, getContext: () => ctx}, {
    fps: 24, duration_frames: 171, shots: [{start_frame: 0}, {start_frame: 60}],
    openingCues: [{start_frame: 4, end_frame: 52, words: [{text: 'Agena drifts'}]}],
});
window.render(48 / 24);
assert.equal(cabinPictures, 1);
assert.ok(rotations[0] < 0);
assert.ok(labels.includes('Agena drifts'));
labels.length = 0;
window.render(60 / 24);
assert.equal(cabinPictures, 1);
assert.ok(labels.includes('AGENA') && labels.includes('GEMINI'));
assert.ok(!labels.includes('Agena drifts'));
assert.ok(rotations.at(-1) > 0);
assert.ok(motionAt(7).distance > motionAt(4).distance);
assert.ok(motionAt(7).roll - motionAt(6).roll > motionAt(4).roll - motionAt(3).roll);
assert.ok(correctionRoll(20, 21, 44) > 0);
assert.equal(correctionRoll(34, 21, 44), 0);
assert.ok(correctionRoll(58, 21, 44) > 0);
"""
        subprocess.run([opening.node_path(opening.ROOT), '--input-type=module', '--eval', script],
                       cwd=opening.ROOT, check=True)
