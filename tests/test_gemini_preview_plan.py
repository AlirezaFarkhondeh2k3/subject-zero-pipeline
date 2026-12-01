"""Exercise the Gemini preview plan and painter without rendering or encoding."""
from pathlib import Path
import subprocess
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'engine'))
import documentary_gemini_preview as preview


@unittest.skipUnless((Path(__file__).resolve().parents[1] / 'stories' / 'documentary').is_dir(),
                     'Historical documentary fixtures are external')
class GeminiPreviewPlanTests(unittest.TestCase):
    def test_plan_contains_single_labeled_separation_and_exact_docking_script(self):
        doc, labels = preview.load_plan()
        entries = [entry for block in doc['chapters'] for entry in block['scenes']]
        labeled, = [i for i, entry in enumerate(entries) if entry.get('visual') == 'separate_labeled']
        self.assertEqual(labeled, 1)
        self.assertIn('capsule he shares', entries[0]['scene']['text'])
        self.assertIn('uncrewed vehicle', entries[1]['scene']['text'])
        self.assertIn('CREW CAPSULE', labels[0])
        self.assertIn('DOCKING TARGET', labels[1])
        accepted, = [block for block in doc['chapters'] if block['reuse']]
        self.assertEqual(accepted['scenes'], preview.read(preview.PROOF)['chapters'][0]['scenes'])
        self.assertEqual(len({entry['scene']['id'] for entry in entries}), len(entries))

    def test_chapter_clock_merges_two_blocks_into_one_marker(self):
        rows = []
        for ident, parent, frames in [('a', 'a', 48), ('b1', 'b', 24), ('b2', 'b', 96)]:
            block = dict(id=ident, parent=parent, title=parent)
            data = dict(duration_frames=frames, shots=[])
            cues = [dict(t0=0, t1=.25, words=[dict(text='word', a=0, b=.2)])]
            rows.append((block, None, None, data, cues, None))
        master, srt = preview.whole_clock(rows)
        self.assertEqual([m['start_frame'] for m in master['chapters']], [0, 48])
        self.assertEqual([cue['t0'] for cue in srt], [0, 2, 3])
        self.assertEqual(master['duration_frames'], 168)

    def test_painter_draws_labels_once_and_burns_captions_on_recovery_picture(self):
        script = """
import assert from 'node:assert/strict';
import {installTreatment} from './engine/documentary_gemini_preview.mjs';
const words = [];
const blank = () => {};
const ctx = Object.assign(Object.fromEntries(['save', 'restore', 'fillRect', 'beginPath', 'closePath',
    'moveTo', 'lineTo', 'fill', 'stroke', 'clip', 'rect', 'translate', 'scale', 'rotate', 'quadraticCurveTo',
    'arc', 'setLineDash'].map(key => [key, blank])), {createLinearGradient: () => ({addColorStop: blank}),
    fillText: text => words.push(text), measureText: text => ({width: text.length * 27})});
globalThis.window = {render: blank};
installTreatment({width: 1920, height: 1080, getContext: () => ctx}, {fps: 24, duration_frames: 72,
    shots: [{id: 'one', start_frame: 0, end_frame: 24}, {id: 'two', start_frame: 24, end_frame: 48},
            {id: 'three', start_frame: 48, end_frame: 72}],
    geminiVisuals: {one: {kind: 'exterior', mode: 'separate_labeled'}, two: {kind: 'evidence', mode: 'recovery_map'},
                    three: {kind: 'evidence', mode: 'radio_gap'}},
    craftLabels: ['CREW CAPSULE', 'DOCKING TARGET'],
    geminiCues: [{start_frame: 24, end_frame: 48, words: [{text: 'Pacific'}]}]});
window.render(.5);
assert.ok(words.includes('CREW CAPSULE') && words.includes('DOCKING TARGET'));
words.length = 0;
window.render(1.5);
assert.ok(words.includes('RECOVERY AREA') && words.includes('Pacific'));
assert.ok(!words.includes('CREW CAPSULE'));
words.length = 0;
window.render(2.1);
assert.ok(words.includes('TRACKING NETWORK  /  SCHEMATIC') && !words.includes('OUT OF RADIO RANGE'));
window.render(2.9);
assert.ok(words.includes('OUT OF RADIO RANGE'));
"""
        subprocess.run([preview.node_path(preview.ROOT), '--input-type=module', '--eval', script],
                       cwd=preview.ROOT, check=True)
