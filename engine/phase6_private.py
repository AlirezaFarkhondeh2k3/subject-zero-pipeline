"""Validate approved finals and run the existing private upload journal per media hash."""
from contextlib import closing
import sqlite3

from phase6_schedule import CHANNEL_ID, DIGEST, need
from release_qc import check_metadata, verified_publish_manifest
from v74_contract import load
from v74_media import canonical
from v76_production import Episode, episode_lock, verified
from youtube_api import YouTube
from youtube_oauth import Vault, dpapi, refresh
from youtube_private import Upload, release_identity


def verify_portrait_lineage(root, intake, manifest):
    """Bind the custom picture treatment to its native clock and approved parent."""
    bundle = load(verified(root, intake['lineage']))
    if 'toon_shorts' in bundle:
        artifacts = manifest['artifacts']
        candidates = [short for short in bundle['toon_shorts']
                      if short.get('final', {}).get('media') == artifacts['media']]
        need(bundle['state'] == 'local_final_review' and len(candidates) == 1,
             'Expected one matching shared-style portrait final')
        short = candidates[0]
        portrait = short['final']
        parent = bundle['parent_final']
        final = load(verified(root, portrait['report']))
        preview = load(verified(root, short['preview']))
        parent_review = load(verified(root, parent['report']))
        verified(root, parent['media'])
        shots = {shot['id']: shot for shot in parent_review['clock']['shots']}
        spans = short['source_spans']
        need(bool(spans) and all(shots.get(span['id']) == span for span in spans)
             and all(a['end_frame'] == b['start_frame'] for a, b in zip(spans, spans[1:]))
             and parent_review['media'] == parent['media']
             and portrait['srt'] == artifacts['captions'] == final['srt']
             and portrait['media'] == final['media']
             and portrait['report'] == manifest['source_review'] == artifacts['qc']
             and final['reviewed_preview'] == short['preview']
             and final['clock'] == preview['clock']
             and final['format'] == preview['format'] == 'short'
             and intake['creative_approval']['media_sha256'] == portrait['media']['sha256'],
             'Shared-style portrait differs from its exact paired final review')
        return
    short = bundle['short']
    portrait = short['portrait_final']
    parent = bundle['parent_final']
    need(bundle['state'] == 'local_final_review' and bool(short['source_spans']) and
         portrait['media'] == manifest['artifacts']['media'] and
         portrait['srt'] == manifest['artifacts']['captions'] and
         portrait['report'] == manifest['source_review'] == manifest['artifacts']['qc'] and
         intake['creative_approval']['media_sha256'] == portrait['media']['sha256'],
         'Portrait release differs from its exact paired final review')
    verified(root, parent['media'])
    parent_review = load(verified(root, parent['report']))
    shots = {shot['id']: shot for shot in parent_review['clock']['shots']}
    need(parent_review['media'] == parent['media'] and
         all(shots.get(span['id']) == span for span in short['source_spans']),
         'Portrait source spans differ from the exact parent cut')
    report = load(verified(root, portrait['report']))
    preview = load(verified(root, short['portrait']['report']))
    need(report['reviewed_preview'] == short['portrait']['report'] and
         report['preview_base'] == preview['preview_base'] == short['candidate'] and
         report['frames'] == preview['frames'] == short['candidate']['duration_frames'] and
         report['mix'] == preview['mix'] and report['marks'] == preview['marks'],
         'Portrait release has a different native clock or mix')
    verified(root, short['candidate']['manifest'])
    verified(root, report['mix'])


def documentary_approval(root, path):
    receipt = load(path)
    need(receipt.get('decision') == 'eligible_for_separately_authorized_private_upload' and
         isinstance(receipt['approver'], str) and receipt['approver'].strip(),
         'Documentary requires an exact local owner approval')
    intake = load(verified(root, receipt['intake']))
    media = receipt['media']
    need(canonical(intake) == receipt['intake_sha256'] and intake['artifacts']['media'] == media and
         intake['schema'] == 1 and intake['settings']['initial_visibility'] == 'private' and
         intake['settings']['age_restricted'] is False and
         intake['settings']['made_for_kids'] is intake['metadata']['made_for_kids'] and
         intake['settings']['language'] == intake['metadata']['language'],
         'Documentary approval, media or private settings differ')
    manifest = load(verified(root, intake['manifest']))
    need(manifest['profile'] == 'final' and manifest['artifacts'] == intake['artifacts'],
         'Documentary final manifest differs from the reviewed media')
    if 'format' in intake:
        need(intake['format'] in ('documentary', 'portrait_short') and manifest.get('format') == intake['format'],
             'Factual release format differs from the final manifest')
        if intake['format'] == 'portrait_short':
            verify_portrait_lineage(root, intake, manifest)
    for entry in manifest['artifacts'].values():
        verified(root, entry)
    for entry in (intake['thumbnail']['upload'], intake['rights'], intake['factual_brief']):
        verified(root, entry)
    findings = load(root / manifest['artifacts']['qc']['path'])['findings']
    open_findings = [row for row in findings if row['status'] != 'pass']
    expected_warnings = sorted(row['code'] for row in open_findings)
    need(all(row['severity'] == 'warning' for row in open_findings) and
         sorted(row['code'] for row in intake['warnings']) == expected_warnings,
         'Documentary QC has blocking or unreviewed findings')
    check_metadata(intake['metadata'], 'factual')
    disclosure = intake['synthetic_disclosure']
    need(disclosure['decision'] in ('required', 'not_required') and disclosure['reason'].strip() and
         all(row['decision'] == 'accepted' and row['reason'].strip() for row in intake['warnings']),
         'Documentary rights, disclosure and warning review are required')
    return dict(report_sha256=receipt['intake_sha256'], intake=intake,
                report=dict(release_sha256=intake['manifest']['sha256'], media=media, final_media_sha256=media['sha256']))


