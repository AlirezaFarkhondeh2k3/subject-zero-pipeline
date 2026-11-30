"""Render one factual documentary and linked Shorts serially and bind local evidence."""
import argparse
import json
from pathlib import Path
import subprocess
import sys

from PIL import Image

from creative_pilot import ASSET_LIMIT, COVERS, payload, sha, validate_cover

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'engine'))
from documentary_prototype import ROOT
from documentary_toon import load_toon_brief
from prepare_documentary_preview_review import explanation_positions, prepare
from v4_cache import exclusive, read
from v74_media import canonical, file_entry
from v75_runner import hashes, picture_code_identity, signatures
from v76_production import verified

RENDERER = ROOT / 'engine/documentary_centralia_rebuild.py'
RIG = ROOT / 'runtime/lemo_style_reference/styles/scifi-toon/demo'


def batch(paths):
    docs = [load_toon_brief(path) for path in paths]
    parent, *shorts = docs
    ids = {doc['id'] for doc in docs}
    if parent['format'] != 'documentary' or len(ids) != len(docs):
        raise ValueError('Start with a documentary and use a distinct ID for each cut')
    shots = [beat['scene']['id'] for c in parent['chapters'] for beat in c['scenes']]
    for short in shorts:
        if short['format'] != 'short' or short['parent']['id'] != parent['id']:
            raise ValueError('Each Short must refer to the parent documentary')
        span = short['parent']['shots']
        if span not in [shots[i:i + len(span)] for i in range(len(shots))]:
            raise ValueError(f"{short['id']}: expected a contiguous parent shot span")
    return docs


def journal_path(doc, profile):
    return ROOT / 'cache/v75/runs' / doc['id'] / canonical(doc) / profile / 'run.json'


def review_for(doc, path, profile):
    record = read(journal_path(doc, profile))
    if record['state'] != 'complete':
        raise ValueError(f"{doc['id']}: {profile} is incomplete")
    manifest = verified(ROOT, record['manifest'])
    report = read(manifest)
    if report['brief'] != file_entry(path, ROOT):
        raise ValueError(f"{doc['id']}: the exact brief changed after {profile}")
    verified(ROOT, report['media'])
    return manifest


def require_current_picture(doc, profile='toon-preview'):
    from documentary_centralia_rebuild import PICTURE_ASSEMBLY

    clock = picture_code_identity()
    art = hashes(RIG, ('toon.js', 'chars.js'))
    journal = read(journal_path(doc, profile))
    pictures = [row['inputs'] for row in journal['stages'].values() if row['stage'] == 'picture']
    if len(pictures) != sum(len(c['scenes']) for c in doc['chapters']):
        raise ValueError(f"{doc['id']}: picture stages do not cover the complete cut")
    for picture in pictures:
        names = set(picture['code']) - {RENDERER.name}
        expected = {RENDERER.name: PICTURE_ASSEMBLY, **signatures(sorted(names))}
        if picture['code'] != expected or picture['picture_code'] != clock or picture['art'] != art:
            raise ValueError(f"{doc['id']}: picture recipe changed, render and review a fresh preview")


def status(paths):
    result = []
    for doc in batch(paths):
        edition = {'id': doc['id'], 'shots': sum(len(c['scenes']) for c in doc['chapters'])}
        for profile in ('toon-preview', 'toon-final'):
            path = journal_path(doc, profile)
            if not path.is_file():
                edition[profile] = {'state': 'missing'}
                continue
            journal = read(path)
            finished = [row for row in journal['stages'].values()
                        if row['stage'] == 'picture' and row['status'] in ('built', 'reused')]
            active = [name for name, row in journal['stages'].items() if row['status'] == 'building']
            edition[profile] = dict(state=journal['state'], completed_picture_stages=len(finished),
                                    active=active, failure=journal.get('failure'), review=journal.get('manifest'))
            if journal['state'] == 'complete':
                try:
                    require_current_picture(doc, profile)
                except ValueError:
                    edition[profile]['state'] = 'stale_picture_recipe'
        result.append(edition)
    print(json.dumps(result, indent=2))


def render(path, *args):
    subprocess.run([sys.executable, '-B', str(RENDERER), '--toon', '--brief', str(path), *args],
                   cwd=ROOT, check=True)


