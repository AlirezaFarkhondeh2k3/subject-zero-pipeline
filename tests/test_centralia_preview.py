"""Check Centralia's picture dispatch with a mock canvas and synthetic timing."""
from contextlib import redirect_stdout
from io import StringIO
import json
from pathlib import Path
import subprocess
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'engine'))
import documentary_centralia_preview as preview
from documentary_prototype import synthetic_clock


@unittest.skipUnless((Path(__file__).resolve().parents[1] / 'stories' / 'documentary').is_dir(),
                     'Historical documentary fixtures are external')
class CentraliaPreviewTests(unittest.TestCase):
    def test_all_shot_treatments_draw_and_have_one_caption_focus_per_shot(self):
        _, doc = preview.load_story()
        node = preview.node_path(preview.ROOT)
        pictures = []
        with redirect_stdout(StringIO()):
            for block in doc['chapters']:
                story = preview.chapter_story(doc, block)
                data, cues = synthetic_clock(story, node)
                picture = preview.picture_timeline(block, data, cues)
                highlights = [w for c in picture['centraliaCues'] for w in c['words'] if 'emphasis_frame' in w]
                self.assertEqual(len(highlights), len(data['shots']))
                pictures.append(picture)
        script = """
import assert from 'node:assert/strict';
import fs from 'node:fs';
import {installTreatment} from './engine/documentary_centralia_preview.mjs';
const blank = () => {};
const gradient = {addColorStop: blank};
let depth = 0;
const ctx = Object.assign(Object.fromEntries(['closePath', 'fill', 'fillRect', 'strokeRect', 'translate',
    'scale', 'beginPath', 'moveTo', 'lineTo', 'stroke', 'arc', 'setLineDash'].map(name => [name, blank])), {
    save() {depth++}, restore() {depth--}, createLinearGradient: () => gradient, createRadialGradient: () => gradient,
    fillText: blank, measureText: text => ({width: text.length * 28}),
});
globalThis.window = {};
const canvas = {width: 1920, height: 1080, getContext: () => ctx};
const pictures = JSON.parse(fs.readFileSync(0, 'utf8'));
for (const picture of pictures) {
    installTreatment(canvas, picture);
    for (const shot of picture.shots) {
        for (const fraction of [0, .25, .5, .75, 1]) {
            const frame = shot.start_frame + Math.round((shot.end_frame - shot.start_frame - 1) * fraction);
            window.render(frame / picture.fps);
            assert.equal(depth, 0, shot.id);
        }
    }
}
"""
        subprocess.run([node, '--input-type=module', '--eval', script], cwd=preview.ROOT,
                       input=json.dumps(pictures), encoding='utf8', check=True)
