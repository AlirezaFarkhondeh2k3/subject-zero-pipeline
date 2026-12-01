"""Exercise the transferable source and explanation profile without building media."""
import json
from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'engine'))
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'tools'))
import documentary_centralia_rebuild as rebuild
from prepare_documentary_preview_review import directed_positions


@unittest.skipUnless((Path(__file__).resolve().parents[1] / 'stories' / 'documentary').is_dir(),
                     'Historical documentary fixtures are external')
class DocumentaryFieldPilotTest(unittest.TestCase):
    def setUp(self):
        self.source = rebuild.BRIEF.with_name('flannan_field.json')

    def test_two_independent_topics_share_the_profile(self):
        for name in ('flannan_field.json', 'salton_field.json'):
            with self.subTest(name=name):
                doc = rebuild.load_field_brief(self.source.with_name(name))
                self.assertEqual(len(doc['chapters']), 2)
                self.assertEqual(sum(len(c['scenes']) for c in doc['chapters']), 5)
                self.assertEqual(sum('explanation' in b for c in doc['chapters'] for b in c['scenes']), 1)

    def test_missing_source_fails_before_render(self):
        self.assert_invalid(lambda doc: doc['sources'].pop('inquiry'), 'unsourced field staging')

    def test_diagram_contract_cannot_be_omitted(self):
        self.assert_invalid(lambda doc: doc['chapters'][1]['scenes'][0].pop('explanation'),
                            'requires an explanation')

    def test_prototype_keeps_original_chapter_cache_identity(self):
        pilot = rebuild.load_field_brief(self.source.with_name('flannan_field_r2.json'))
        prototype = rebuild.load_field_brief(self.source.with_name('flannan_prototype.json'))
        self.assertEqual([c['id'] for c in prototype['chapters']],
                         ['arrival', 'slate_record', 'clues', 'watch'])
        for original, position in zip(pilot['chapters'], (0, 2), strict=True):
            self.assertEqual(original, prototype['chapters'][position])
            self.assertEqual(rebuild.chapter_story(pilot, original),
                             rebuild.chapter_story(prototype, prototype['chapters'][position]))

    def test_story_profile_compiles_timed_actions_on_two_topics(self):
        for topic, expected in (('flannan', {'boat', 'rocket', 'lantern'}),
                                ('salton', {'flow', 'dust'})):
            with self.subTest(topic=topic), redirect_stdout(StringIO()):
                doc = rebuild.load_field_brief(self.source.with_name(topic + '_field_story.json'))
                seen = set()
                for chapter in doc['chapters']:
                    story = rebuild.chapter_story(doc, chapter)
                    data, cues = rebuild.synthetic_clock(story, rebuild.node_path(rebuild.ROOT))
                    for beat, shot in zip(chapter['scenes'], data['shots'], strict=True):
                        picture = rebuild.picture_for_shot(beat, shot, data, cues)
                        move = picture['rebuild']['direction'].get('move')
                        if move:
                            seen.add(move['kind'])
                            self.assertEqual(move['start_frame'], picture['rebuild']['marks'][move['cue']])
                            self.assertEqual(move['end_frame'] - move['start_frame'], move['frames'])
                            self.assertGreaterEqual(shot['end_frame'] - move['end_frame'], 12)
                            beat['direction']['move']['frames'] = shot['end_frame'] - move['start_frame']
                            with self.assertRaisesRegex(ValueError, 'twelve visible result frames'):
                                rebuild.picture_for_shot(beat, shot, data, cues)
                self.assertEqual(seen, expected)

    def test_story_direction_rejects_bad_route_and_unstaged_holds(self):
        doc = rebuild.load_field_brief(self.source.with_name('salton_field_story.json'))
        hold, flow = doc['chapters'][0]['scenes']
        hold['direction'].pop('hold')
        with self.assertRaisesRegex(ValueError, 'deliberate hold'):
            rebuild.validate_field_direction(hold)
        flow['direction']['move']['via'] = [[221, 795]]
        with self.assertRaisesRegex(ValueError, 'left to right'):
            rebuild.validate_field_direction(flow)

    def test_review_uses_absolute_clock_and_rejects_motion_outside_shot(self):
        shots = {'shore': dict(start_frame=120, end_frame=240)}
        move = dict(start_frame=154, end_frame=195)
        report = dict(direction=[dict(shot='shore', move=move)])
        self.assertEqual(directed_positions(report, shots)[0]['sample_frames'], [153, 174, 195, 239])
        move['end_frame'] = 230
        with self.assertRaisesRegex(ValueError, 'outside the parent shot'):
            directed_positions(report, shots)

    def assert_invalid(self, mutate, message):
        doc = rebuild.load_field_brief(self.source)
        mutate(doc)
        with TemporaryDirectory() as folder:
            path = Path(folder) / 'brief.json'
            path.write_text(json.dumps(doc), encoding='utf8')
            with self.assertRaisesRegex(ValueError, message):
                rebuild.load_field_brief(path)


if __name__ == '__main__':
    unittest.main()
