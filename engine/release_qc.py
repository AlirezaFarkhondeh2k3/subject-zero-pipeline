"""Release approval and evidence for the offline Subject Zero Shorts pipeline."""
from datetime import datetime, timezone
from fractions import Fraction
import re
from pathlib import Path, PurePosixPath
from urllib.parse import urlsplit

from v4_cache import digest
from v74_contract import load
from v74_media import canonical
from v75_qc import FPS, finite
from v76_production import episode_lock, immutable, require, utc, verified
from v76_retention import reviewed_status


POLICY = Path(__file__).with_name('release_qc_policy.json')
MEDIA_CHECKS = ('VIDEO_STREAM', 'AUDIO_STREAM', 'FRAME_PTS', 'AV_ALIGNMENT',
                'FULL_DECODE', 'LOUDNESS', 'DECODED_CLIPPING')
PLAYBACK = ('muted_opening', 'phone_captions', 'visual_continuity',
            'speech_and_event_timing', 'metadata_matches_content')
METADATA = ('title', 'description', 'tags', 'category_id', 'language', 'made_for_kids')
SRT_TIME = re.compile(r'([0-9]{2}):([0-5][0-9]):([0-5][0-9]),([0-9]{3})')


def fields(value, names):
    return isinstance(value, dict) and set(value) == set(names)


def text(value):
    return isinstance(value, str) and bool(value.strip())


def check_captions(path, frames):
    captions = path.read_text(encoding='utf-8-sig').strip()
    require(captions, 'SRT is empty')
    previous = 0
    for number, block in enumerate(re.split(r'\n[ \t]*\n', captions), 1):
        lines = block.splitlines()
        require(len(lines) >= 3 and lines[0] == str(number) and text(''.join(lines[2:])),
                f'Missing SRT cue number or text at cue {number}')
        times = lines[1].split(' --> ')
        matches = [SRT_TIME.fullmatch(t) for t in times]
        require(len(matches) == 2 and all(matches), f'Malformed SRT timestamps at cue {number}')
        start, end = [sum(int(n) * unit for n, unit in zip(m.groups(), (3600000, 60000, 1000, 1)))
                      for m in matches]
        require(previous <= start < end and end * FPS <= frames * 1000,
                f'Overlapping or out-of-media SRT cue {number}')
        previous = end
    return number


def check_media(report, frames, brief_sha256, policy):
    minimum = policy['legacy_min_seconds'] if brief_sha256 in policy['legacy_brief_sha256'] else policy['shorts_min_seconds']
    require(type(frames) is int and minimum * FPS <= frames <= policy['shorts_max_seconds'] * FPS,
            f'Final duration outside the {minimum}–{policy["shorts_max_seconds"]} second profile')
    require(report['overall'] in ('pass', 'warn'), 'Renderer QC is blocked')
    evidence = {}
    for code in MEDIA_CHECKS:
        rows = [row for row in report['findings'] if row['code'] == code]
        require(len(rows) == 1 and rows[0]['status'] == 'pass', f'Missing or failed renderer QC evidence: {code}')
        evidence[code] = rows[0]['evidence']
    frame_counts = evidence['FRAME_PTS']
    require(all(type(frame_counts.get(k)) is int and frame_counts[k] == frames for k in ('expected', 'decoded')),
            'Decoded frame count differs from the final manifest')
    drift = evidence['AV_ALIGNMENT'].get('difference_seconds')
    lufs, peak = (evidence['LOUDNESS'].get(k) for k in ('lufs', 'dbtp'))
    clipped = evidence['DECODED_CLIPPING'].get('count')
    require(finite(drift) and 0 <= drift <= policy['av_tolerance_seconds'], 'A/V sync drift exceeds policy')
    require(finite(lufs) and policy['lufs_min'] <= lufs <= policy['lufs_max'] and
            finite(peak) and peak <= policy['true_peak_max'], 'Decoded loudness or true peak exceeds policy')
    require(type(clipped) is int and clipped == 0, 'Decoded clipping or missing clipping evidence')
    require(not any(row['severity'] == 'error' and row['status'] != 'pass' for row in report['findings']),
            'Renderer QC has a blocking finding')
    return dict(width=1080, height=1920, video_codec='h264', audio_codec='aac',
                frames=frames, fps=FPS, duration_seconds=float(Fraction(frames, FPS)),
                av_drift_seconds=drift, lufs=lufs, true_peak_dbtp=peak, clipped_samples=clipped)


