"""Check Centralia's sourced opening and painter without rendering or encoding."""
from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path
import subprocess
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'engine'))
import documentary_centralia_proof as proof


@unittest.skipUnless((Path(__file__).resolve().parents[1] / 'stories' / 'documentary').is_dir(),
                     'Historical documentary fixtures are external')
class CentraliaProofTests(unittest.TestCase):
    def test_cinematic_revision_preserves_caption_clock_and_uses_declared_beats(self):
        with redirect_stdout(StringIO()):
            node = proof.node_path(proof.ROOT)
            baseline, _, captions, report = proof.inputs(node)
            revised, treatment, revised_captions, revised_report = proof.inputs(node, cinematic=True)
        self.assertEqual(revised, baseline)
        self.assertEqual(revised_captions, captions)
        self.assertEqual(revised_report['frames'], report['frames'])
        self.assertEqual(treatment['centraliaMotion'], dict(reveal=44, below=92, **{'return': 171}, homes=227, end=297))

    def test_opening_uses_source_bound_script_and_baked_caption_cues(self):
        with redirect_stdout(StringIO()):
            story, data, _, report = proof.inputs(proof.node_path(proof.ROOT))
        brief = proof.read(proof.BRIEF)
        self.assertEqual(' '.join(s['text'] for s in story['scenes']), brief['opening'])
        self.assertEqual(report['source'], brief['sources']['chronology'])
        self.assertEqual(report['reveal_frame'], data['shots'][0]['end_frame'])
        self.assertEqual(report['caption_count'], len(data['centraliaCues']))
        words = [word['text'].strip('.') for cue in data['centraliaCues'] for word in cue['words']
                 if 'emphasis_frame' in word]
        self.assertEqual(words, ['sank', 'underground'])

    def test_same_road_silhouette_survives_the_underground_reveal(self):
        script = """
import assert from 'node:assert/strict';
import {cameraAt, installTreatment} from './engine/documentary_centralia_proof.mjs';
let labels = [], roads = [], points = [];
const blank = () => {};
const ctx = Object.assign(Object.fromEntries(['save', 'restore', 'closePath', 'fill', 'fillRect',
    'setLineDash', 'translate', 'scale'].map(name => [name, blank])), {
    beginPath() { points = []; }, moveTo(x, y) { points.push([x,y]); }, lineTo(x, y) { points.push([x,y]); },
    stroke() { if (this.strokeStyle === '#c3aa6a') roads.push(points); },
    createLinearGradient: () => ({addColorStop: blank}),
    createRadialGradient: () => ({addColorStop: blank}),
    fillText: text => labels.push(text), measureText: text => ({width: text.length * 27}),
});
globalThis.window = {};
installTreatment({width: 1920, height: 1080, getContext: () => ctx}, {
    fps: 24, duration_frames: 120, shots: [{start_frame: 0}, {start_frame: 44}],
    centraliaCues: [{start_frame: 0, end_frame: 44, words: [{text: 'sank', emphasis_frame: 13}]}],
});
window.render(28 / 24);
assert.ok(labels.includes('sank'));
assert.ok(!labels.includes('MINE FIRE'));
labels = [];
window.render(84 / 24);
assert.ok(labels.includes('MINE FIRE') && labels.includes('ILLUSTRATIVE MINE CUTAWAY'));
assert.deepEqual(roads[0], roads[1]);
assert.ok(Math.max(...roads[0].map(p => p[1])) - Math.min(...roads[0].map(p => p[1])) > 70);

const marks = {reveal: 44, below: 92, return: 171, homes: 227, end: 297};
assert.ok(cameraAt(92, marks)[1] - cameraAt(44, marks)[1] > 130);
assert.ok(cameraAt(164, marks)[0] - cameraAt(100, marks)[0] > 60);
assert.ok(cameraAt(171, marks)[1] - cameraAt(227, marks)[1] > 140);
assert.ok(cameraAt(290, marks)[0] - cameraAt(231, marks)[0] > 35);
for (let frame = 0; frame <= marks.end; frame++) {
    const [x, y, zoom] = cameraAt(frame, marks);
    assert.ok(x - 960 / zoom >= 0 && x + 960 / zoom <= 1920);
    assert.ok(y - 540 / zoom >= 0 && y + 540 / zoom <= 1080);
}
installTreatment({width: 1920, height: 1080, getContext: () => ctx}, {
    fps: 24, duration_frames: 298, shots: [{start_frame: 0}, {start_frame: 44}],
    centraliaMotion: marks, centraliaCues: [],
});
labels = [];
window.render(130 / 24);
assert.ok(labels.includes('MINE FIRE'));
labels = [];
window.render(260 / 24);
assert.ok(labels.includes('STYLIZED RECONSTRUCTION') && !labels.includes('MINE FIRE'));
"""
        subprocess.run([proof.node_path(proof.ROOT), '--input-type=module', '--eval', script],
                       cwd=proof.ROOT, check=True)
