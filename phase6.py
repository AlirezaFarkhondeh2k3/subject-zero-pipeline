"""Subject Zero release review, authorized private delivery and capacity evidence."""
import argparse
from contextlib import closing
from datetime import datetime, timezone
import json
from pathlib import Path
import sqlite3
import sys


ROOT = Path(__file__).resolve().parent
sys.path.insert(0,str(ROOT/'engine'))
from phase6_capacity import evaluate, history
from phase6_delivery import plan, verified_package
from phase6_private import advance_private, approved_media, attach_private, saved_private
from phase6_schedule import CHANNEL_ID, ReleaseLedger, need, require_channel
from v4_cache import digest
from v74_contract import load
from v74_media import canonical
from v75_qc import safe_path
from v76_production import verified
from youtube_api import APIError, YouTube
from youtube_oauth import Vault, authorize, desktop_client, user_data_dir
from youtube_skills import context
from yt_local_package import package
from yt_skill_router import Checkout, route


def prepare(ledger, brief, manifest, with_thumbnail, timestamp=None):
    episode, approval, binding = context(brief, manifest, required=True)
    checkout = Checkout(ROOT/'tools/youtube-agent-skill')
    # Only the approved release and its caption timeline enter these production stages.
    draft, pairs = package(ROOT, episode, approval, with_thumbnail or timestamp is not None, timestamp)
    release = route(ROOT, checkout, 'release', {'title_pairs':pairs,'release_brief':draft},
                    episode=episode,binding=binding)
    transcript = verified(ROOT,approval['report']['captions'])
    qc = route(ROOT, checkout, 'production-qc', {'transcript':transcript},episode=episode,binding=binding)
    runs = [release,qc]
    need(all(item['state']!='blocked_input' for run in runs for item in run['report']['results']),
         'A production skill had invalid or unverified inputs')
    report = approval['report']
    disclosure = approval['intake']['synthetic_disclosure']['decision']=='required'
    record = dict(channel_id=CHANNEL_ID, episode_id=episode.brief['id'], report_sha256=approval['report_sha256'],
                  brief_sha256=episode.hashes['brief_sha256'], release_sha256=report['release_sha256'],
                  disclosure_required=disclosure,
                  media_sha256=report['final_media_sha256'], package_sha256=canonical(load(draft)),
                  package_path=draft.relative_to(ROOT).as_posix(),
                  routes=[dict(path=Path(run['path']).relative_to(ROOT).as_posix(),sha256=digest(Path(run['path']))) for run in runs])
    ledger.register(record)
    return dict(inventory=record,delivery=plan(load(draft),report['release_sha256'],disclosure))