def check_metadata(metadata, kind):
    require(fields(metadata, METADATA), 'Invalid publishing metadata fields')
    title, description, tags = (metadata[k] for k in ('title', 'description', 'tags'))
    require(text(title) and len(title) <= 100 and title == title.strip() and
            not any(c in title for c in '<>\r\n\0'), 'Invalid publishing title')
    require(text(description) and len(description.encode('utf-8')) <= 5000 and
            not any(c in description for c in '<>\0'), 'Invalid publishing description')
    require(kind != 'fiction' or re.search(r'\bfiction(?:al)?\b', description, re.I),
            'Describe fictional releases as fiction')
    require(isinstance(tags, list) and len(tags) <= 15 and all(text(x) and x == x.strip() and
            not any(c in x for c in '\r\n\0') for x in tags), 'Invalid publishing tags')
    require(len({x.casefold() for x in tags}) == len(tags) and
            sum(len(x) + 2 * (' ' in x) for x in tags) + max(0, len(tags) - 1) <= 500,
            'Duplicate tags or tags exceed the publishing limit')
    require(isinstance(metadata['category_id'], str) and re.fullmatch(r'[1-9][0-9]{0,3}', metadata['category_id']) and
            metadata['language'] == 'en' and type(metadata['made_for_kids']) is bool,
            'Choose a category and audience for this English release')


def asset_inventory(manifest):
    artifacts = manifest['artifacts']
    dependencies = {path.replace('\\', '/'): value for path, value in manifest['dependencies'].items()}

    def sources(*names):
        entries = {p: h for p, h in dependencies.items() if PurePosixPath(p).name in names}
        require({PurePosixPath(p).name for p in entries} == set(names) and len(entries) == len(names),
                f'Incomplete or ambiguous source lineage: {", ".join(names)}')
        return entries

    voice = manifest['stages']['voice']['inputs']
    require(text(voice['voice']) and re.fullmatch(r'[a-f0-9]{40}', voice['model']['revision']),
            'Missing recorded narration model or voice identity')
    items = {
        'story': ('other', {'story': artifacts['story.json']}),
        'visual': ('visual', {'picture': artifacts['picture'],
                              'sources': sources('toon.js', 'chars.js', 'test_zero_scifi_scene.py')}),
        'narration': ('voice', {'narration': artifacts['narration.wav'], 'voice': voice['voice'],
                                 'model': voice['model']}),
        'music': ('music', {'score': artifacts['score.wav'], 'sources': sources('score.py')}),
        'effects': ('sfx', {'ambience': artifacts['ambience.wav'], 'foley': artifacts['foley.wav'],
                            'sources': sources('sfx.py', 'v74_audio.py')}),
        'fonts': ('font', {'picture': artifacts['picture'], 'browser': manifest['runtime']['chrome'],
                           'sources': sources('test_zero_scifi_scene.py', 'v74_picture.py')}),
    }
    return {name: dict(kind=kind, sha256=canonical(lineage), lineage=lineage)
            for name, (kind, lineage) in items.items()}


def check_refs(root, refs):
    require(isinstance(refs, list) and bool(refs), 'Provide rights or claim evidence')
    for ref in refs:
        if fields(ref, ('url',)):
            url = urlsplit(ref['url'])
            require(url.scheme == 'https' and url.hostname and not (url.username or url.password),
                    'Provide an HTTPS source URL without credentials')
        else:
            require(isinstance(ref, dict) and isinstance(ref.get('path'), str) and
                    PurePosixPath(ref['path']).as_posix() == ref['path'] and
                    not PurePosixPath(ref['path']).is_absolute() and not re.search(r'[:\\]', ref['path']) and
                    '..' not in PurePosixPath(ref['path']).parts, 'Provide a workspace-relative evidence path')
            verified(root, ref)


