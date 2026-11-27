"""Regression tests with stubbed media commands and temporary stage caches."""
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from test_v74_contract import example
from v4_cache import Asset, read, save
from v74_contract import ContractError
import v75_mux
import v75_runner
from v75_qc import POLICY_PATH


class DurationGate(unittest.TestCase):
    def test_rejects_cached_timing_before_mix_and_picture(self):
        for profile, frames in [('preview', 703), ('final', 1441)]:
            with self.subTest(profile=profile), tempfile.TemporaryDirectory() as tmp:
                root = Path(tmp)
                save(root / 'timeline.json', {'duration_frames': frames})
                for name in ('cues', 'trace', 'stats'):
                    save(root / f'{name}.json', {})
                with (patch.object(v75_runner, 'require_owned_worker'),
                      patch.object(v75_runner, 'preflight', return_value=(None, None, None)),
                      patch.object(v75_runner, 'runtime_identity', return_value={}),
                      patch.object(v75_runner, 'voice_identity', return_value={}),
                      patch.object(v75_runner, 'hashes', return_value={}),
                      patch.object(v75_runner, 'signatures', return_value={}),
                      patch.object(v75_runner, 'command'),
                      patch.object(v75_runner.Run, 'get', side_effect=[root, root]) as get):
                    with self.assertRaisesRegex(ContractError, f'{frames} frames'):
                        v75_runner.worker(example(), root, profile)
                self.assertEqual([call.args[0] for call in get.call_args_list], ['voice', 'timeline'])

    def test_inclusive_frame_limits(self):
        for frames, accepted in [(719, False), (720, True), (854, True), (1440, True), (1441, False)]:
            with self.subTest(frames=frames):
                self.assertEqual(v75_runner.shorts_duration_ok(frames), accepted)


class NormalizationRetry(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.run = v75_runner.Run(self.root, example(), 'preview')
        self.mix = self.root / 'mix.wav'
        self.picture = self.root / 'picture.mp4'
        self.policy = read(POLICY_PATH)
        self.names = ('preview.mp4', 'loudness.json', 'normalization.json')
        self.inputs = {'code': v75_runner.signatures(v75_runner.MUX_SOURCES)}
        self.encodes = []
        self.targets = []

    def mux(self, decoded_peaks):
        peaks = iter(decoded_peaks)

        def measure(path, true_peak=None):
            if path == self.mix:
                self.targets.append(true_peak)
                return dict(input_i='-18.0', input_tp='-3.0', input_lra='2.0',
                            input_thresh='-28.0', target_offset=str(true_peak / 10))
            return dict(input_i='-14.29', input_tp=next(peaks))

        def command(cmd, cwd):
            self.encodes.append(cmd)
            cmd[-1].write_text(f'encode {len(self.encodes)}')

        with (patch.object(v75_mux, 'command', side_effect=command),
              patch.object(v75_mux, 'measure', side_effect=measure)):
            return self.run.get('mux', 'mux', self.inputs, self.names,
                                lambda p: v75_mux.encode_mux(p, self.names[0], self.picture,
                                                             self.mix, self.policy))

    def test_retries_once_using_matching_measurement_and_stream_copy(self):
        folder = self.mux(['-0.92', '-1.35'])
        self.assertEqual(self.targets, [-1.5, -2.0])
        for target, cmd in zip(self.targets, self.encodes):
            self.assertEqual(cmd[cmd.index('-c:v') + 1], 'copy')
            self.assertEqual([cmd[i + 1] for i, arg in enumerate(cmd) if arg == '-i'],
                             [self.picture, self.mix])
            normalization = cmd[cmd.index('-af') + 1]
            self.assertIn(f'TP={target}:', normalization)
            self.assertIn(f'offset={target / 10}:', normalization)
        self.assertEqual(read(folder / 'loudness.json')['input_tp'], '-1.35')
        self.assertEqual(self.mux([]), folder)
        self.assertEqual(len(self.encodes), 2)

    def test_exhaustion_leaves_no_ready_pointer(self):
        with self.assertRaisesRegex(v75_mux.LoudnessError, 'after 2 attempts'):
            self.mux(['-0.92', '-0.99'])
        self.assertEqual(len(self.encodes), 2)
        asset = Asset(self.run.base / 'assets', 'mux',
                      {'recipe': v75_runner.RECIPE, **self.inputs}, self.names)
        self.assertEqual(v75_runner.inspect_asset(asset)[0], 'missing')
        self.assertEqual(self.run.j['failure']['stage'], 'mux')
        self.assertEqual(self.run.j['stages']['mux']['status'], 'failed')

    def test_new_mux_identity_preserves_other_stages_and_historical_bytes(self):
        def build(p):
            (p / 'media').write_text('historical bytes')

        old_code = dict(v75_runner.picture_code_identity())
        old_code['v75_runner.py'] = 'a4f7312f61da12719fff99dd88a597a145ce8629e460c453a31508b5030239e0'
        picture = self.run.get('picture', 'picture:a', {'code': old_code}, ('media',), build)
        old_mux = self.run.get('mux', 'mux', {'code': {'render_v72.py': 'old'}}, ('media',), build)
        current = self.mux(['-1.3'])
        self.assertEqual(len(self.encodes), 1)
        self.assertNotEqual(current, old_mux)
        self.assertEqual((old_mux / 'media').read_text(), 'historical bytes')
        self.assertEqual(self.run.get('picture', 'picture:a', {'code': v75_runner.picture_code_identity()},
                                     ('media',), lambda p: self.fail('picture rebuilt')), picture)
        (current / 'normalization.json').write_text('tampered')
        rebuilt = self.mux(['-1.3'])
        self.assertNotEqual(rebuilt, current)
        changed_policy = {**self.inputs['code'], POLICY_PATH.name: 'changed'}
        self.inputs = {'code': changed_policy}
        self.assertNotEqual(self.mux(['-1.3']), rebuilt)