def approved_media(root, manifest, confirmed_sha, short_brief):
    # Reject stale confirmation before walking the existing release evidence.
    key = 'report_sha256' if short_brief else 'intake_sha256'
    need(DIGEST.fullmatch(confirmed_sha) and load(manifest).get(key) == confirmed_sha,
         'Private upload requires separately authorized confirmation of the exact approval digest')
    if short_brief:
        episode = Episode(root, load(short_brief))
        with episode_lock(episode.dir):
            approval = verified_publish_manifest(episode, manifest)
    else:
        approval = documentary_approval(root, manifest)
    need(approval['report_sha256'] == confirmed_sha, 'Private upload approval changed during validation')
    return approval


def saved_private(location, media_sha):
    need(DIGEST.fullmatch(media_sha), 'Use an exact media hash to locate a private upload journal')
    journal = location / 'phase6-uploads' / (media_sha + '.sqlite3')
    if not journal.is_file():
        return None
    with closing(sqlite3.connect(journal.as_uri() + '?mode=ro', uri=True)) as db:
        db.row_factory = sqlite3.Row
        row = db.execute('''SELECT channel_id,media_sha256,report_sha256,release_sha256,size,state,offset,video_id,reconcile
                            FROM trial WHERE slot=1''').fetchone()
        return dict(row) if row else None


def attach_private(ledger, state, *, require_inventory=False):
    need(state is not None and state['state'] == 'verified', 'A verified private upload journal is required')
    registered = ledger.db.execute('SELECT report_sha256 FROM inventory WHERE media_sha256=?',
                                   (state['media_sha256'],)).fetchone()
    if registered:
        need(registered['report_sha256'] == state['report_sha256'], 'The inventory uses a different approval for this media')
        ledger.link_private(state)
        return True
    need(not require_inventory, 'Prepare the exact release package before linking its private upload')
    return False


def advance_private(root, ledger, location, approval, *, api_factory=None, retry_held=False, reverify=None,
                    studio_evidence=None):
    """Caller supplies an approved release and a separately authorized exact command."""
    media_ref = approval['report']['media']
    media_sha = approval['report']['final_media_sha256']
    need(DIGEST.fullmatch(media_sha) and media_ref['sha256'] == media_sha,
         'Private upload requires an exact media hash')
    need(not location.is_relative_to(root), 'Keep OAuth and resumable sessions outside the repository')
    with episode_lock(location):
        ledger.require_undelivered(media_sha, saved_private(location, media_sha), report_sha256=approval.get('report_sha256'))
        legacy = location / 'phase5.sqlite3'
        if legacy.is_file():
            with closing(sqlite3.connect(legacy.as_uri() + '?mode=ro', uri=True)) as db:
                need(not db.execute('SELECT 1 FROM trial WHERE channel_id=? AND (media_sha256=? OR release_sha256=?)',
                                    (CHANNEL_ID, media_sha, approval['report']['release_sha256'])).fetchone(),
                     'The private trial already owns this media or release')
        journal = location / 'phase6-uploads' / (media_sha + '.sqlite3')
        if reverify:
            need(journal.is_file(), 'Readback requires an existing private upload journal')
        media = verified(root, media_ref)
        journal.parent.mkdir(parents=True, exist_ok=True)
        with closing(sqlite3.connect(journal, isolation_level=None)) as db:
            upload = Upload(db, dpapi, lambda data: dpapi(data, decrypt=True))
            row = upload.status()
            if row['state'] != 'empty':
                need(all(row[key] == value for key, value in release_identity(approval, CHANNEL_ID).items()),
                     'The private upload journal already belongs to a different approval')
            if row['state'] != 'verified' or reverify:
                api = api_factory() if api_factory else YouTube(refresh(Vault(location / 'oauth.dpapi').load()))
                if reverify:
                    row = upload.reverify(approval, CHANNEL_ID, reverify, api, evidence=studio_evidence)
                else:
                    row = upload.advance(approval, media, CHANNEL_ID, api, retry_held=retry_held)
            if row['state'] == 'verified':
                row['inventory_linked'] = attach_private(ledger, row)
            return row
