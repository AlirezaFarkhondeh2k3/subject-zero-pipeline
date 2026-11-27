"""Offline checks for accepted-proof reuse and native final dispatch."""
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'engine'))
import documentary_cinematic_final as final


class CinematicFinalTests(unittest.TestCase):
    def check_build(self, profile, size):
        revision = final.CinematicRevision.__new__(final.CinematicRevision)
        art = {'toon.js': 'fixture'}
        revision.proof_inputs = {'art': art, 'picture_code': final.picture_code_identity()}
        revision.media = Path('accepted.mp4')
        plan = ({}, {}, 'reviewed script', 555, 1081, [])

        with (
            tempfile.TemporaryDirectory() as directory,
            patch.object(final, 'command') as ffmpeg,
            patch.object(final, 'prepare_landscape_film', return_value=Path(directory)) as prepare,
            patch.object(final, 'wrap_chunk') as wrap,
            patch.object(final, 'render_chunk_command') as render,
            patch.object(final, 'verify_picture') as verify,
        ):
            path = Path(directory)

            class Run:
                @staticmethod
                def get(stage, label, inputs, names, build, validate, retry):
                    build(path)
                    validate(path)
                    return path

            result = revision.replacement(Run(), profile, Path('art'), Path('browser'), 'node', size, {}, art, plan)
            self.assertEqual(result, path / 'picture.mp4')
            verify.assert_called_once_with(result, 526, f'{size[0]}x{size[1]}')
            if profile == 'preview':
                command = ffmpeg.call_args.args[0]
                self.assertIn(revision.media, command)
                self.assertEqual(command[command.index('-c:v') + 1], 'copy')
                prepare.assert_not_called()
                render.assert_not_called()
            else:
                ffmpeg.assert_not_called()
                self.assertEqual(prepare.call_args.kwargs['size'], (1920, 1080))
                wrap.assert_called_once_with(path, 555, 1081)
                self.assertEqual((path / 'main.js').read_text(encoding='utf8'), 'reviewed script')
                command = render.call_args.args[0]
                self.assertEqual(command[command.index('--size') + 1], '1920x1080')
                self.assertEqual(command[command.index('--workers') + 1], '1')

    def test_preview_stream_copies_accepted_picture(self):
        self.check_build('preview', (960, 540))

    def test_final_uses_original_scene_sources_at_native_resolution(self):
        self.check_build('final', (1920, 1080))
