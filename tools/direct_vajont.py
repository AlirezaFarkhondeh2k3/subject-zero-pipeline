"""Apply the Vajont pilot's shot direction to the exact accepted Work narration."""
import argparse
from collections import Counter
import json
from pathlib import Path
import re

from creative_pilot import ROOT
from prepare_work_release import accepted, bind_creative, spoken
from v74_contract import norm
from v4_cache import read
from yt_local_package import build_thumbnail


# Each row sets the camera subject and the three native explanation cues, when used.
PARENT = [
    ('Water at the crest', 'LONGARONE · 1963', [
        'spill', 'gorge', 'spill', 'reservoir', ('reservoir', 'rock', 'see', 'water'), 'reservoir']),
    ('Between the reservoir and the town', 'VAJONT RESERVOIR', [
        'reservoir', 'gorge', 'slope', ('reservoir', 'crossing', 'before', 'afterward'), 'reservoir']),
    ('Movement before the slide', 'MOUNT TOC', [
        'slope', ('slope', 'compare', 'later', 'difference'), 'slope', 'reservoir', 'slope', 'reservoir']),
    ('How the water crossed the wall', 'THE STANDING DAM', [
        'reservoir', ('reservoir', 'slides', 'displaced', 'passes'), 'reservoir', 'gorge',
        'spill', ('reservoir', 'rest', 'path', 'different'), 'spill']),
    ('Down the gorge', 'LONGARONE · PIAVE VALLEY', [
        'gorge', 'gorge', ('gorge', 'between', 'stands', 'worked'), 'reservoir', 'gorge']),
    ('The whole landscape', 'SLOPE · WATER · WALL', [
        'spill', 'reservoir', ('reservoir', 'movement', 'displaced', 'passed'), 'spill']),
]
PORTRAIT = [
    ('Water over the standing dam', 'VAJONT · 1963', [
        'spill', ('reservoir', 'entered', 'displaced', 'crossed'), 'spill']),
    ('The movement before the disaster', 'MOUNT TOC · VAJONT', [
        'slope', 'spill', ('slope', 'positions', 'simplified', 'moving'), 'slope']),
]
PICTURE = {
    'spill': 'Show the connected surge crossing above the fixed concrete crest.',
    'reservoir': 'Orient from the slope to the basin and the standing wall.',
    'slope': 'Keep the slope footprint legible above the reservoir.',
    'gorge': 'Show the route toward the valley and the off-axis settlement.',
}
EXPLAIN = {
    'reservoir': ('Hold the low water line and fixed concrete crest.',
                  'Move the rock into the reservoir.',
                  'Show the rock pushing a local surge out of the basin.',
                  'Carry water above the crest and keep the rock and wall visible.'),
    'slope': ('Hold the original slope footprint.',
              'Trace the earlier position.',
              'Offset a second outline downslope.',
              'Hold and label both positions as a schematic comparison.'),
    'gorge': ('Keep the settlement positioned beyond the gorge.',
              'Mark the source of the route behind the dam.',
              'Show the surge moving toward the crest.',
              'Hold the connection between the downstream route and the valley.'),
}


def scene_specs(narration, *, opening=False, mechanism=False):
    paragraphs = [spoken(part) for part in narration.split('\n\n')]
    if opening:
        paragraphs[:1] = re.split(r'(?<=[.!?]) ', paragraphs[0], maxsplit=1)
    if mechanism:
        paragraphs[:1] = re.split(r' (?=Now this mass)', paragraphs[0], maxsplit=1)
    return paragraphs


def make_shots(rows, text, label, refs, ident, question, answer, portrait):
    if len(rows) != len(text):
        raise ValueError(f'{ident}: direction must cover every narration segment')
    shots = []
    for index, (spec, line) in enumerate(zip(rows, text, strict=True), 1):
        feature, *marks = (spec,) if isinstance(spec, str) else spec
        sid = f'{ident}_{index:02}'
        words = [norm(word) for word in line.split()]
        counts = Counter(words)
        token = next(word for word in words if len(word) >= 3 and counts[word] == 1)
        detail = 'NOT TO SCALE' if marks else ''
        beat = dict(layout='terrain', sources=refs, picture=PICTURE[feature],
                    toon=dict(era='postwar', subject=label, detail=detail, feature=feature))
        scene = dict(id=sid, environment='forest', text=line, action_word=token, hit_word=token,
                     camera={'mode': 'static', 'from': [540, 960, 1] if portrait else [540, 875, 1]},
                     objects=[], actors=[], tension=.32)
        if marks:
            baseline, *steps = EXPLAIN[feature]
            beat['explanation'] = dict(shot=sid, source=refs[0], question=question,
                claim=answer, baseline=baseline, answer=answer, steps={
                    phase: dict(cue=cue, picture=picture)
                    for phase, cue, picture in zip(('reveal', 'action', 'result'), marks, steps, strict=True)})
        elif index == 1 or index == len(rows):
            x, y = (258, 1510) if portrait else (45, 1288)
            scene['actors'] = [dict(id='zero', x=x, y=y, scale=1.18, look=1, reaction='neutral')]
            scene['events'] = [dict(id='guide', kind='walk', actor='zero', at={'word_index': 0},
                                    until={'word_index': min(10, len(words) - 2)}, to=[x + 66, y])]
        beat['scene'] = scene
        shots.append(beat)
    return shots