def check_assets(root, assets, inventory, description):
    require(isinstance(assets, list), 'Provide the manifest asset inventory')
    seen = set()
    for asset in assets:
        require(fields(asset, ('asset_id', 'kind', 'sha256', 'origin', 'license_or_permission',
                               'attribution', 'status', 'evidence')), 'Invalid asset evidence fields')
        name = asset['asset_id']
        require(isinstance(name, str) and name in inventory and name not in seen,
                'Missing, reused or unexpected asset evidence')
        seen.add(name)
        identity = inventory[name]
        require(asset['sha256'] == identity['sha256'] and asset['kind'] == identity['kind'],
                f'Asset evidence for {name} belongs to different inputs')
        require(asset['status'] == 'cleared' and text(asset['origin']) and
                text(asset['license_or_permission']), f'Rights are unresolved for {name}')
        require(isinstance(asset['attribution'], str) and asset['attribution'] in description,
                f'Required attribution for {name} is missing from the description')
        check_refs(root, asset['evidence'])
    require(seen == set(inventory), 'Missing asset rights evidence')


def make_template(binding, publishing, inventory, warning_ids):
    assets = [dict(asset_id=name, kind=asset['kind'], sha256=asset['sha256'], origin='',
                   license_or_permission='', attribution='', status='unresolved', evidence=[])
              for name, asset in inventory.items()]
    metadata = {k: publishing[k] for k in ('title', 'description', 'tags')}
    metadata.update(category_id='', language='en', made_for_kids=None)
    return dict(schema=1, **binding, content_kind=None, claims=[], metadata=metadata, assets=assets,
                synthetic_disclosure=dict(decision='unresolved', reason=''),
                review=dict(playback=dict.fromkeys(PLAYBACK, None), warnings=dict.fromkeys(warning_ids, None), notes=''))


def audit_release(episode, intake=None):
    """Compute a deterministic release report from current V7.6 and owner evidence."""
    status = reviewed_status(episode, episode.status(quality_required=True))
    require(status['next'] == 'ready_for_local_export' and not status.get('evidence_note'),
            'A verified local final and separate owner final approval are required')
    root = episode.root
    release_ref = status['run']['release']
    release_path = verified(root, release_ref)
    release = load(release_path)
    final = release['final']
    manifest = load(verified(root, final['manifest']))
    qc = load(verified(root, final['qc']))
    require(release_path == episode.dir / 'final' / final['manifest']['sha256'] / 'release.json' and
            all(release.get(k) == v for k, v in episode.hashes.items()) and
            release.get('status') == 'offline_ready_for_owner_final_review' and
            manifest['duration_frames'] == final['duration_frames'], 'Release manifest or revision changed')
    publishing = load(verified(root, release['publishing']))
    binding = dict(brief_sha256=episode.hashes['brief_sha256'], release_sha256=release_ref['sha256'],
                   final_manifest_sha256=final['manifest']['sha256'], final_media_sha256=final['media']['sha256'],
                   final_review_sha256=status['final_review_sha256'])
    policy = load(POLICY)
    policy_sha = canonical(dict(configuration=digest(POLICY), validator=digest(Path(__file__))))
    inventory = asset_inventory(manifest)
    warnings = {canonical(row): row for row in qc['findings'] if row['severity'] == 'warning' and row['status'] != 'pass'}
    findings = []

    def check(check_id, operation, *args):
        try:
            evidence = operation(*args)
        except (KeyError, TypeError, ValueError, OSError, AttributeError) as exc:
            findings.append(dict(check_id=check_id, severity='error', status='fail', message=str(exc)))
        else:
            findings.append(dict(check_id=check_id, severity='info', status='pass', evidence=evidence))

    check('MEDIA', check_media, qc, manifest['duration_frames'], binding['brief_sha256'], policy)
    check('CAPTIONS', check_captions, verified(root, release['captions']), manifest['duration_frames'])
    template = make_template(binding, publishing, inventory, warnings)
    if intake is not None:
        require(fields(intake, template) and type(intake['schema']) is int and intake['schema'] == 1 and
                all(intake[key] == value for key, value in binding.items()), 'Intake does not bind the exact release')
        check('METADATA', check_metadata, intake['metadata'], intake['content_kind'])
        description = intake['metadata'].get('description', '') if isinstance(intake['metadata'], dict) else ''
        check('RIGHTS', check_assets, root, intake['assets'], inventory, description)
        check('OWNER_REVIEW', check_review, root, intake, warnings)
    claim = media_claim(episode, binding['final_media_sha256'])
    if claim.exists():
        require(load(claim) == binding, 'Exact media already belongs to another release approval')
    decision = ('blocked' if any(row['status'] == 'fail' for row in findings) else
                'review_required' if intake is None else 'warn' if warnings else 'pass')
    return dict(schema=1, episode_id=episode.brief['id'], **binding, policy_sha256=policy_sha,
                intake_sha256=canonical(intake) if intake is not None else None,
                decision=decision, findings=findings, warnings=warnings, asset_inventory=inventory,
                renderer_qc=final['qc'], release=release_ref, media=final['media'],
                captions=release['captions'], publishing=release['publishing']), template


