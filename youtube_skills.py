"""Run one local stage of the pinned YouTube editorial skills."""
import argparse
import json
from pathlib import Path
import subprocess
import sys


ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT/'engine'))
from release_qc import verified_publish_manifest
from v74_contract import load
from v76_production import Episode
from yt_local_package import package
from yt_skill_router import Checkout, ROUTES, check, record_contribution, record_creative, route


def context(brief, manifest, required=False):
    if brief is None:
        check(manifest is None, 'A final manifest needs its exact episode brief')
        return None, None, None
    episode = Episode(ROOT, load(brief))
    if manifest is None and required:
        matches = list((episode.dir/'final').glob('*/release_qc/*/*.json'))
        check(len(matches) == 1, 'Specify the exact approved release manifest')
        manifest = matches[0]
    binding = dict(episode_id=episode.brief['id'], brief_sha256=episode.hashes['brief_sha256'])
    approval = None
    if manifest is not None:
        approval = verified_publish_manifest(episode, manifest)
        binding.update(report_sha256=approval['report_sha256'],
                       final_media_sha256=approval['report']['final_media_sha256'])
    return episode, approval, binding


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest='action', required=True)
    for action in ('run', 'package'):
        command = commands.add_parser(action)
        command.add_argument('--repo', type=Path, default=ROOT/'tools/youtube-agent-skill')
        command.add_argument('--brief', type=Path, required=action=='package')
        command.add_argument('--manifest', type=Path)
        if action == 'run':
            command.add_argument('stage', choices=ROUTES)
            command.add_argument('--input', action='append', default=[], metavar='ROLE=PATH')
        else:
            command.add_argument('--thumbnail', action='store_true')
            command.add_argument('--thumbnail-at', type=float)
    record = commands.add_parser('record', help='Record a reviewed contribution to an exact release')
    record.add_argument('--route', type=Path, required=True)
    record.add_argument('--skill', choices=sorted({name for stage in ROUTES.values() for name in stage}), required=True)
    record.add_argument('--artifact', type=Path, required=True)
    record.add_argument('--reviewer', required=True)
    creative = commands.add_parser('record-creative', help='Verify and save GPT/Codex decisions on an unapproved draft')
    creative.add_argument('--repo', type=Path, default=ROOT/'tools/youtube-agent-skill')
    creative.add_argument('--brief', type=Path, required=True)
    creative.add_argument('--review', type=Path, required=True)
    creative.add_argument('--route', type=Path, action='append', required=True)
    creative.add_argument('--out', type=Path, required=True)
    args = parser.parse_args(argv)
    try:
        if args.action == 'record':
            result = record_contribution(ROOT, args.route, args.skill, args.artifact, args.reviewer)
        elif args.action == 'record-creative':
            episode, _, _ = context(args.brief, None)
            result = record_creative(ROOT, Checkout(args.repo), episode, args.review, args.route, args.out)
        else:
            checkout = Checkout(args.repo)
            episode, approval, binding = context(args.brief, args.manifest, required=args.action=='package')
            if args.action == 'run':
                inputs = {}
                for item in args.input:
                    role, separator, path = item.partition('=')
                    check(separator and role and path and role not in inputs, 'Use a distinct ROLE=PATH input')
                    inputs[role] = Path(path).resolve()
                result = route(ROOT, checkout, args.stage, inputs, episode=episode, binding=binding)
            else:
                draft, titles = package(ROOT, episode, approval, args.thumbnail or args.thumbnail_at is not None,
                                        args.thumbnail_at)
                result = route(ROOT, checkout, 'release', {'title_pairs':titles, 'release_brief':draft},
                               episode=episode, binding=binding)
                result['package'] = str(draft)
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 2 if any(item['state']=='blocked_input' for item in result.get('report',{}).get('results',[])) else 0
    except (ValueError, TypeError, KeyError, OSError, RuntimeError, subprocess.SubprocessError) as error:
        print('SKILL_ROUTE_STOP:', error, file=sys.stderr)
        return 2


if __name__ == '__main__':
    sys.exit(main())
