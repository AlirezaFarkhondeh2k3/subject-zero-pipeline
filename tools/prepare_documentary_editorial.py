"""Run pinned YouTube guidance against an exact factual draft and its optional preview."""
import argparse
from pathlib import Path
import re
from statistics import median
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'engine'))
from documentary_prototype import ROOT
from documentary_toon import PROFILE, load_toon_brief
from v4_cache import read
from v74_media import canonical, file_entry
from v76_production import immutable, verified
from yt_skill_router import Checkout, route


def spoken_review(doc):
    lengths, longer = [], []
    for chapter in doc['chapters']:
        for beat in chapter['scenes']:
            scene = beat['scene']
            for sentence in re.split(r'(?<=[.?!])\s+', scene['text']):
                words = len(sentence.split())
                lengths.append(words)
                if words > 24:
                    longer.append(dict(shot=scene['id'], words=words, sentence=sentence))
    return dict(words=sum(lengths), median_sentence_words=median(lengths), longest_sentence_words=max(lengths),
                sentences_for_review=longer)


def prepare(brief, editorial, review=None):
    doc = load_toon_brief(brief)
    settings = read(editorial)
    settings.update(settings.get('editions', {}).get(doc['id'], {}))
    reference = file_entry(brief, ROOT)
    selection = settings['release_brief']
    if (selection['title'] != doc['title'] or not any(
            (entry['title'], entry.get('thumbnail_text')) == (selection['title'], selection['thumbnail_text'])
            for entry in settings['title_pairs'])):
        raise ValueError('Review the exact title and cover pairing for this factual brief')
    sources = {'brief': reference, 'editorial': file_entry(editorial, ROOT),
               'recipe': file_entry(Path(__file__).resolve(), ROOT)}
    routes = {'topic-research': ('source_notes',), 'creative-story': ('hooks', 'retention_plan'),
              'release': ('title_pairs', 'release_brief'), 'analytics': ('comments',)}
    text = None
    if review:
        rendered = read(review)
        if rendered.get('style') != PROFILE or rendered['brief'] != reference:
            raise ValueError('Editorial playback evidence must match the exact factual brief')
        verified(ROOT, rendered['media'])
        sources['review'] = file_entry(review, ROOT)
        text = verified(ROOT, rendered['srt'])
        routes['long-form' if doc['format'] == 'documentary' else 'production-qc'] = ('transcript',)
        if doc['format'] == 'documentary':
            verdicts = [beat['scene']['id'] for c in doc['chapters'] for beat in c['scenes']]
            if verdicts == [shot['id'] for shot in rendered['clock']['shots']]:
                routes['shorts-extraction'] = ('parent_transcript',)
    out = ROOT / 'output/documentary_editorial' / doc['id'] / canonical(sources)
    inputs = {'hooks': doc['hooks'], **settings}
    checkout = Checkout(ROOT / 'tools/youtube-agent-skill')
    binding = {'brief_sha256': reference['sha256']}
    results = []
    for stage, roles in routes.items():
        evidence = {}
        for role in roles:
            from_preview = role in ('transcript', 'parent_transcript')
            path = text if from_preview else out / (role + '.json')
            if not from_preview:
                immutable(path, inputs[role])
            evidence[role] = path
        result = route(ROOT, checkout, stage, evidence, binding=binding)
        if any(row['state'] == 'blocked_input' for row in result['report']['results']):
            raise ValueError(f"{stage}: a pinned skill rejected the supplied evidence")
        results.append(file_entry(Path(result['path']), ROOT))
    receipt = out / 'editorial.json'
    immutable(receipt, dict(schema=1, **sources, routes=results, spoken_review=spoken_review(doc)))
    print('EDITORIAL:', receipt)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('brief', type=Path)
    parser.add_argument('editorial', type=Path)
    parser.add_argument('--review', type=Path)
    args = parser.parse_args()
    try:
        prepare(args.brief.resolve(), args.editorial.resolve(), args.review.resolve() if args.review else None)
    except (KeyError, OSError, ValueError, RuntimeError) as error:
        print(f'Editorial preparation stopped: {error}', file=sys.stderr)
        sys.exit(1)
