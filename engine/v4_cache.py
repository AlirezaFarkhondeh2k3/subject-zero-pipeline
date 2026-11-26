"""Immutable builds, with a single atomic pointer per content key."""
import hashlib
import json
import os
import uuid
from contextlib import contextmanager
from pathlib import Path


def key(*parts):
    return hashlib.sha256(json.dumps(parts, sort_keys=True, allow_nan=False).encode()).hexdigest()


def digest(path):
    with path.open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def read(path):
    return json.loads(path.read_text(encoding='utf-8-sig'))


def save(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_name(uuid.uuid4().hex + '.tmp')
    temp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding='utf-8')
    os.replace(temp, path)


@contextmanager
def exclusive(root):
    import msvcrt
    root.mkdir(parents=True, exist_ok=True)
    with (root / 'writer.lock').open('a+b') as lock:
        lock.seek(0)
        try:
            msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
        except OSError as exc:
            raise RuntimeError('Another V4 writer is active.') from exc
        yield


class Asset:
    def __init__(self, root, stage, inputs, names):
        self.inputs = inputs
        self.folder = root / stage / key(stage, inputs)
        self.names = names

    def inspect(self):
        try:
            manifest = read(self.folder / 'ready.json')
            if (not isinstance(manifest['build'],str) or len(manifest['build']) != 32
                    or any(c not in '0123456789abcdef' for c in manifest['build'])):
                return 'corrupt', None
            build = self.folder / manifest['build']
            if set(manifest['files']) != set(self.names):
                return 'corrupt', None
            for name in self.names:
                if digest(build / name) != manifest['files'][name]:
                    return 'corrupt', None
            return 'ready', build
        except FileNotFoundError:
            return ('corrupt' if (self.folder / 'ready.json').exists() else 'missing'), None
        except (OSError, TypeError, ValueError, KeyError):
            return 'corrupt', None

    def get(self, build, validate=lambda folder: None):
        status, folder = self.inspect()
        if folder:
            return folder
        work = self.folder / uuid.uuid4().hex
        work.mkdir(parents=True)
        build(work)
        validate(work)
        hashes = {name: digest(work / name) for name in self.names}
        save(self.folder / 'ready.json', dict(inputs=self.inputs, build=work.name, files=hashes))
        return work


def scene_inputs(cfg, number, workflow, engine, revision=0):
    scene = cfg['scenes'][number - 1]
    style = cfg['visual_style']
    character = scene.get('character')
    if character is not None:
        if character != 'subject_zero':
            raise ValueError(f'Scene {number}: unknown character {character!r}')
        style += ', ' + Path(__file__).with_name('subject_zero.txt').read_text(encoding='utf-8').strip()
    return dict(workflow=workflow, engine=engine, seed=cfg.get('seed', 32178) + number,
                prompt=scene['prompt'], retry=scene.get('retry_prompt', scene['prompt']),
                style=style, attempts=cfg.get('motion_attempts', 3),
                revision=revision, detector=1, prompt_version=1)


def voice_inputs(cfg, scene, engine):
    return dict(engine=engine, text=scene['text'], voice=cfg.get('voice', 'am_michael'),
                speed=cfg.get('speed', 1.0), lang='a', device='cpu', sample_rate=24000)

