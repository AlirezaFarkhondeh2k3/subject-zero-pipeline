"""Exercise the environment painter's state changes without generating media."""
from contextlib import redirect_stdout
from io import StringIO
import json
from pathlib import Path
import subprocess
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'engine'))
import documentary_centralia_host as host


@unittest.skipUnless((Path(__file__).resolve().parents[1] / 'stories' / 'documentary').is_dir(),
                     'Historical documentary fixtures are external')
class CentraliaHostArtTests(unittest.TestCase):
    def test_plates_are_reused_and_switch_on_the_existing_clock(self):
        self.check_frames(host.BRIEF)

    def test_opening_slice_stages_the_editorial_draft_and_word_cues(self):
        self.check_frames(host.OPENING_SLICE)

    def check_frames(self, brief):
        doc, story = host.inputs(brief)
        opening = brief == host.OPENING_SLICE
        if opening:
            draft = brief.with_name('centralia_full_story.md').read_text(encoding='utf8')
            chapter = draft.split('### Narration\n\n', 1)[1].split('\n\n### Picture and evidence', 1)[0]
            self.assertEqual(' '.join(chapter.split()), ' '.join(s['text'] for s in story['scenes']))
        node = host.node_path(host.ROOT)
        with redirect_stdout(StringIO()):
            data, cues = host.synthetic_clock(story, node)
        picture = host.opening_picture(doc, data, cues) if opening else host.picture_timeline(data, cues)
        subprocess.run([node, '--input-type=module', '--eval', """
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {installTreatment} from './engine/documentary_centralia_art.mjs';

const data = JSON.parse(readFileSync(0, 'utf8'));
const noop = () => {};
let created = 0, plate, actorFrame;
const labels = new Set();
const context = () => ({
    ...Object.fromEntries(['save', 'restore', 'translate', 'scale', 'beginPath', 'moveTo',
        'lineTo', 'closePath', 'stroke', 'fill', 'fillRect', 'ellipse', 'arc',
        'quadraticCurveTo', 'rect', 'clip'].map(name => [name, noop])),
    createLinearGradient: () => ({addColorStop: noop}),
    createRadialGradient: () => ({addColorStop: noop}),
    fillText(text) { labels.add(text); },
    measureText: text => ({width: text.length * 26}),
    drawImage(source) { plate = source.id; },
});
globalThis.document = {createElement(tag) {
    assert.equal(tag, 'canvas');
    return {id: ++created, getContext: context};
}};
globalThis.window = {};
const ids = [];
const marks = data.hostMarks;
const opening = Boolean(marks.window);
installTreatment({width: 1920, height: 1080, getContext: context}, data, (frame, drawShadow) => {
    actorFrame = frame;
    drawShadow(600, 800, 1, 1);
});
for (let frame = 0; frame < data.duration_frames; frame++) {
    labels.clear();
    window.render(frame / data.fps);
    assert.equal(actorFrame, frame);
    if (opening) {
        assert.equal(labels.has('May 1962'), frame >= marks.pit.May);
        assert.equal(labels.has('Centralia, Pennsylvania'),
            frame >= marks.street.Centralia && frame < data.shots[2].end_frame);
    }
    ids.push(plate);
}
const cuts = opening ? [marks.window.street] : [marks.work.clay, marks.lot.down];
const expectedPlates = opening ? 8 : 9;
assert.equal(created, expectedPlates);
const changed = ids.flatMap((id, frame) => frame && ids[frame - 1] !== id ? [frame] : []);
assert.deepEqual(changed, [...data.shots.slice(1).map(shot => shot.start_frame), ...cuts].sort((a, b) => a - b));
const lastCut = cuts.at(-1);
// The next shot can evict an older plate. Seeking back must still select
// the same set states, and repeated seeks within the cut must reuse them.
window.render((lastCut - 1) / data.fps);
const before = plate;
window.render(lastCut / data.fps);
const after = plate;
const afterSeek = created;
assert.notEqual(before, after);
window.render((lastCut - 1) / data.fps);
assert.equal(plate, before);
window.render(lastCut / data.fps);
assert.equal(plate, after);
assert.equal(created, afterSeek);
if (!opening) assert.equal(created, expectedPlates);
"""], input=json.dumps(picture), encoding='utf8', cwd=host.ROOT, check=True)