def brief(ident, title, hooks, sources, chapters, *, parent=None):
    data = dict(id=ident, profile='scifi-toon-v1', format='short' if parent else 'documentary',
                title=title, hooks=hooks, selected_hook=hooks[0], sources=sources, chapters=chapters)
    if parent:
        data['parent'] = parent
    else:
        data['edition'] = 'pilot'
    return data


def main():
    creative, _ = accepted('vajont_r001')
    sources = {row['id']: dict(url=row['url'], section=row['locator']) for row in creative['sources']}
    chapters = []
    for index, (chapter, (title, label, specs)) in enumerate(
            zip(creative['documentary']['chapters'], PARENT, strict=True)):
        ident = chapter['id']
        refs = list(dict.fromkeys(ref for claim in chapter['claims'] for ref in claim['source_ids']))
        texts = scene_specs(chapter['narration'], opening=index == 0, mechanism=index == 3)
        shots = make_shots(specs, texts, label, refs, ident, chapter['question'], chapter['turn'], False)
        blocks = [shots[:4], shots[4:]] if index == 3 else [shots]
        for part, scenes in enumerate(blocks):
            chapters.append(dict(id=ident if part == 0 else ident + '_part2', parent=ident,
                                 title=title, question=chapter['question'], answer=chapter['turn'], scenes=scenes))
    title = creative['documentary']['metadata']['title']
    opening = chapters[0]['scenes'][0]['scene']['text']
    docs = [brief('vajont', title, [opening, 'The wall stayed standing.', 'Where did the wave come from?',
                  'A mountainside moved into the lake.', 'Water went over the crest.'], sources, chapters)]
    for raw, (title, label, specs) in zip(creative['shorts'], PORTRAIT, strict=True):
        ident = raw['id']
        text = scene_specs(raw['narration'])
        opening = re.split(r'(?<=[.!?]) ', text[0], maxsplit=1)[0]
        shots = make_shots(specs, text, label, raw['source_ids'], ident, title, raw['visual_intent'], True)
        block = dict(id='portrait', parent='portrait', title=title, question=title,
                     answer='The linked parent chapter contains the source evidence.', scenes=shots)
        span = [beat['scene']['id'] for chapter in chapters if chapter['parent'] == raw['parent_chapter']
                for beat in chapter['scenes'] if spoken(raw['anchor']) in beat['scene']['text']]
        if not span:
            raise ValueError(f'{ident}: place the exact anchor inside its source shot')
        docs.append(brief('vajont_' + ident, raw['metadata']['title'],
                          [opening, 'Look back at the reservoir.', 'Here is what the rock changed.',
                           'Above the town, the slope moved.', 'Follow the evidence toward the wall.'],
                          sources, [block], parent=dict(id='vajont', shots=span)))
    folder = ROOT / 'stories/documentary/vajont'
    folder.mkdir(parents=True, exist_ok=True)
    paths = []
    for doc in docs:
        path = folder / (doc['id'] + '.json')
        contents = json.dumps(doc, ensure_ascii=False, indent=2) + '\n'
        if not path.exists():
            path.write_text(contents, encoding='utf-8')
        elif json.loads(path.read_text(encoding='utf-8')) != doc:
            raise ValueError(f'Existing direction differs: {path}')
        paths.append(path)
    bind_creative(creative, paths)


def cover_from(preview):
    from PIL import Image, ImageDraw, ImageFont
    from run_documentary_local import cover_artifact

    report = read(preview)
    if report['format'] != 'documentary' or report['clock']['shots'][0]['id'] != 'water_at_the_crest_01':
        raise ValueError('Use the completed Vajont documentary preview')
    folder = ROOT / 'output/documentary/vajont'
    folder.mkdir(parents=True, exist_ok=True)
    source = folder / 'cover_frame.jpg'
    build_thumbnail(ROOT, folder, source, report, 0, 24)
    with Image.open(source) as frame:
        art = frame.convert('RGB').resize((1280, 720), Image.Resampling.LANCZOS)
    # Fade the type area into the actual frame while retaining the native stage and host.
    shade = Image.new('RGBA', art.size)
    draw = ImageDraw.Draw(shade)
    for y in range(275):
        draw.line((0, y, 1279, y), fill=(11, 20, 32, min(255, max(0, 390 - y * 390 // 275))))
    art = Image.alpha_composite(art.convert('RGBA'), shade).convert('RGB')
    draw = ImageDraw.Draw(art)
    font = ImageFont.truetype('C:/Windows/Fonts/arialbd.ttf', 112)
    draw.text((73, 49), 'OVER THE TOP', font=font, fill='#ffe1a0',
              stroke_width=3, stroke_fill='#19202b')
    thumbnail = folder / 'thumbnail.jpg'
    from io import BytesIO
    encoded = BytesIO()
    art.save(encoded, 'JPEG', quality=94, optimize=True)
    content = encoded.getvalue()
    if thumbnail.exists():
        if thumbnail.read_bytes() != content:
            raise ValueError('The existing thumbnail differs from this exact preview')
    else:
        with thumbnail.open('xb') as stream:
            stream.write(content)
    print(cover_artifact(thumbnail))


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--cover-from', type=Path)
    args = parser.parse_args()
    if args.cover_from:
        cover_from(args.cover_from)
    else:
        main()
