"""Bind an accepted Work revision and exact shared-style finals for local review."""
import argparse
from itertools import groupby
from pathlib import Path
import re
from shutil import copyfile
import subprocess
from tempfile import NamedTemporaryFile

from creative_pilot import ARCHIVE, ROOT, decode, incoming, inspect, payload, require
from documentary_gemini_preview import accepted_stage
from documentary_toon import load_toon_brief
from phase6_private import verify_portrait_lineage
from release_qc import check_captions, check_metadata
from v4_cache import read
from v74_contract import norm
from v74_media import canonical, file_entry
from v75_runner import voice_identity
from v76_production import immutable, verified
from yt_local_package import build_thumbnail


CREDITS = ('Original Subject Zero illustrations. Drawing and procedural audio tools: '
           'Lemo-Opuscar by Lemomo (LemoLab). Synthesized English narration: Kokoro-82M (am_michael).')


def accepted(revision):
    incoming(revision)  # Validate the revision name before resolving archive paths.
    for folder in (ARCHIVE / revision, ARCHIVE / 'provisional' / revision):
        if folder.exists():
            report, content = inspect(folder / 'package', revision)
            approval = decode(payload(folder / 'approval.json', 4096))
            require(approval['manifest_sha256'] == report['manifest_sha256']
                    and approval['revision'] == revision, 'Intake receipt differs from accepted content')
            return decode(content['creative.json']), file_entry(folder / 'approval.json', ROOT)
    raise ValueError('Accept the exact creative revision first')


def shot_text(chapter):
    return ' '.join(beat['scene']['text'] for beat in chapter['scenes'])


def spoken(text):
    return ' '.join(text.split())


def bind_creative(creative, paths):
    docs = [load_toon_brief(path) for path in paths]
    parent, *shorts = docs
    editorial = creative['documentary']
    chapters = {ident: list(blocks) for ident, blocks in groupby(parent['chapters'], key=lambda c: c['parent'])}
    require(parent['format'] == 'documentary' and parent['title'] == editorial['metadata']['title']
            and list(chapters) == [c['id'] for c in editorial['chapters']],
            'Directed documentary differs from the accepted title or chapters')
    for chapter in editorial['chapters']:
        require(' '.join(map(shot_text, chapters[chapter['id']])) == spoken(chapter['narration']),
                f"Directed narration differs in {chapter['id']}")
    require(len(shorts) == len(creative['shorts']), 'Expected all accepted Short editions')
    links = {}
    for short, source in zip(shorts, creative['shorts'], strict=True):
        require(short['format'] == 'short' and short['title'] == source['metadata']['title']
                and shot_text(short['chapters'][0]) == spoken(source['narration'])
                and short['parent']['id'] == parent['id'], 'Directed Short differs from accepted edition')
        scenes = [beat['scene'] for block in chapters[source['parent_chapter']] for beat in block['scenes']]
        span = short['parent']['shots']
        require(any([s['id'] for s in scenes[index:index + len(span)]] == span
                    and spoken(source['anchor']) in ' '.join(s['text'] for s in scenes[index:index + len(span)])
                    for index in range(len(scenes))), 'Short spans omit the exact accepted anchor')
        require(short['id'] not in links, 'Duplicate Short edition')
        links[short['id']] = dict(documentary_id=parent['id'], parent_chapter=source['parent_chapter'],
                                 anchor=source['anchor'])
    return docs, links


def delivery_copy(source, ref, target):
    if not target.exists():
        with NamedTemporaryFile(dir=target.parent, delete=False) as stream:
            temporary = Path(stream.name)
        try:
            copyfile(source, temporary)
            require(file_entry(temporary, ROOT)['sha256'] == ref['sha256'],
                    f'Artifact changed while copying {target.name}')
            temporary.replace(target)
        finally:
            temporary.unlink(missing_ok=True)
    copied = file_entry(target, ROOT)
    require(copied['sha256'] == ref['sha256'], f'Existing delivery copy differs: {target}')
    return copied


