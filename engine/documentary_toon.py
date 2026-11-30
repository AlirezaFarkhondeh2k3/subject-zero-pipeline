"""Validate the shared Subject Zero style and factual shot directions for both formats."""
from pathlib import Path
from urllib.parse import urlsplit

from documentary_explanation import validate_explanation
from documentary_prototype import chapter_story
from v4_cache import read
from v74_contract import validate


PROFILE = 'scifi-toon-v1'
TREATMENT = Path(__file__).with_suffix('.mjs')
FORMATS = {'documentary': (420, 720), 'short': (30, 60)}
SETS = {'street', 'archive', 'court', 'desk', 'terrain'}
ERAS = {'gaslight', 'early', 'postwar', 'modern'}
FEATURES = {'clinic', 'terrace', 'rail', 'car', 'shop', 'apartment', 'campus', 'fair', 'community'}
EVIDENCE = {'letter', 'tickets', 'camera', 'receipt', 'file'}
TERRAIN = {'reservoir', 'spill', 'slope', 'gorge'}


def load_toon_brief(path):
    doc = read(path)
    if doc.get('profile') != PROFILE or doc.get('format') not in FORMATS:
        raise ValueError('New factual media requires the shared Sci-Fi Toon profile and a supported format')
    if 'edition' in doc and (doc['format'] != 'documentary' or doc['edition'] != 'pilot'):
        raise ValueError('A shorter pilot edition is available only for documentaries')
    sources = doc['sources']
    if (not isinstance(sources, dict) or not sources or any(
            urlsplit(source['url']).scheme != 'https' or not urlsplit(source['url']).netloc
            or not source['section'].strip() for source in sources.values())):
        raise ValueError('The documentary needs specific HTTPS source references')
    chapters = doc['chapters']
    portrait = doc['format'] == 'short'
    if not chapters or (portrait and len(chapters) != 1) or len({c['id'] for c in chapters}) != len(chapters):
        raise ValueError('Expected distinct chapters and one chapter for a Short')
    parents = [chapter['parent'] for chapter in chapters]
    if len(list(dict.fromkeys(parents))) != sum(a != b for a, b in zip([None, *parents], parents)):
        raise ValueError('A chapter’s narration blocks must be contiguous')
    hooks = doc['hooks']
    hook = doc['selected_hook']
    if (len(hooks) != 5 or len(set(hooks)) != 5 or hook not in hooks
            or not chapters[0]['scenes'][0]['scene']['text'].startswith(hook)):
        raise ValueError('Select one of five hooks and use it verbatim at the start')
    if portrait:
        parent = doc['parent']
        if not parent['id'] or not parent['shots'] or len(set(parent['shots'])) != len(parent['shots']):
            raise ValueError('A promotional Short needs distinct named parent shots')
    seen = set()
    for chapter in chapters:
        if not chapter['question'].strip() or not chapter['answer'].strip():
            raise ValueError('Every chapter must answer a clear question')
        validate(chapter_story(doc, chapter))
        if not any(beat['scene'].get('events') for beat in chapter['scenes']):
            raise ValueError(f"{chapter['id']}: give the host a planned action")
        if not any('explanation' in beat for beat in chapter['scenes']):
            raise ValueError(f"{chapter['id']}: stage a cue-driven piece of evidence")
        for beat in chapter['scenes']:
            scene, art = beat['scene'], beat['toon']
            ident = scene['id']
            if (ident in seen or not beat['picture'].strip() or not beat['sources']
                    or not set(beat['sources']) <= sources.keys()):
                raise ValueError(f'{ident}: expected one sourced and directed shot')
            seen.add(ident)
            layout = beat['layout']
            if (layout not in SETS or art['era'] not in ERAS or not art['subject'].strip()
                    or len(art['subject']) > 30 or len(art['detail']) > 24):
                raise ValueError(f'{ident}: unsupported set, era or on-screen evidence')
            if ((layout == 'terrain' and art.get('feature') not in TERRAIN)
                    or ('feature' in art and layout != 'terrain'
                        and (layout != 'street' or art['feature'] not in FEATURES))
                    or ('object' in art and (layout != 'desk' or art['object'] not in EVIDENCE))):
                raise ValueError(f'{ident}: unsupported feature or evidence object in this set')
            plan = beat.get('explanation')
            if (layout == 'desk' and plan is None) or (plan is not None and layout not in {'desk', 'terrain'}):
                raise ValueError(f'{ident}: stage causal evidence in a desk or terrain insert')
            if plan:
                validate_explanation(plan, scene, beat['sources'])
                if scene['actors'] or 'exit' in plan['steps']:
                    raise ValueError(f'{ident}: keep the evidence insert clear through its result hold')
    return doc
