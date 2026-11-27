"""Check word highlighting and phrase persistence on the comparison clock."""
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'engine'))
import documentary_caption_comparison as comparison


class CaptionComparisonTests(unittest.TestCase):
    def test_ass_boundaries_are_on_or_before_the_target_picture_frame(self):
        self.assertEqual(comparison.timestamp(2), '0:00:00.08')
        self.assertEqual(comparison.timestamp(4), '0:00:00.16')

    def test_current_word_changes_color_only_during_its_interval(self):
        cues = [dict(t0=36, t1=38, words=[dict(text='Turn', a=36.25, b=36.75, native=True),
                                          dict(text='again.', a=37, b=37.25, native=True)])]
        events = [row for row in comparison.ass_track(cues, True).splitlines() if row.startswith('Dialogue:')]
        self.assertEqual([row.split(',,')[-1] for row in events], [
            'Turn again.', r'{\c&H00E5FF&}Turn{\c} again.', 'Turn again.',
            r'Turn {\c&H00E5FF&}again.{\c}', 'Turn again.',
        ])

    def test_selective_track_holds_only_the_chosen_word(self):
        cues = [dict(t0=36, t1=38, words=[dict(text='Turn', a=36.25, b=36.75, native=True),
                                          dict(text='again.', a=37, b=37.25, native=True)])]
        events = [row for row in comparison.ass_track(cues, False).splitlines() if row.startswith('Dialogue:')]
        self.assertEqual(len(events), 2)
        self.assertIn('0:00:01.00,0:00:02.00', events[1])
        self.assertTrue(events[1].endswith(r'Turn {\c&H8CD2FF&}again.{\c}'))

    @unittest.skipUnless(shutil.which('ffmpeg') and shutil.which('ffprobe'), 'FFmpeg tools unavailable')
    def test_mp4_pixels_show_yellow_moving_between_words_without_a_subtitle_track(self):
        cues = [dict(t0=0, t1=.5, words=[dict(text='EARLY', a=0, b=.25, native=True),
                                        dict(text='LATE', a=.25, b=.5, native=True)])]
        with tempfile.TemporaryDirectory() as folder, patch.multiple(comparison, START=0, END=12):
            path = Path(folder)
            source = path / 'source.mp4'
            comparison.command(['ffmpeg', '-v', 'error', '-f', 'lavfi', '-i', 'color=black:s=960x540:r=24',
                                '-f', 'lavfi', '-i', 'anullsrc=r=48000:cl=stereo', '-t', '0.5',
                                '-c:v', 'libx264', '-threads:v', '1', '-c:a', 'aac', source], path)
            output = comparison.build_burned_preview(path, source, comparison.ass_track(cues, True))
            positions = []
            for when in ('0.09', '0.34'):
                pixels = subprocess.check_output(['ffmpeg', '-v', 'error', '-threads', '1', '-ss', when,
                                                  '-i', str(output), '-vf', 'crop=960:85:0:455', '-frames:v', '1',
                                                  '-an', '-threads:v', '1', '-f', 'rawvideo', '-pix_fmt', 'rgb24', '-'])
                yellow = [i // 3 % 960 for i in range(0, len(pixels), 3)
                          if pixels[i] > 195 and pixels[i + 1] > 155 and pixels[i + 2] < 130]
                self.assertGreater(len(yellow), 20)
                positions.append(sum(yellow) / len(yellow))
            self.assertGreater(positions[1] - positions[0], 45)