def timed_anchor(parent, short, source):
    spans = short['source_spans']
    master = {shot['id']: shot for shot in parent['clock']['shots']}
    words = {}
    for entry in parent['chapter_clocks']:
        clock = read(verified(ROOT, entry['timeline']))
        for shot in clock['shots']:
            if shot['id'] in {span['id'] for span in spans}:
                offset = master[shot['id']]['start'] - shot['start']
                words[shot['id']] = [(norm(word), start + offset, end + offset, origin)
                                     for word, start, end, origin in shot['word_rows'] if norm(word)]
    rows = [row for span in spans for row in words[span['id']]]
    target = [norm(word) for word in source['anchor'].split() if norm(word)]
    tokens = [row[0] for row in rows]
    ranges = [rows[index:index + len(target)] for index in range(len(rows) - len(target) + 1)
              if tokens[index:index + len(target)] == target]
    require(len(ranges) == 1 and all(row[3] == 'kokoro' for row in ranges[0]),
            'The accepted anchor needs a unique sequence of verified native word onsets')
    match, = ranges
    return dict(source, parent_media_sha256=parent['media']['sha256'],
                parent_shots=[span['id'] for span in spans],
                start_seconds=round(match[0][1], 6), end_seconds=round(match[-1][2], 6))


def rights_evidence(docs, finals, lid, creative, cover):
    from run_documentary_local import RIG, journal_path

    lemo = ROOT / 'runtime/lemo_style_reference'
    rig = {name: file_entry(RIG / name, ROOT) for name in ('toon.js', 'chars.js')}
    rig_hashes = {name: entry['sha256'] for name, entry in rig.items()}
    score = file_entry(RIG / 'music/score.py', ROOT)
    effects = file_entry(lemo / 'core/audio/sfx.py', ROOT)
    voice = voice_identity({})
    for doc, final in zip(docs, finals, strict=True):
        journal = read(journal_path(doc, 'toon-final'))
        require(journal['state'] == 'complete' and journal['manifest'] == final['report'],
                'Rights evidence must describe the exact completed worker')
        checked = set()
        for name, step in journal['stages'].items():
            kind, inputs = step['stage'], step['inputs']
            if kind == 'voice':
                accepted_stage(journal, name)
                require(inputs['voice'] == 'am_michael' and inputs['model'] == voice, 'Voice provenance differs')
            elif kind == 'mix':
                accepted_stage(journal, name)
                require(inputs['recipe'] == [score['sha256'], effects['sha256']], 'Score or effects provenance differs')
            elif kind == 'picture':
                require(inputs['art'] == rig_hashes, 'Rig provenance differs')
            checked.add(kind)
        require({'voice', 'mix', 'picture'} <= checked, 'Incomplete production provenance')
    return dict(state='owner_rights_review_pending', factual_sources=creative['sources'], lineage=lid,
                imported_footage=False, cover=cover, license=file_entry(lemo / 'LICENSE', ROOT),
                rig=rig, narrator=dict(name='am_michael', **voice), score=score, effects=effects)


