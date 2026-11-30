"""Start a detached local documentary batch from a reviewed Work revision."""
import argparse
from datetime import datetime, timezone
from pathlib import Path
import subprocess
import sys

from prepare_work_release import ROOT, accepted, bind_creative, require
from run_documentary_local import batch
from v74_media import file_entry


def dispatch(revision, paths, log, cover, preview, preview_sha, *, wait=False):
    creative, receipt = accepted(revision)
    bind_creative(creative, paths)
    batch(paths)
    require(bool(preview) == bool(preview_sha), 'Supply both the reviewed preview package and its SHA-256')
    command = [sys.executable, '-u', '-B', str(ROOT / 'tools/run_documentary_local.py'), str(paths[0])]
    for short in paths[1:]:
        command.extend(('--short', str(short)))
    if preview:
        require(file_entry(preview, ROOT)['sha256'] == preview_sha, 'Paired preview package differs from review')
        command.extend(('--final-from', str(preview)))
    if cover:
        command.extend(('--cover-artwork', str(cover)))
    log.parent.mkdir(parents=True, exist_ok=True)
    with log.open('a' if wait else 'x', encoding='utf-8') as output:
        output.write(f'Run started {datetime.now(timezone.utc).isoformat()}\n')
        output.write(f'Work receipt {receipt["sha256"]}\n')
        output.write(f'Paired preview {preview_sha or "pending"}\n')
        output.flush()
        if wait:
            return subprocess.run(command, cwd=ROOT, stdin=subprocess.DEVNULL, stdout=output,
                                  stderr=subprocess.STDOUT, check=False).returncode
        job = subprocess.Popen(command, cwd=ROOT, stdin=subprocess.DEVNULL, stdout=output,
                               stderr=subprocess.STDOUT,
                               creationflags=subprocess.DETACHED_PROCESS | subprocess.CREATE_NEW_PROCESS_GROUP)
    print(f'Detached Windows worker {job.pid}\nLog {log}')
    return 0


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('revision')
    parser.add_argument('briefs', nargs='+', type=Path)
    parser.add_argument('--log', required=True, type=Path)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument('--cover-artwork', type=Path)
    mode.add_argument('--final-from', type=Path)
    parser.add_argument('--preview-sha256')
    parser.add_argument('--wait', action='store_true', help='Keep the foreground task alive until the batch exits')
    args = parser.parse_args()
    try:
        sys.exit(dispatch(args.revision, [path.resolve() for path in args.briefs], args.log.resolve(),
                          args.cover_artwork, args.final_from, args.preview_sha256, wait=args.wait))
    except (KeyError, OSError, ValueError, RuntimeError) as exc:
        parser.exit(1, f'Local dispatch stopped: {exc}\n')
