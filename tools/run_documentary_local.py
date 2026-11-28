"""Render one factual documentary and linked Shorts serially and bind local evidence."""
import argparse
from pathlib import Path
import subprocess
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'engine'))
from documentary_prototype import ROOT
from documentary_toon import load_toon_brief
from prepare_documentary_preview_review import explanation_positions, prepare
from v4_cache import exclusive, read
from v74_media import canonical, file_entry
from v76_production import verified

RENDERER = ROOT / 'engine/documentary_centralia_rebuild.py'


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


def review_for(doc, path, profile):
    record = read(ROOT / 'cache/v75/runs' / doc['id'] / canonical(doc) / profile / 'run.json')
    if record['state'] != 'complete':
        raise ValueError(f"{doc['id']}: {profile} is incomplete")
    manifest = verified(ROOT, record['manifest'])
    report = read(manifest)
    if report['brief'] != file_entry(path, ROOT):
        raise ValueError(f"{doc['id']}: the exact brief changed after {profile}")
    verified(ROOT, report['media'])
    return manifest


def render(path, *args):
    subprocess.run([sys.executable, '-B', str(RENDERER), '--toon', '--brief', str(path), *args],
                   cwd=ROOT, check=True)


def production(paths, headings, preview_package=None):
    docs = batch(paths)
    if not preview_package:
        for path in paths:
            render(path, '--check')
        for path in paths:
            render(path, '--render')
    else:
        package = read(preview_package)
        previews = [package['parent_review'], *(short['preview'] for short in package.get('toon_shorts', []))]
        if package['state'] != 'local_preview_review' or len(previews) != len(paths):
            raise ValueError('Supply the complete shared-style preview package before final rendering')
        for doc, path, preview in zip(docs, paths, previews, strict=True):
            exact = review_for(doc, path, 'toon-preview')
            if exact != verified(ROOT, preview):
                raise ValueError(f"{doc['id']}: preview package differs from the current exact render")
        for path, preview in zip(paths, previews, strict=True):
            report = read(verified(ROOT, preview))
            render(path, '--render', '--final', report['media']['sha256'])
    parent, *shorts = [review_for(doc, path, 'toon-preview') for doc, path in zip(docs, paths, strict=True)]
    parent_final = None
    if preview_package:
        parent_final, *shorts = [review_for(doc, path, 'toon-final')
                                for doc, path in zip(docs, paths, strict=True)]
    report = read(parent)
    phases = explanation_positions(report, {shot['id']: shot for shot in report['clock']['shots']})
    frames = phases[0]['master_frames']
    frame = min(frames['exit'] - 1, frames['result'] + 20)
    with exclusive(ROOT / 'cache/v74'):
        prepare(parent, None, (), frame, parent_final=parent_final, cover_heading=headings, toon_shorts=shorts)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('documentary', type=Path)
    parser.add_argument('--short', action='append', type=Path, default=[])
    parser.add_argument('--cover-line', action='append', default=[])
    parser.add_argument('--final-from', type=Path, help='Render reviewed local previews at delivery resolution')
    args = parser.parse_args()
    try:
        if len(args.cover_line) > 2 or any(not line.strip() or '\n' in line for line in args.cover_line):
            raise ValueError('Use one or two short cover lines')
        production([path.resolve() for path in [args.documentary, *args.short]], args.cover_line, args.final_from)
    except (KeyError, OSError, ValueError, RuntimeError, subprocess.SubprocessError) as error:
        print(f'Local production stopped: {error}', file=sys.stderr)
        sys.exit(1)
