"""CPU-only, owned Ollama benchmark. Requires the existing base Conda psutil."""
from __future__ import annotations

import argparse
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import socket
import sys
import time
from urllib.error import HTTPError, URLError
from urllib.request import ProxyHandler, Request, build_opener

import psutil

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / 'engine'))
from v4_cache import digest, exclusive, read, save
from v74_contract import ContractError, norm
from v75_safety import OwnedJob, SafetyStop, Telemetry, parse_temperature, run_smi
from v76_creative import compile_brief

GIB = 1024 ** 3
HOST = '127.0.0.1:11439'
CLIENT = build_opener(ProxyHandler({}))
FIXTURES = ROOT / 'stories/fixtures/story_quality/model_cases.json'
OPTIONS = {'num_ctx': 2048, 'num_predict': 320, 'seed': 42, 'temperature': 0,
           'num_gpu': 0, 'num_thread': 2}
MODELS = ('deepseek-coder:latest', 'qwen3.5:4b', 'qwen3.5:9b', 'deepseek-r1:8b', 'llama3:latest')
SCENE = {'type': 'object', 'additionalProperties': False,
         'properties': {'text': {'type': 'string'},
                        'environment': {'enum': ['bunker', 'forest', 'station']},
                        'prop': {'enum': ['none', 'monitor', 'board']}},
         'required': ['text', 'environment', 'prop']}
FORMAT = {'type': 'object', 'additionalProperties': False,
          'properties': {'title': {'type': 'string'}, 'description': {'type': 'string'},
                         'scenes': {'type': 'array', 'items': SCENE, 'minItems': 3, 'maxItems': 3}},
          'required': ['title', 'description', 'scenes']}
SYSTEM = ('Write clear English narration in second person for fiction and plain documentary prose for factual cases. '
          'Return JSON with title, description and exactly three scenes, each with text (one or two sentences, '
          '15–35 spoken words), environment (bunker, forest, or station), and prop (none, monitor, or board). '
          'Keep the prompt’s setting through all scenes. Label the content as fiction or a simulated documentary '
          'in the description as appropriate. Ensure the narration alone carries the context and payoff.')


def request(path, body=None, timeout=5):
    data = json.dumps(body).encode() if body is not None else None
    req = Request(f'http://{HOST}{path}', data, {'Content-Type': 'application/json'})
    with CLIENT.open(req, timeout=timeout) as reply:
        return json.load(reply)


def check_structure(content):
    data = json.loads(content)
    if not isinstance(data, dict) or set(data) != set(FORMAT['required']):
        raise ValueError('Missing or unexpected output fields')
    raw = data['scenes']
    if not isinstance(raw, list) or len(raw) != 3:
        raise ValueError('Expected exactly three scenes')
    beats = []
    for i, scene in enumerate(raw):
        if not isinstance(scene, dict) or set(scene) != set(SCENE['required']):
            raise ValueError('Missing or unexpected scene fields')
        if scene['environment'] not in SCENE['properties']['environment']['enum']:
            raise ValueError('Unsupported environment')
        prop = scene['prop']
        if prop not in SCENE['properties']['prop']['enum'] or not isinstance(scene['text'], str):
            raise ValueError('Unsupported prop or narration type')
        tokens = [norm(w) for w in scene['text'].split()]
        counts = Counter(tokens)
        cue = next((w for w in tokens if w and counts[w] == 1), None)
        if not cue:
            raise ValueError('Missing unique timing cue')
        prop_id = 'evidence_' + prop
        objs = [] if prop == 'none' else [{'id': prop_id, 'type': prop, 'slot': 'clue', 'lines': ['CHECK']}]
        reqs = [{'id': 'show_actor', 'kind': 'show_actor', 'actor': 'zero'}]
        if objs:
            reqs.append({'id': 'show_clue', 'kind': 'show_object', 'object': prop_id})
        beats.append(dict(id=f'scene_{i}', text=scene['text'], action_word=cue, hit_word=cue,
                          direction=dict(template='establish', environment=scene['environment'],
                                         participants=[{'id': 'zero', 'slot': 'center'}], objects=objs, events=[]),
                          requirements=reqs))
    hook = ' '.join(beats[0]['text'].split(' ')[:6])
    brief = dict(schema=2, id='benchmark_probe', title=data['title'],
                 script=' '.join(b['text'] for b in beats), selected_hook=hook,
                 hooks=[hook, 'What woke the station?', 'The warning arrived early.',
                        'The record is incomplete.', 'The log missed one detail.'], beats=beats,
                 publishing=dict(title=data['title'], description=data['description'], tags=[],
                                 cover_brief='Show the setting and the central clue.'))
    compile_brief(brief)


