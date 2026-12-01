"""Validate and accept a Work creative revision without dispatching production."""
import argparse
from datetime import datetime, timezone
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
import re
import sqlite3
import stat
import sys
from tempfile import TemporaryDirectory
from urllib.parse import urlsplit

from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'engine'))
from v74_contract import ident
from v76_production import episode_lock

SHARED = ROOT / 'cache' / 'creative_pilot' / 'exchange'
ARCHIVE = ROOT / 'cache' / 'creative_pilot' / 'accepted'
SHA = re.compile('[0-9a-f]{64}')
JSON_LIMIT = 512 * 1024
COVERS = {'cover.jpg': 'JPEG', 'cover.png': 'PNG'}
ASSET_LIMIT = 10 * 1024 * 1024


def require(condition, message):
    if not condition:
        raise ValueError(message)


def regular(path, *, directory=False):
    info = path.lstat()
    require(not getattr(info, 'st_file_attributes', 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT and
            (stat.S_ISDIR if directory else stat.S_ISREG)(info.st_mode),
            f'Expected a local {"directory" if directory else "regular file"}: {path.name}')
    if not directory:
        require(info.st_nlink == 1, f'Hard-linked file is outside the handoff contract: {path.name}')


def payload(path, limit):
    regular(path)
    with path.open('rb') as stream:
        content = stream.read(limit + 1)
    require(0 < len(content) <= limit, f'Empty or oversized file: {path.name}')
    return content


def unique_json(pairs):
    record = {}
    for name, value in pairs:
        require(name not in record, f'Duplicate JSON key: {name}')
        record[name] = value
    return record


def invalid_number(number):
    raise ValueError(f'Invalid JSON number: {number}')


def decode(content):
    return json.loads(content.decode('utf-8-sig'), object_pairs_hook=unique_json, parse_constant=invalid_number)


def fields(record, names, where):
    require(isinstance(record, dict) and set(record) == set(names.split()), f'Invalid fields in {where}')


def text(value, where, limit=18000):
    require(isinstance(value, str) and bool(value.strip()) and len(value) <= limit and
            all(ord(c) >= 32 or c in '\r\n\t' for c in value), f'Invalid text in {where}')


def rows(value, lower, upper, where):
    require(isinstance(value, list) and lower <= len(value) <= upper, f'Invalid item count in {where}')


def metadata(record, where):
    fields(record, 'title description tags', where)
    text(record['title'], where + ' title', 100)
    text(record['description'], where + ' description', 5000)
    rows(record['tags'], 0, 15, where + ' tags')
    for tag in record['tags']:
        text(tag, where + ' tag', 80)


def validate_creative(record, cover):
    fields(record, 'title_promise documentary shorts short_selection sources cover review', 'creative package')
    text(record['title_promise'], 'title promise', 900)
    sources = {}
    rows(record['sources'], 1, 60, 'sources')
    for source in record['sources']:
        fields(source, 'id title url locator', 'source')
        name = source['id']
        ident(name, '/sources/id')
        require(name not in sources, f'Duplicate source: {name}')
        text(source['title'], 'source title', 500)
        text(source['locator'], 'source locator', 1200)
        text(source['url'], 'source URL', 2048)
        url = urlsplit(source['url'])
        require(url.scheme in {'https', 'http'} and url.hostname and not url.username and not url.password
                and not any(c.isspace() for c in source['url']), 'Use a public source URL')
        sources[name] = source

    def evidence(ids):
        rows(ids, 1, 60, 'source IDs')
        for name in ids:
            require(isinstance(name, str) and name in sources, 'Unknown source ID')
        require(len(set(ids)) == len(ids), 'Duplicate source IDs')

    documentary = record['documentary']
    fields(documentary, 'metadata chapters', 'documentary')
    metadata(documentary['metadata'], 'documentary metadata')
    chapters = {}
    rows(documentary['chapters'], 2, 16, 'chapters')
    for chapter in documentary['chapters']:
        fields(chapter, 'id question narration turn visual_intent claims', 'chapter')
        name = chapter['id']
        ident(name, '/chapters/id')
        require(name not in chapters, f'Duplicate chapter: {name}')
        chapters[name] = chapter['narration']
        for field in ('question', 'narration', 'turn', 'visual_intent'):
            text(chapter[field], f'{name} {field}')
        rows(chapter['claims'], 1, 20, 'chapter claims')
        for claim in chapter['claims']:
            fields(claim, 'statement source_ids status', 'claim')
            text(claim['statement'], 'claim', 2400)
            evidence(claim['source_ids'])
            require(claim['status'] in ('documented', 'disputed', 'interpretation'), 'Invalid claim status')

    rows(record['shorts'], 0, 3, 'Shorts')
    text(record['short_selection'], 'Short selection and any omission', 2400)
    shorts = set()
    for short in record['shorts']:
        fields(short, 'id parent_chapter anchor narration visual_intent metadata source_ids', 'Short')
        name = short['id']
        ident(name, '/shorts/id')
        require(name not in shorts and name not in chapters, f'Duplicate Short ID: {name}')
        shorts.add(name)
        parent = short['parent_chapter']
        require(isinstance(parent, str) and parent in chapters, 'Unknown Short parent chapter')
        text(short['anchor'], 'Short parent anchor', 1200)
        parent_narration = chapters[parent]
        require(short['anchor'] in parent_narration, 'Short anchor must quote its parent chapter verbatim')
        text(short['narration'], 'Short narration', 4000)
        text(short['visual_intent'], 'Short visual intent', 4000)
        metadata(short['metadata'], 'Short metadata')
        evidence(short['source_ids'])

    cover_record = record['cover']
    fields(cover_record, 'direction artwork', 'cover')
    text(cover_record['direction'], 'cover direction', 2400)
    require(cover_record['artwork'] == cover, 'Cover filename must match the manifest, or be null')
    review = record['review']
    fields(review, 'cold_listener factual visual risks skill_decisions', 'creative review')
    for name in ('cold_listener', 'factual', 'visual'):
        text(review[name], 'review ' + name, 4000)
    for name in ('risks', 'skill_decisions'):
        rows(review[name], 0 if name == 'risks' else 1, 12, 'review ' + name)
        for entry in review[name]:
            text(entry, 'review ' + name + ' entry', 1800)


def sha(content):
    return sha256(content).hexdigest()


def validate_cover(name, content):
    with Image.open(BytesIO(content), formats=[COVERS[name]]) as picture:
        width, height = picture.size
        require(640 <= width <= 4096 and 360 <= height <= 4096 and
                abs(width / height - 16 / 9) <= 0.02 and not getattr(picture, 'is_animated', False),
                'Cover must be a single 16:9 JPEG or PNG between 640×360 and 4096 pixels per edge')
        picture.verify()
    with Image.open(BytesIO(content), formats=[COVERS[name]]) as picture:
        picture.load()


def inspect(folder, revision):
    regular(folder, directory=True)
    marker_bytes = payload(folder / 'READY.json', 2048)
    marker = decode(marker_bytes)
    fields(marker, 'manifest_sha256', 'completion marker')
    manifest_bytes = payload(folder / 'manifest.json', 8192)
    manifest_sha = sha(manifest_bytes)
    require(marker['manifest_sha256'] == manifest_sha, 'Manifest differs from the completion marker')
    manifest = decode(manifest_bytes)
    fields(manifest, 'schema package_id revision files', 'manifest')
    require(type(manifest['schema']) is int and manifest['schema'] == 1 and
            type(manifest['revision']) is int and 1 <= manifest['revision'] <= 999, 'Unsupported handoff schema or revision')
    ident(manifest['package_id'], '/package_id')
    require(revision == f"{manifest['package_id']}_r{manifest['revision']:03d}", 'Directory must match package ID and revision')
    files = manifest['files']
    require(isinstance(files, dict) and 'creative.json' in files and len(files) <= 2 and
            set(files) <= {'creative.json', *COVERS}, 'Manifest may contain creative.json and one cover')
    expected = {'manifest.json', 'READY.json', *files}
    require({item.name for item in folder.iterdir()} == expected, 'Unexpected or missing files in the revision folder')
    content = {}
    for name, expected_sha in files.items():
        require(isinstance(expected_sha, str) and SHA.fullmatch(expected_sha), 'Use lowercase SHA-256 file digests')
        data = payload(folder / name, ASSET_LIMIT if name in COVERS else JSON_LIMIT)
        require(sha(data) == expected_sha, f'File differs from the manifest: {name}')
        content[name] = data
    cover = next((name for name in content if name in COVERS), None)
    validate_creative(decode(content['creative.json']), cover)
    if cover:
        validate_cover(cover, content[cover])
    require(payload(folder / 'READY.json', 2048) == marker_bytes, 'Completion marker changed during validation')
    report = dict(revision=revision, manifest_sha256=manifest_sha, files=files)
    return report, {**content, 'manifest.json': manifest_bytes, 'READY.json': marker_bytes}


def incoming(revision):
    require(re.fullmatch(r'[a-z][a-z0-9_]{0,47}_r[0-9]{3}', revision), 'Use a package revision such as archive_example_r001')
    for path in (SHARED, SHARED / 'incoming'):
        regular(path, directory=True)
    return SHARED / 'incoming' / revision


def accept(revision, expected_sha, *, provisional=False):
    require(SHA.fullmatch(expected_sha), 'Supply the reviewed manifest SHA-256')
    report, content = inspect(incoming(revision), revision)
    require(report['manifest_sha256'] == expected_sha,
            'Provisional manifest hash differs' if provisional else 'Owner-reviewed manifest hash differs')
    require(not provisional or set(report['files']) == {'creative.json'},
            'Provisional Work handoff must be text-only. Bind the Codex cover after intake.')
    archive = ARCHIVE / 'provisional' if provisional else ARCHIVE
    scope = {'approval_scope': 'provisional_local_production'} if provisional else {}
    with episode_lock(ARCHIVE):
        archive.mkdir(exist_ok=True)
        regular(archive, directory=True)
        destination = archive / revision
        if destination.exists():
            regular(destination, directory=True)
            prior, archived = inspect(destination / 'package', revision)
            require(prior == report and archived == content, 'Revision already accepted with different bytes. Use a new revision.')
            approval = decode(payload(destination / 'approval.json', 4096))
            require(approval['manifest_sha256'] == expected_sha and approval['revision'] == revision,
                    'Accepted approval differs from the package')
            require(not provisional or approval.get('approval_scope') == scope['approval_scope'],
                    'Provisional acceptance scope differs')
            return dict(state='already_accepted', **report, **scope, path=str(destination))
        with TemporaryDirectory(prefix='.accept-', dir=archive) as staging:
            staging = Path(staging)
            pending = staging / 'revision'
            package = pending / 'package'
            package.mkdir(parents=True)
            for name, data in content.items():
                (package / name).write_bytes(data)
            (pending / 'approval.json').write_text(json.dumps(dict(
                schema=1, revision=revision, manifest_sha256=expected_sha,
                accepted_at_utc=datetime.now(timezone.utc).isoformat(), **scope), indent=2), encoding='utf-8')
            pending.rename(destination)
        return dict(state='accepted', **report, **scope, path=str(destination))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    actions = parser.add_subparsers(dest='action', required=True)
    actions.add_parser('init', help='Create the Work folders and refresh the reference and analytics files')
    actions.add_parser('export-analytics', help='Refresh the shared summary using existing local caches only')
    actions.add_parser('check').add_argument('revision')
    approval = actions.add_parser('accept')
    approval.add_argument('revision')
    approval.add_argument('--approved-manifest-sha256', required=True)
    approval.add_argument('--provisional-local', action='store_true',
                          help='Archive separately for authorized provisional local production')
    args = parser.parse_args()
    try:
        if args.action in ('init', 'export-analytics'):
            from creative_pilot_reference import initialize, export_analytics
            outcome = initialize() if args.action == 'init' else export_analytics()
        elif args.action == 'check':
            report, _ = inspect(incoming(args.revision), args.revision)
            outcome = dict(state='valid_for_review', **report)
        else:
            outcome = accept(args.revision, args.approved_manifest_sha256, provisional=args.provisional_local)
        print(json.dumps(outcome, ensure_ascii=False, indent=2))
    except (OSError, ValueError, RuntimeError, KeyError, TypeError, SyntaxError, RecursionError, sqlite3.Error,
            Image.DecompressionBombError) as error:
        print(f'Creative pilot stopped: {error}', file=sys.stderr)
        return 1
    return 0


if __name__ == '__main__':
    sys.exit(main())
