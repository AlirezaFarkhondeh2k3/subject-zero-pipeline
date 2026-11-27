"""Offline coverage for the proof's frame clock, drawing and mux."""
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'engine'))
import documentary_caption_proof as proof


class DocumentaryCaptionProofTests(unittest.TestCase):
    def test_master_cue_clips_at_both_excerpt_boundaries(self):
        cues = [dict(t0=1, t1=1.75, words=[dict(text='auxiliary', a=1.6)]),
                dict(t0=1.75, t1=2.5, words=[dict(text='end', a=2)])]
        shots = [dict(id='aaron', start_frame=12, end_frame=24)]
        display, selectable = proof.excerpt_cues(cues, 36, 48, 24, shots)
        self.assertEqual([(cue['start_frame'], cue['end_frame']) for cue in display], [(12, 18), (18, 24)])
        self.assertEqual(display[0]['words'][0]['emphasis_frame'], 15)
        self.assertEqual([(cue['t0'], cue['t1']) for cue in selectable], [(0, .25), (.25, .5)])

    def test_treatments_draw_one_caption_layer_with_word_timed_emphasis(self):
        script = """
import assert from 'node:assert/strict';
import {installTreatment} from './engine/documentary_caption_proof.mjs';
let labels = [];
const gradient = {addColorStop() {}};
const ctx = {
    save() {}, restore() {}, fillRect() {}, beginPath() {}, lineTo() {}, moveTo() {}, stroke() {},
    createLinearGradient: () => gradient, createRadialGradient: () => gradient,
    measureText: text => ({width: text.length * 30}),
    fillText(text, x, y) { labels.push({text, x, y, color: this.fillStyle}); }
};
const canvas = {width: 1920, height: 1080, getContext: () => ctx};
let reenactmentDraws = 0;
globalThis.window = {render() { reenactmentDraws++; }};
installTreatment(canvas, {
    fps: 24, duration_frames: 40,
    shots: [{id: 'noise', start_frame: 0, end_frame: 10, action: 0}, {id: 'aaron', start_frame: 10, end_frame: 40}],
    documentaryVisuals: {noise: {kind: 'crt', heading: 'TEST GRAPHICS', label: 'LABEL', after: 'AFTER'}},
    captionProofReenactments: ['aaron'],
    captionProofCues: [{start_frame: 2, end_frame: 20, words: [
        {text: 'A long phrase about attitude control and'}, {text: 'auxiliary', emphasis_frame: 12}
    ]}]
});
window.render(2 / 24);
assert.equal(reenactmentDraws, 0);
assert.equal(labels.filter(x => x.text === 'auxiliary').length, 1);
assert.equal(labels.find(x => x.text === 'auxiliary').color, '#f5f6f3');
labels = [];
window.render(14 / 24);
assert.equal(reenactmentDraws, 1);
assert.equal(labels.filter(x => x.text === 'auxiliary').length, 1);
assert.equal(labels.find(x => x.text === 'auxiliary').color, '#ffd28c');
assert.ok(labels.find(x => x.text === 'auxiliary').y < 1019);
assert.ok(labels.find(x => x.text.startsWith('A long phrase')).y < labels.find(x => x.text === 'auxiliary').y);
labels = [];
window.render(20 / 24);
assert.ok(!labels.some(x => x.text === 'auxiliary'));
"""
        subprocess.run([proof.node_path(proof.ROOT), '--input-type=module', '--eval', script], cwd=proof.ROOT, check=True)

    @unittest.skipUnless(shutil.which('ffmpeg') and shutil.which('ffprobe'), 'FFmpeg tools unavailable')
    def test_mux_preserves_odd_frame_count_and_selectable_cues(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory)
            picture = path / 'picture.mp4'
            source = path / 'audio.m4a'
            proof.command(['ffmpeg', '-v', 'error', '-f', 'lavfi', '-i', 'color=black:s=64x64:r=24',
                           '-frames:v', '13', '-threads', '1', '-c:v', 'libx264', picture], path)
            proof.command(['ffmpeg', '-v', 'error', '-f', 'lavfi', '-i', 'anullsrc=r=48000:cl=stereo',
                           '-t', '1', '-c:a', 'aac', source], path)
            srt = '1\n00:00:00,000 --> 00:00:00,159\nOne\n\n2\n00:00:00,190 --> 00:00:00,517\nTwo\n'
            result, captions = proof.mux(path, picture, source, srt, dict(start_frame=4, end_frame=17, frames=13))
            self.assertTrue(result.is_file())
            self.assertEqual(captions.read_text(encoding='utf8'), srt)