def resource_sample(telemetry, job=None):
    memory = psutil.virtual_memory()
    ac = psutil.sensors_battery()
    if ac is None or not ac.power_plugged:
        raise SafetyStop('AC power could not be verified')
    telemetry.check_idle()
    temperature, vram = run_smi(telemetry.exe, '-i', telemetry.uuid,
                                '--query-gpu=temperature.gpu,memory.used',
                                '--format=csv,noheader,nounits').split(',')
    temperature = parse_temperature(temperature)
    if temperature >= 74.0 or memory.available < 0.95 * GIB:
        raise SafetyStop('Benchmark temperature or physical memory guard reached')
    rss = 0
    if job:
        parent = psutil.Process(job.pi.dwProcessId)
        for process in [parent, *parent.children(recursive=True)]:
            try:
                rss += process.memory_info().rss
            except psutil.NoSuchProcess:
                continue
    return {'ram_available_gib': round(memory.available / GIB, 3),
            'ollama_tree_rss_gib': round(rss / GIB, 3),
            'gpu_c': temperature, 'gpu_used_mib': int(vram.strip())}


def run_case(executor, model, case, telemetry, job, start_sample):
    began = time.monotonic()
    future = executor.submit(request, '/api/chat', {
        'model': model, 'stream': False, 'think': False, 'keep_alive': 0,
        'format': FORMAT, 'options': OPTIONS,
        'messages': [{'role': 'system', 'content': SYSTEM}, {'role': 'user', 'content': case['prompt']}],
    }, 100)
    samples = [start_sample]
    while not future.done():
        if time.monotonic() - began > 105:
            raise SafetyStop('Generation exceeded the benchmark hard timeout')
        samples.append(resource_sample(telemetry, job))
        if samples[-1]['gpu_used_mib'] > start_sample['gpu_used_mib'] + 256:
            raise SafetyStop('Unexpected GPU VRAM growth during CPU-only benchmark')
        time.sleep(0.65)
    elapsed = time.monotonic() - began
    row = dict(model=model, case=case['id'], kind=case['kind'],
               observed_seconds=round(elapsed, 3), samples=len(samples),
               peak_rss_gib=max(s['ollama_tree_rss_gib'] for s in samples),
               min_available_gib=min(s['ram_available_gib'] for s in samples),
               peak_gpu_c=max(s['gpu_c'] for s in samples),
               peak_vram_mib=max(s['gpu_used_mib'] for s in samples), structured=False)
    try:
        reply = future.result()
        row.update(content=reply['message']['content'], done_reason=reply.get('done_reason'),
                   server_seconds=round(reply['total_duration'] / 1e9, 3), output_tokens=reply.get('eval_count'))
        check_structure(row['content'])
        row['structured'] = True
    except HTTPError as exc:
        row['error'] = f'HTTP {exc.code}: '+exc.read(300).decode(errors='replace')
    except (URLError, TimeoutError, ValueError, TypeError, KeyError, ContractError) as exc:
        row['error'] = str(exc)
    return row