def completed(doc, path, profile, *, preview=None):
    if not journal_path(doc, profile).is_file():
        return False
    try:
        report = review_for(doc, path, profile)
        require_current_picture(doc, profile)
        if preview is not None and read(report).get('reviewed_preview') != preview:
            return False
    except (KeyError, ValueError, OSError):
        return False
    print(f'{doc["id"]}: reusing the verified {profile} cut', flush=True)
    return True


def cover_artifact(path):
    name = 'cover' + path.suffix.lower()
    if name not in COVERS:
        raise ValueError('Codex cover must be a JPEG (.jpg) or PNG (.png)')
    data = payload(path, ASSET_LIMIT)
    validate_cover(name, data)
    artifact = dict(path=path.resolve().relative_to(ROOT.resolve()).as_posix(),
                    sha256=sha(data), size=len(data))
    verified(ROOT, artifact)
    return artifact


def production(paths, headings, preview_package=None, *, package_only=False, cover_path=None):
    docs = batch(paths)
    if cover_path and (headings or preview_package):
        raise ValueError('Use either a Codex cover or render-derived cover lines. Final uses the reviewed Codex cover.')
    cover = cover_artifact(cover_path) if cover_path else None
    if not preview_package and not package_only:
        pending = [path for doc, path in zip(docs, paths, strict=True)
                   if not completed(doc, path, 'toon-preview')]
        for path in pending:
            render(path, '--check')
        for path in pending:
            render(path, '--render')
    elif preview_package:
        package = read(preview_package)
        previews = [package['parent_review'], *(short['preview'] for short in package.get('toon_shorts', []))]
        if package['state'] != 'local_preview_review' or len(previews) != len(paths):
            raise ValueError('Supply the complete shared-style preview package before final rendering')
        draft = package.get('cover_draft', {})
        if draft.get('origin') == 'codex':
            if headings:
                raise ValueError('Final uses the reviewed Codex cover from the preview package')
            cover = draft['artifact']
            verified(ROOT, cover)
        for doc, path, preview in zip(docs, paths, previews, strict=True):
            exact = review_for(doc, path, 'toon-preview')
            if exact != verified(ROOT, preview):
                raise ValueError(f"{doc['id']}: preview package differs from the current exact render")
            require_current_picture(doc)
        for doc, path, preview in zip(docs, paths, previews, strict=True):
            if completed(doc, path, 'toon-final', preview=preview):
                continue
            report = read(verified(ROOT, preview))
            render(path, '--final', report['media']['sha256'])
    parent, *shorts = [review_for(doc, path, 'toon-preview') for doc, path in zip(docs, paths, strict=True)]
    parent_final = None
    if preview_package:
        parent_final, *shorts = [review_for(doc, path, 'toon-final')
                                for doc, path in zip(docs, paths, strict=True)]
    frame = None
    if cover is None:
        report = read(parent)
        phases = explanation_positions(report, {shot['id']: shot for shot in report['clock']['shots']})
        frames = phases[0]['master_frames']
        frame = min(frames['exit'] - 1, frames['result'] + 20)
    with exclusive(ROOT / 'cache/v74'):
        prepare(parent, None, (), frame, parent_final=parent_final, cover_heading=headings,
                toon_shorts=shorts, cover_artwork=cover)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('documentary', type=Path)
    parser.add_argument('--short', action='append', type=Path, default=[])
    parser.add_argument('--cover-line', action='append', default=[])
    parser.add_argument('--cover-artwork', type=Path, help='Bind a Codex-authored 16:9 JPG or PNG inside the repository')
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument('--final-from', type=Path, help='Render reviewed local previews at delivery resolution')
    modes.add_argument('--status', action='store_true', help='Read recorded stage progress without dispatching media')
    modes.add_argument('--package-only', action='store_true', help='Bind completed previews without dispatching media')
    args = parser.parse_args()
    try:
        if len(args.cover_line) > 2 or any(not line.strip() or '\n' in line for line in args.cover_line):
            raise ValueError('Use one or two short cover lines')
        paths = [path.resolve() for path in [args.documentary, *args.short]]
        if args.status:
            status(paths)
        else:
            production(paths, args.cover_line, args.final_from, package_only=args.package_only,
                       cover_path=args.cover_artwork)
    except (KeyError, OSError, ValueError, RuntimeError, subprocess.SubprocessError, Image.DecompressionBombError) as error:
        print(f'Local production stopped: {error}', file=sys.stderr)
        sys.exit(1)
