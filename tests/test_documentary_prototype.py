"""Offline documentary integration. Media and speech calls use fixtures."""
import copy
import math
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'engine'))
import documentary_prototype as doc


@unittest.skipUnless((Path(__file__).resolve().parents[1] / 'stories' / 'documentary').is_dir(),
                     'Historical documentary fixtures are external')
class DocumentaryTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.brief = doc.plan()
        cls.node = doc.node_path(doc.ROOT)

    @staticmethod
    def fake_speech(story, path):
        words = ' '.join(s['text'] for s in story['scenes']).split()
        rows = [[word, .12 + .33 * i, .4 + .33 * i, 'kokoro'] for i, word in enumerate(words)]
        return np.zeros(math.ceil((rows[-1][2] + .3) * doc.SR), dtype=np.float32), rows, {}

    def test_chapter_cache_resume_and_selective_rebuild(self):
        with tempfile.TemporaryDirectory() as directory, patch('render_v72.speech', side_effect=self.fake_speech) as speech:
            model = {'fixture': True}
            first = doc.chapter_clocks(self.brief, doc.Run(directory, self.brief, 'doc-test'), self.node, model)
            self.assertEqual(speech.call_count, 3)
            repeat = doc.chapter_clocks(self.brief, doc.Run(directory, self.brief, 'doc-test'), self.node, model)
            self.assertEqual([row[2] for row in first], [row[2] for row in repeat])
            self.assertEqual(speech.call_count, 3)
            changed = copy.deepcopy(self.brief)
            changed['chapters'][1]['scenes'][0]['scene']['text'] += ' The chain matters.'
            third = doc.chapter_clocks(changed, doc.Run(directory, changed, 'doc-test'), self.node, model)
            self.assertEqual(speech.call_count, 4)
            self.assertEqual([first[0][2], first[2][2]], [third[0][2], third[2][2]])
            self.assertNotEqual(first[1][2], third[1][2])
            master, cues = doc.master_clock((ch, data, cues) for ch, _, _, data, cues, _ in first)
            doc.require_duration(master)
            self.assertEqual(doc.chapter_text(master).splitlines(),
                             ['00:00 Two strikes', '00:51 How Houston got readings back', '01:40 What the strikes changed'])
            self.assertEqual(sum(row[3]['duration_frames'] for row in first), master['duration_frames'])
            self.assertEqual([s['start_frame'] for s in master['shots'][1:]],
                             [s['end_frame'] for s in master['shots'][:-1]])
            self.assertTrue(all(c['t1'] <= n['t0'] for c, n in zip(cues, cues[1:])))
            self.assertAlmostEqual(cues[len(first[0][4])]['t0'],
                                   first[1][4][0]['t0'] + master['chapters'][1]['start_frame'] / doc.FPS)

    def test_prototype_uses_landscape_adapter_and_production_chunk_wrapper(self):
        chapter = self.brief['chapters'][1]
        story = doc.chapter_story(self.brief, chapter)
        data, _ = doc.synthetic_clock(story, self.node)
        data['documentaryVisuals'] = {e['scene']['id']: e['visual'] for e in chapter['scenes']}
        source = doc.ROOT / 'runtime/lemo_style_reference/styles/scifi-toon/demo'
        with tempfile.TemporaryDirectory() as directory:
            film = doc.prepare_landscape_film(source, Path(directory) / 'film', data, story,
                                              size=doc.CANVAS, treatments=doc.TREATMENTS)
            shot = data['shots'][1]
            doc.wrap_chunk(film, shot['start_frame'], shot['end_frame'])
            script = (film / 'main.js').read_text(encoding='utf-8')
            self.assertIn('window.DUR=', script)
            self.assertIn('width:1920px;height:1080px', (film / 'index.html').read_text())
            subprocess.run([self.node, '--input-type=module', '--check'], input=script,
                           encoding='utf-8', check=True)

    def test_mux_tolerates_stillness_warning_and_blocks_invalid_dimensions(self):
        stream = dict(codec_type='video', codec_name='h264', pix_fmt='yuv420p', width=960, height=540,
                      avg_frame_rate='24/1', nb_frames='2880', duration='120')
        audio = dict(codec_type='audio', codec_name='aac', channels=2, sample_rate='48000', duration='120')
        finding = dict(status='fail', severity='warning', code='STILLNESS_REVIEW')
        with (
            patch.object(doc, 'probe', return_value={'streams': [stream, audio]}),
            patch.object(doc, 'command'),
            patch.object(doc, 'scan_gray', return_value=[finding]),
        ):
            args = (Path('output.mp4'), dict(duration=120, duration_frames=2880),
                    dict(shots=[]), (960, 540), dict(av_tolerance_s=.15))
            self.assertEqual(doc.validate_mux(*args), [finding])
            stream['height'] = 960
            with self.assertRaisesRegex(ValueError, 'stream profile'):
                doc.validate_mux(*args)

    def test_missing_story_approval_blocks(self):
        with tempfile.TemporaryDirectory() as directory, patch.object(doc, 'candidate_dir', return_value=Path(directory)):
            with self.assertRaises(FileNotFoundError):
                doc.require_approval(self.brief, 'preview')