def verify_release(ledger, brief, manifest):
    episode, approval, binding = context(brief, manifest, required=True)
    row = ledger.db.execute('SELECT * FROM inventory WHERE report_sha256=?',(approval['report_sha256'],)).fetchone()
    need(row is not None, 'Prepare the exact approved report before verifying its package')
    record = json.loads(row['record'])
    release = approval['report']
    expected = dict(episode_id=episode.brief['id'], channel_id=CHANNEL_ID, brief_sha256=binding['brief_sha256'],
                    report_sha256=approval['report_sha256'], media_sha256=release['final_media_sha256'],
                    release_sha256=release['release_sha256'],
                    disclosure_required=approval['intake']['synthetic_disclosure']['decision']=='required',
                    package_sha256=row['package_sha256'])
    need(all(record.get(k)==v for k,v in expected.items()), 'Package binding differs from the approved release')
    delivery = verified_package(ROOT,record)
    need(delivery['caption_track']['artifact']['sha256']==release['captions']['sha256'],
         'Package caption track differs from the approved SRT')
    stages = {}
    expected_skills = {'release':{'yt-package','yt-seo'},'production-qc':{'yt-edit'}}
    for ref in record['routes']:
        path = safe_path(ROOT,ref['path'])
        need(digest(path)==ref['sha256'], 'Saved production route changed')
        report = load(path)
        need(report['binding']==binding and report['stage'] in expected_skills,
             'Production route differs from the exact release')
        active = {item['skill']:item['state'] for item in report['results'] if item['state'] in
                  ('advisory','editorial_handoff')}
        need(set(active)==expected_skills[report['stage']] and report['stage'] not in stages,
             'Production route is incomplete or duplicated')
        stages[report['stage']] = active
    need(stages.keys()==expected_skills.keys(), 'Release and production QC routes are required')
    return dict(state='verified_local_package',inventory=record,routes=stages,delivery=delivery,private_video_id=row['video_id'])


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    cmds = parser.add_subparsers(dest='action',required=True)
    cmds.add_parser('status')
    cmds.add_parser('pause')
    link = cmds.add_parser('link-private-upload', help='Link a verified upload journal after package preparation')
    link.add_argument('--media-sha256', required=True)
    auth = cmds.add_parser('authorize-upload', help='Authorize private delivery for the configured YouTube channel')
    auth.add_argument('--client', type=Path, required=True)
    private = cmds.add_parser('private-upload', help='Advance one separately authorized private upload')
    private.add_argument('--approval', type=Path, required=True)
    private.add_argument('--short-brief', type=Path, help='Required for a Short approval')
    private.add_argument('--authorize-approval-sha256', required=True,
                         help='Exact owner-authorized Short report digest or documentary intake digest')
    private.add_argument('--retry-held', action='store_true')
    private.add_argument('--reverify-video-id', help='Only read back the exact ID already saved in this upload journal')
    private.add_argument('--studio-evidence', type=Path, help='Fresh exact-ID disclosure evidence for reverification')
    add = cmds.add_parser('prepare-release')
    add.add_argument('brief',type=Path); add.add_argument('--manifest',type=Path)
    add.add_argument('--thumbnail',action='store_true'); add.add_argument('--thumbnail-at',type=float)
    verify = cmds.add_parser('verify-package')
    verify.add_argument('brief',type=Path); verify.add_argument('--manifest',type=Path)
    draft = cmds.add_parser('draft-batch'); draft.add_argument('input',type=Path)
    approve = cmds.add_parser('approve-batch'); approve.add_argument('--date',required=True)
    approve.add_argument('--batch-sha256',required=True); approve.add_argument('--reviewer',required=True)
    cancel = cmds.add_parser('cancel-slot'); cancel.add_argument('id',type=int)
    cap = cmds.add_parser('capacity'); cap.add_argument('--measurements',type=Path)
    args = parser.parse_args(argv)
    now = datetime.now(timezone.utc)
    try:
        if args.action=='capacity' and not args.measurements:
            print(json.dumps(history(ROOT),ensure_ascii=False,indent=2))
            return 0
        if args.action in ('authorize-upload', 'private-upload', 'link-private-upload'):
            require_channel()
            location = user_data_dir().resolve()
            need(not location.is_relative_to(ROOT), 'Keep YouTube credentials and journals outside the repository')
        if args.action == 'authorize-upload':
            client = args.client.resolve()
            need(not client.is_relative_to(ROOT), 'Keep the OAuth client file outside the repository')
            credentials, access = authorize(desktop_client(client))
            YouTube(access).channel(CHANNEL_ID)
            Vault(location / 'oauth.dpapi').save(credentials)
            print(json.dumps(dict(state='private_delivery_authorized', channel_id=CHANNEL_ID)))
            return 0
        directory = ROOT/'cache/phase6'
        directory.mkdir(parents=True,exist_ok=True)
        with closing(sqlite3.connect(directory/'releases.sqlite3',isolation_level=None)) as db:
            ledger = ReleaseLedger(db)
            if args.action=='prepare-release':
                result = prepare(ledger,args.brief,args.manifest,args.thumbnail,args.thumbnail_at)
            elif args.action=='verify-package':
                result = verify_release(ledger,args.brief,args.manifest)
            elif args.action=='private-upload':
                need(not args.studio_evidence or args.reverify_video_id, 'Studio evidence is only used for readback')
                approval = approved_media(ROOT, args.approval, args.authorize_approval_sha256, args.short_brief)
                evidence = load(args.studio_evidence) if args.studio_evidence else None
                result = advance_private(ROOT, ledger, location, approval,
                                         retry_held=args.retry_held, reverify=args.reverify_video_id,
                                         studio_evidence=evidence)
            elif args.action=='draft-batch':
                result = ledger.store_draft(load(args.input),now)
            elif args.action=='capacity':
                data = load(args.measurements)
                inventory = [json.loads(row[0]) for row in db.execute('SELECT record FROM inventory')]
                releases = {row['episode_id']: row for row in inventory}
                need(isinstance(data['approvals'],dict) and all(
                    episode_id in releases and releases[episode_id]['report_sha256']==report
                    for episode_id,report in data['approvals'].items()), 'Trial revisions must match verified release reports')
                approved = [releases[episode_id]['brief_sha256'] for episode_id in data['approvals']]
                prior = {row['brief_sha256']: releases[row['episode_id']]['brief_sha256']
                         for row in history(ROOT)['attempts'] if row['episode_id'] in data['approvals']}
                result = evaluate(data['attempts'],approved,data['serial_minutes'],data['review_minutes'],
                                  prior_revisions=prior)
            else:
                if args.action=='pause':
                    ledger.pause()
                if args.action=='approve-batch':
                    ledger.review(args.date,args.batch_sha256,args.reviewer,now)
                if args.action=='cancel-slot':
                    ledger.cancel(args.id)
                if args.action=='link-private-upload':
                    journal = saved_private(location, args.media_sha256)
                    need(journal is not None and journal['media_sha256'] == args.media_sha256,
                         'The exact private upload journal is unavailable')
                    attach_private(ledger, journal, require_inventory=True)
                result = ledger.status()
            print(json.dumps(dict(public_publishing_enabled=False,result=result),ensure_ascii=False,indent=2))
            if args.action=='private-upload' and result['state'] not in ('uploading', 'processing', 'verified'):
                return 2
        return 0
    except APIError as error:
        print('PHASE6_STOP:', error.code, file=sys.stderr)
        return 2
    except (OSError,ValueError,RuntimeError,sqlite3.Error,KeyError,TypeError) as error:
        print('PHASE6_STOP:',error,file=sys.stderr)
        return 2


if __name__=='__main__':
    sys.exit(main())
