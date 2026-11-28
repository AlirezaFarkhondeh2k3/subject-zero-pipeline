"""Exercise the transferable source and explanation profile without building media."""
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'engine'))
import documentary_centralia_rebuild as rebuild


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
