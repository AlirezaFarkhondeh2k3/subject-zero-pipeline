"""Offline landscape preparation and shared cue checks, with no browser or media."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'engine'))
from landscape_comparison import (
    ROOT, STYLES, TREATMENTS, comparison_timeline, describe,
    landscape_script, prepare_landscape_film,
)
from v74_picture import film_js


class LandscapeComparisonTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.story, cls.data, cls.cues, cls.trace, cls.node = comparison_timeline()

    @unittest.skipUnless((ROOT / 'runtime/lemo_style_reference/styles/scifi-toon/demo/toon.js').is_file(),
                         'External Lemo runtime required')
    def test_native_landscape_package(self):
        source = ROOT / 'runtime/lemo_style_reference/styles/scifi-toon/demo'
        with tempfile.TemporaryDirectory() as directory:
            film = prepare_landscape_film(source, Path(directory) / 'film', self.data, self.story)
            html = (film / 'index.html').read_text(encoding='utf-8')
            self.assertIn('<canvas width="1920" height="1080" style="width:960px;height:540px">', html)
            for asset in ('toon.js', 'chars.js', 'v74_pose.mjs', 'treatments.mjs'):
                self.assertTrue((film / asset).is_file(), asset)
            js = (film / 'main.js').read_text(encoding='utf-8')
            self.assertIn('translate(canvas.width/2+c.shakeX,canvas.height/2+c.shakeY)', js)
            self.assertEqual(js.count('g.fillRect(0,0,canvas.width,canvas.height)'), 3)
            subprocess.run([self.node, '--input-type=module', '--check'], input=js, encoding='utf-8', check=True)

    def test_changed_production_anchor_is_rejected(self):
        js = film_js(self.data, [], self.story)
        with self.assertRaisesRegex(ValueError, 'Landscape adapter expected'):
            landscape_script(js.replace('translate(540+c.shakeX,910+c.shakeY)', 'translate(1,1)'))

    def test_treatments_use_common_frame_and_cues(self):
        report = describe(self.data, self.cues, self.trace)
        self.assertEqual(report['timing_source'], 'synthetic')
        self.assertEqual(report['frames'], 259)
        self.assertEqual([s['start_frame'] for s in report['shots']], [0, 123])
        # Run treatment logic only. The context records text and never draws pixels.
        program = """
            import assert from 'node:assert/strict';
            import fs from 'node:fs';
            const {module, data, styles} = JSON.parse(fs.readFileSync(0, 'utf8'));
            const {installTreatment} = await import(module);
            const ctx = new Proxy({}, {get: (_, key) =>
                key === 'fillText' ? (text) => labels.push(text) : () => {} });
            const canvas = {width:1920, height:1080, getContext:() => ctx};
            const frames = [20, 21, 123, 226, 227, 258];
            let labels;
            for (const style of styles) {
                globalThis.window = {location:{search:'?treatment=' + style},
                                     render:t => labels.push(['production', t])};
                installTreatment(canvas, data);
                for (const frame of frames) {
                    labels = [];
                    window.render(frame / data.fps);
                    assert(labels.includes('FICTIONAL STUDY / FRAME ' + String(frame).padStart(3, '0')));
                    if (style === 'scifi-toon') assert.deepEqual(labels[0], ['production', frame / data.fps]);
                    else {
                        const clue = style === 'visual-investigation' ? '02' : 'CREW: 2';
                        assert.equal(labels.includes(clue), frame >= 21);
                        assert.equal(labels.includes('COUNT UNCHANGED'), frame >= 227);
                    }
                }
            }
        """
        payload = json.dumps(dict(module=TREATMENTS.as_uri(), data=self.data, styles=STYLES))
        subprocess.run([self.node, '--input-type=module', '-e', program], input=payload,
                       encoding='utf-8', check=True)
