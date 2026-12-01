"""Exercise the explanation contract and both painters without creating media."""
from contextlib import redirect_stdout
from copy import deepcopy
from io import StringIO
import json
from pathlib import Path
import subprocess
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'engine'))
import documentary_centralia_host as centralia
import documentary_gemini_preview as gemini
from documentary_explanation import explanation_clock, validate_explanation


@unittest.skipUnless((Path(__file__).resolve().parents[1] / 'stories' / 'documentary').is_dir(),
                     'Historical documentary fixtures are external')
class DocumentaryExplanationTests(unittest.TestCase):
    def test_rejects_unsourced_repeated_and_misordered_cues(self):
        doc, _ = centralia.inputs(centralia.OPENING_SLICE)
        plan = centralia.opening_explanation(doc)
        beat = next(beat for beat in doc['chapters'][0]['scenes'] if beat['scene']['id'] == 'window')
        for field, change, message in (
            ('source', 'unknown', 'source'),
            ('action', 'the', 'uniquely'),
            ('action', 'street', 'order'),
            ('action', '', 'spoken cue'),
        ):
            with self.subTest(field=field, change=change):
                candidate = deepcopy(plan)
                if field == 'source':
                    candidate[field] = change
                else:
                    candidate['steps'][field]['cue'] = change
                with self.assertRaisesRegex(ValueError, message):
                    validate_explanation(candidate, beat['scene'], beat['sources'])

    def test_rejects_interpolated_word_and_short_result_hold(self):
        doc, story = centralia.inputs(centralia.OPENING_SLICE)
        plan = centralia.opening_explanation(doc)
        with redirect_stdout(StringIO()):
            data, _ = centralia.synthetic_clock(story, centralia.node_path(centralia.ROOT))
        shot = next(shot for shot in data['shots'] if shot['id'] == plan['shot'])
        index = next(i for i, row in enumerate(shot['word_rows']) if row[0].lower() == 'house')
        original = shot['word_rows'][index]
        shot['word_rows'][index] = (*original[:3], 'interpolated')
        with self.assertRaisesRegex(ValueError, 'native word onset'):
            explanation_clock(plan, data)
        shot['word_rows'][index] = original
        close = explanation_clock(plan, data)['exit']
        shot['word_rows'][index] = (original[0], (close - 2) / data['fps'], *original[2:])
        with self.assertRaisesRegex(ValueError, 'result hold'):
            explanation_clock(plan, data)

    def test_both_painters_depict_the_compiled_steps_with_exact_seeking(self):
        node = centralia.node_path(centralia.ROOT)
        centralia_doc, centralia_story = centralia.inputs(centralia.OPENING_SLICE)
        gemini_doc, labels = gemini.load_plan()
        gemini_doc, gemini_plan = gemini.explanation_pilot(gemini_doc)
        block = gemini_doc['chapters'][0]
        gemini_story = gemini.chapter_story(gemini_doc, block)
        with redirect_stdout(StringIO()):
            data, cues = centralia.synthetic_clock(centralia_story, node)
            c = centralia.opening_picture(centralia_doc, data, cues)
            c['explanation'] = explanation_clock(centralia.opening_explanation(centralia_doc), data)
            data, cues = gemini.synthetic_clock(gemini_story, node)
            g = gemini.picture_clock(block, data, cues, gemini.compile_pose(data, node), labels)
            g['explanation'] = explanation_clock(gemini_plan, data)

        subprocess.run([node, '--input-type=module', '--eval', """
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {installTreatment as centralia} from './engine/documentary_centralia_explanation.mjs';
import {installTreatment as gemini} from './engine/documentary_gemini_explanation.mjs';
const data = JSON.parse(readFileSync(0, 'utf8'));
const blank = () => {};
let labels = [], points = [], angles = [], created = 0;
const context = () => ({
    ...Object.fromEntries(['save', 'restore', 'fillRect', 'beginPath', 'closePath',
        'moveTo', 'fill', 'stroke', 'clip', 'rect', 'translate', 'scale', 'ellipse',
        'quadraticCurveTo', 'arc', 'drawImage', 'setLineDash'].map(key => [key, blank])),
    createLinearGradient: () => ({addColorStop: blank}),
    createRadialGradient: () => ({addColorStop: blank}),
    fillText: text => labels.push(text),
    measureText: text => ({width: text.length * 26}),
    lineTo: (x, y) => points.push([x, y]),
    rotate: angle => angles.push(angle),
});
globalThis.document = {createElement() {
    created++;
    return {getContext: context};
}};
const canvas = {width: 1920, height: 1080, getContext: context};
function draw(frame, fps) {
    labels = []; points = []; angles = [];
    window.render(frame / fps);
}
globalThis.window = {render: blank};
centralia(canvas, data.c, blank);
const c = data.c.explanation;
for (let frame = 0; frame < data.c.duration_frames; frame++) {
    draw(frame, data.c.fps);
    assert.equal(labels.includes('Illustrative gas path'), frame >= c.reveal && frame < c.exit);
    assert.equal(labels.includes('Cracks in the rock'), frame >= c.action && frame < c.exit);
    assert.equal(points.some(([x, y]) => x === 1058 && y === 484), frame >= c.result && frame < c.exit);
}
draw(c.reveal - 1, data.c.fps);
assert.ok(!labels.includes('Basement'));
const cached = created;
draw(c.result, data.c.fps);
assert.ok(labels.includes('Basement') && points.some(([x, y]) => x === 1058 && y === 484));
assert.equal(created, cached);
globalThis.window = {render: blank};
gemini(canvas, data.g);
const g = data.g.explanation, start = data.g.shots[1].start_frame;
for (let frame = 0; frame < data.g.duration_frames; frame++) {
    draw(frame, data.g.fps);
    assert.equal(labels.includes('SCHEMATIC END VIEW'), frame >= start && frame < g.exit);
    assert.equal(labels.includes('Exhaust stays on'), frame >= g.action && frame < g.exit);
    assert.equal(labels.includes('Capsule keeps turning'), frame >= g.result && frame < g.exit);
}
draw(g.result, data.g.fps);
const result = angles.at(-1);
draw(g.exit - 1, data.g.fps);
assert.ok(angles.at(-1) > result);
draw(g.action - 1, data.g.fps);
assert.equal(angles.at(-1), 0);
draw(g.result, data.g.fps);
assert.equal(angles.at(-1), result);
"""], input=json.dumps(dict(c=c, g=g)), encoding='utf8', cwd=centralia.ROOT, check=True)