def check_review(root, intake, warnings):
    kind, claims, disclosure, review = (intake[k] for k in ('content_kind', 'claims', 'synthetic_disclosure', 'review'))
    require(kind in ('fiction', 'factual') and isinstance(claims, list) and bool(claims) == (kind == 'factual'),
            'Declare content kind and document claims for factual work')
    for claim in claims:
        require(fields(claim, ('claim', 'evidence')) and text(claim['claim']), 'Invalid factual claim entry')
        check_refs(root, claim['evidence'])
    require(fields(disclosure, ('decision', 'reason')) and disclosure['decision'] in ('required', 'not_required')
            and text(disclosure['reason']), 'Synthetic disclosure decision is unresolved')
    require(fields(review, ('playback', 'warnings', 'notes')) and isinstance(review['notes'], str) and
            fields(review['playback'], PLAYBACK) and all(v is True for v in review['playback'].values()),
            'Owner playback and packaging checks are incomplete')
    require(fields(review['warnings'], warnings) and all(
        fields(value, ('decision', 'reason')) and value['decision'] == 'accepted' and text(value['reason'])
        for value in review['warnings'].values()), 'Accept every exact renderer warning with a reason')


def media_claim(episode, media_sha256):
    path = episode.dir.parent.parent / '_release_media' / (media_sha256 + '.json')
    require(path.resolve() == path, 'Media claim path redirects outside its expected location')
    return path


def manifest_path(episode, report):
    path = (episode.dir / 'final' / report['final_manifest_sha256'] / 'release_qc' /
            report['policy_sha256'] / (report['intake_sha256'] + '.json'))
    require(path.resolve() == path, 'Release approval path redirects outside its expected location')
    return path


def claim_binding(report):
    keys = ('brief_sha256', 'release_sha256', 'final_manifest_sha256', 'final_media_sha256', 'final_review_sha256')
    return {key: report[key] for key in keys}


def approve_release(episode, intake, report_sha256, approver):
    """Record the exact audit, owner intake and approval before committing the media claim."""
    require(text(approver), 'An explicit owner reviewer is required')
    with episode_lock(episode.dir.parent.parent), episode_lock(episode.dir):
        report, _ = audit_release(episode, intake)
        require(report['decision'] in ('pass', 'warn') and canonical(report) == report_sha256,
                'The reviewed release report is blocked or its hash changed')
        path = manifest_path(episode, report)
        payload = dict(schema=1, report=report, intake=intake, report_sha256=report_sha256, approver=approver)
        if path.exists():
            approval = load(path)
            require(approval == dict(**payload, approved_at_utc=approval.get('approved_at_utc')) and
                    datetime.fromisoformat(approval['approved_at_utc']).utcoffset() == timezone.utc.utcoffset(None),
                    'Existing release approval differs')
        else:
            immutable(path, dict(**payload, approved_at_utc=utc()))
        immutable(media_claim(episode, report['final_media_sha256']), claim_binding(report))
        return path


def verified_publish_manifest(episode, path):
    """Resolve the exact local manifest and reverify eligibility for a future upload consumer."""
    path = Path(path).resolve()
    approval = load(path)
    report, _ = audit_release(episode, approval['intake'])
    require(fields(approval, ('schema', 'report', 'intake', 'report_sha256', 'approver', 'approved_at_utc')) and
            type(approval['schema']) is int and approval['schema'] == 1 and text(approval['approver']) and
            datetime.fromisoformat(approval['approved_at_utc']).utcoffset() == timezone.utc.utcoffset(None) and
            report['decision'] in ('pass', 'warn') and path == manifest_path(episode, report) and
            approval['report'] == report and approval['report_sha256'] == canonical(report),
            'Release approval or current eligibility evidence changed')
    require(load(media_claim(episode, report['final_media_sha256'])) == claim_binding(report),
            'The exact media claim is missing or changed')
    return approval