def prepare(revision, package_path, approved_sha, paths):
    creative, acceptance = accepted(revision)
    docs, links = bind_creative(creative, paths)
    lineage = file_entry(package_path, ROOT)
    require(lineage['sha256'] == approved_sha, 'Review the exact paired package before local release preparation')
    package = read(package_path)
    shorts = package.get('toon_shorts', [])
    require(package['state'] == 'local_final_review' and list(links) == [s['id'] for s in shorts],
            'Expected the documentary and all linked delivery-resolution Shorts')
    parent_review = read(verified(ROOT, package['parent_final']['report']))
    for short in shorts:
        links[short['id']] = timed_anchor(parent_review, short, links[short['id']])
    cover = package['cover_draft']['artifact']
    cover_path = verified(ROOT, cover)
    from run_documentary_local import cover_artifact
    require(cover_artifact(cover_path) == cover, 'Cover validation differs from the paired review')
    folder = ROOT / 'output/release_packages' / docs[0]['id'] / canonical(package)
    folder.mkdir(parents=True, exist_ok=True)
    finals = [package['parent_final'], *(s['final'] for s in shorts)]
    rights = folder / 'rights_review.json'
    immutable(rights, rights_evidence(docs, finals, lineage, creative, cover))
    editions = []
    supplied = [creative['documentary'], *creative['shorts']]
    for doc, path, final, editorial in zip(docs, paths, finals, supplied, strict=True):
        ident = doc['id']
        portrait = doc['format'] == 'short'
        kind = 'portrait_short' if portrait else 'documentary'
        report = read(verified(ROOT, final['report']))
        frames = report['clock']['duration_frames']
        require(report['brief'] == file_entry(path, ROOT) and report['format'] == doc['format']
                and all(report[key] == final[key] for key in ('media', 'srt', 'loudness')),
                f'{ident}: final report differs from the directed brief or reviewed assets')
        artifacts = dict(media=final['media'], captions=final['srt'], qc=final['report'],
                         loudness=final['loudness'], brief=report['brief'])
        if not portrait:
            artifacts['chapters'] = report['chapters']
        artifacts_paths = {key: verified(ROOT, ref) for key, ref in artifacts.items()}
        require(check_captions(artifacts_paths['captions'], frames) == report['caption_phrases'],
                f'{ident}: caption count differs from final QC')
        captions = artifacts_paths['captions'].read_text(encoding='utf-8-sig').strip()
        cues = re.split(r'\n[ \t]*\n', captions)
        displayed = [norm(word) for cue in cues for line in cue.splitlines()[2:] for word in line.split()]
        narration = [norm(word) for chapter in doc['chapters'] for word in shot_text(chapter).split()]
        require(displayed == narration, f'{ident}: captions differ from the accepted spoken words')
        warnings = [row for row in report['findings'] if row['status'] != 'pass']
        require(all(row['severity'] == 'warning' for row in warnings), f'{ident}: blocking QC')
        metadata = dict(editorial['metadata'], category_id='1', language='en', made_for_kids=False)
        if not portrait:
            metadata['description'] += '\n\n' + artifacts_paths['chapters'].read_text(encoding='utf-8').strip()
        metadata['description'] += '\n\n' + CREDITS
        check_metadata(metadata, 'factual')
        destination = folder / ident
        destination.mkdir(exist_ok=True)
        if portrait:
            thumbnail = build_thumbnail(ROOT, destination, destination / 'cover_reference.jpg', final, 6, 24)
        else:
            thumbnail = cover
        manifest = dict(schema=1, profile='final', format=kind, artifacts=artifacts,
                        source_review=final['report'])
        manifest_path = destination / 'final_manifest.json'
        immutable(manifest_path, manifest)
        # Exercise the same lineage check used by private delivery without granting owner approval.
        if portrait:
            verify_portrait_lineage(ROOT, dict(lineage=lineage, creative_approval={
                'media_sha256': final['media']['sha256']}), manifest)
        intake = destination / 'release_intake_draft.json'
        immutable(intake, dict(schema=1, state='owner_release_review_pending', format=kind,
            manifest=file_entry(manifest_path, ROOT), artifacts=artifacts, metadata=metadata,
            settings=dict(initial_visibility='private', language='en', made_for_kids=False, age_restricted=False),
            thumbnail=dict(candidate=thumbnail, decision='review_pending'),
            factual_brief=report['sources'], rights=file_entry(rights, ROOT), lineage=lineage,
            synthetic_disclosure=dict(decision='review_pending', reason=''),
            warnings=[dict(code=row['code'], decision='review_pending', reason='') for row in warnings]))
        playback = delivery_copy(artifacts_paths['media'], final['media'], destination / (ident + '.mp4'))
        captions = delivery_copy(artifacts_paths['captions'], final['srt'], destination / (ident + '.en.srt'))
        if not portrait:
            thumbnail = delivery_copy(cover_path, cover, destination / ('thumbnail' + cover_path.suffix.lower()))
        editions.append(dict(id=ident, format=kind, seconds=frames / 24,
                             intake=file_entry(intake, ROOT), media=playback, captions=captions,
                             thumbnail=thumbnail, parent=links.get(ident)))
    path = folder / 'local_release.json'
    immutable(path, dict(schema=1, state='owner_release_review_pending', creative_revision=revision,
                         acceptance=acceptance, paired_review=lineage, editions=editions))
    print(path)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('revision')
    parser.add_argument('briefs', nargs='+', type=Path)
    parser.add_argument('--final-review', type=Path)
    parser.add_argument('--review-sha256')
    args = parser.parse_args()
    try:
        if args.final_review:
            prepare(args.revision, args.final_review.resolve(), args.review_sha256,
                    [path.resolve() for path in args.briefs])
        else:
            creative, receipt = accepted(args.revision)
            docs, links = bind_creative(creative, args.briefs)
            print(f"Exact editorial binding: {len(docs)} editions, {len(links)} Short anchors, {receipt['sha256']}")
    except (OSError, ValueError, RuntimeError, KeyError, subprocess.SubprocessError) as exc:
        parser.exit(1, f'Local release preparation stopped: {exc}\n')
