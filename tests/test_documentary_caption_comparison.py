"""Check word highlighting and phrase persistence on the comparison clock."""
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'engine'))
import documentary_caption_comparison as comparison


class CaptionComparisonTests(unittest.TestCase):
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