def benchmark(ollama, store, output, models):
    if os.name != 'nt' or not ollama.is_file() or not store.is_dir():
        raise SafetyStop('Windows, an existing Ollama executable and its local model directory are required')
    with exclusive(ROOT / 'cache/v74'):
        with socket.socket() as probe:
            if probe.connect_ex(('127.0.0.1', 11439)) == 0:
                raise SafetyStop('The benchmark port is already in use')
        busy = ('ollama', 'llama-server', 'ffmpeg', 'comfy', 'ace-step')
        render_markers = ('render_v7', 'render_snow_globe', 'video.mjs', 'generate_short', 'comfyui', 'produce.py')
        for p in psutil.process_iter(['name', 'cmdline']):
            name = (p.info['name'] or '').lower()
            args = ' '.join(p.info['cmdline'] or []).lower()
            if name.startswith(busy) or (name in ('python.exe', 'node.exe')
                                         and any(marker in args for marker in render_markers)):
                raise SafetyStop(f'A model or media process is active: {name} ({p.pid})')
        telemetry = Telemetry()
        telemetry.preflight()
        initial = resource_sample(telemetry)
        os.environ.update(OLLAMA_MODELS=str(store), OLLAMA_HOST=HOST, OLLAMA_NO_CLOUD='1', OLLAMA_NOPRUNE='1',
                          OLLAMA_NUM_PARALLEL='1', OLLAMA_MAX_LOADED_MODELS='1',
                          CUDA_VISIBLE_DEVICES='-1', GGML_VK_VISIBLE_DEVICES='-1', OLLAMA_VULKAN='0')
        cases = read(FIXTURES)['cases']
        result = dict(schema=1, fixtures_sha256=digest(FIXTURES),
                      started_at=datetime.now(timezone.utc).isoformat(), options=OPTIONS,
                      initial=initial, installed=[], cases=[], skipped=[])
        save(output, result)
        with ThreadPoolExecutor(max_workers=1) as executor, OwnedJob([ollama, 'serve'], ROOT) as job:
            try:
                startup_error = None
                for _ in range(30):
                    try:
                        result['ollama_version'] = request('/api/version')['version']
                        break
                    except URLError as exc:
                        startup_error = exc
                        if job.wait(0) is not None:
                            raise SafetyStop('Owned Ollama server exited before becoming ready')
                        time.sleep(0.2)
                else:
                    raise SafetyStop(f'Owned Ollama server was unavailable: {startup_error}')
                installed = {m['name']: m for m in request('/api/tags')['models']}
                result['installed'] = [{'model': name, 'digest': m['digest'], 'size': m['size']}
                                       for name, m in sorted(installed.items())]
                for model in models:
                    baseline = resource_sample(telemetry, job)
                    size = installed.get(model, {}).get('size')
                    needed = round(size / GIB + 1.475, 3) if size is not None else None
                    if needed is None or baseline['ram_available_gib'] < needed:
                        row = dict(model=model, required_gib=needed, available_gib=baseline['ram_available_gib'],
                                   reason='not installed' if needed is None else 'CPU memory headroom refused')
                        result['skipped'].append(row)
                        print(json.dumps(row), flush=True)
                        save(output, result)
                        continue
                    for case in cases:
                        row = run_case(executor, model, case, telemetry, job, resource_sample(telemetry, job))
                        result['cases'].append(row)
                        save(output, result)
                        print(json.dumps({k: v for k, v in row.items() if k != 'content'}), flush=True)
                result['complete'] = True
            except (SafetyStop, OSError, ValueError, psutil.Error) as exc:
                result['safety_stop'] = str(exc)
                raise
            finally:
                save(output, result)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--ollama', type=Path, required=True)
    parser.add_argument('--models-dir', type=Path, default=Path.home() / '.ollama/models')
    parser.add_argument('--out', type=Path, required=True)
    parser.add_argument('models', nargs='*', default=MODELS)
    args = parser.parse_args()
    try:
        if args.out.exists():
            raise ValueError('Choose a new benchmark output path')
        benchmark(args.ollama.resolve(), args.models_dir.resolve(), args.out, args.models)
    except (SafetyStop, OSError, ValueError, psutil.Error) as exc:
        print(f'BENCHMARK_STOP: {exc}', file=sys.stderr)
        sys.exit(3)
