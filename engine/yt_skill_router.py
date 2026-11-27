"""Select pinned YouTube editorial guidance and run the reviewed local utilities."""
from datetime import date, datetime
from hashlib import sha256
import json
from pathlib import Path
import re
import subprocess
import sys
from tempfile import TemporaryDirectory
from urllib.parse import parse_qs, urlsplit

from v4_cache import digest
from v74_contract import load
from v74_media import canonical
from v76_creative import SCORER_COMMIT, SCORER_TREE, score
from v76_production import immutable, immutable_text
from v76_retention import import_retention, metadata


ROUTES = {
    'idea-batch': {'yt-viral': ('research',), 'yt-plan': ('planning',)},
    'topic-research': {'yt-viral': ('source_notes',)},
    'story': {'yt-script': ('hooks',)},
    'creative-story': {'yt-script': ('hooks',), 'yt-retention': ('retention_plan',)},
    'release': {'yt-package': ('title_pairs',), 'yt-seo': ('release_brief',)},
    'production-qc': {'yt-edit': ('transcript',)},
    'analytics': {'yt-retention': ('retention', 'retention_options'), 'yt-audit': ('channel_snapshot',),
                  'yt-comment': ('comments',)},
    'long-form': {'yt-script': ('hooks',), 'yt-edit': ('transcript',), 'yt-chapters': ('transcript',),
                  'yt-package': ('title_pairs',), 'yt-seo': ('release_brief',)},
    'shorts-extraction': {'yt-shorts': ('parent_transcript',), 'yt-script': ('hooks',)},
}
FILES = {
    'yt-viral': ('yt-viral/swipe.py', 'yt-script/hooks.json'),
    'yt-package': ('yt-package/title.py',),
    'yt-edit': ('yt-edit/deadair.py',),
    'yt-chapters': ('yt-chapters/chapters.py', 'yt-edit/deadair.py'),
}


def check(condition, message):
    if not condition:
        raise ValueError(message)


class Checkout:
    def __init__(self, path):
        self.path = Path(path).resolve()
        result = self.git('rev-parse', 'HEAD', 'HEAD^{tree}').decode('ascii').splitlines()
        check(result == [SCORER_COMMIT, SCORER_TREE], 'The skill checkout is outside the reviewed pin')

    def git(self, *arguments):
        return subprocess.check_output(['git', '-C', str(self.path), *arguments], timeout=15, stderr=subprocess.PIPE)

    def blob(self, name):
        # Read the reviewed Git object, including helper dependencies, away from working-tree changes.
        return self.git('cat-file', 'blob', f'{SCORER_COMMIT}:skills/{name}')


def upstream(checkout, skill, data, suffix):
    with TemporaryDirectory() as location:
        work = Path(location)
        for name in FILES[skill]:
            path = work/name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(checkout.blob(name))
        source = work/('input'+suffix)
        source.write_bytes(data)
        tool = FILES[skill][0]
        args = [tool, source.name, '--json']
        if skill == 'yt-viral':
            args.extend(['--min', '2.0'])
        elif skill == 'yt-package':
            # Call the pinned linter once for differing title/thumbnail pairs. Input stays JSON data.
            args = ['-c', 'import json,runpy; f=runpy.run_path("yt-package/title.py")["check"]; '
                    'rows=json.load(open("input.json",encoding="utf8")); '
                    'print(json.dumps([f(r["title"],r.get("thumbnail_text")) for r in rows]))']
        output = subprocess.check_output([sys.executable, '-I', '-B', '-X', 'utf8', *args],
                                         cwd=work, timeout=25, stderr=subprocess.PIPE)
        return json.loads(output)


def transcript_input(path):
    suffix = path.suffix.lower()
    check(suffix in ('.srt', '.vtt', '.json'), 'Supply a timed SRT, VTT or Whisper segments JSON')
    data = path.read_bytes()
    if suffix == '.json':
        rows = json.loads(data)
        if isinstance(rows, list):
            rows = {'segments': rows}
        check(isinstance(rows, dict) and isinstance(rows.get('segments'), list), 'Missing timed transcript segments')
        data = json.dumps(rows).encode('utf-8')
    return data, suffix


def deterministic(checkout, name, path):
    if name == 'yt-plan':
        data = load(path)
        check(isinstance(data, dict) and type(data.get('available_minutes')) is int and data['available_minutes'] >= 0 and
              isinstance(data.get('candidates'), list), 'Supply available minutes and an ordered candidate batch')
        remaining, selected, deferred, seen = data['available_minutes'], [], [], set()
        for row in data['candidates']:
            check(isinstance(row, dict) and all(isinstance(row.get(k), str) and row[k].strip()
                  for k in ('id', 'title', 'format', 'promise')) and row['id'] not in seen and
                  isinstance(row.get('existing_assets'), list) and type(row.get('estimated_minutes')) is int and
                  row['estimated_minutes'] > 0, 'Planning needs unique candidates with format, promise, assets and minutes')
            seen.add(row['id'])
            if row['estimated_minutes'] <= remaining:
                selected.append(row)
                remaining -= row['estimated_minutes']
            else:
                deferred.append(row)
        return dict(selected=selected, deferred=deferred, available_minutes=data['available_minutes'],
                    unallocated_minutes=remaining, state='draft_owner_review_required')
    if name == 'yt-script':
        hooks = load(path)
        check(isinstance(hooks, list) and 1 <= len(hooks) <= 10 and
              all(isinstance(hook, str) and hook.strip() and hook.splitlines() == [hook] for hook in hooks),
              'Supply a JSON list of one-line hook candidates')
        return score({'hooks': hooks}, {}, checkout.path)['hook_scores']
    if name == 'yt-viral':
        source = load(path)
        check(isinstance(source, dict) and set(source) == {'videos', 'observed_at_utc', 'cohort'} and
              isinstance(source['videos'], list) and bool(source['videos']) and
              isinstance(source['observed_at_utc'], str) and isinstance(source['cohort'], str) and source['cohort'].strip(),
              'Supply dated public observations for one comparable cohort')
        check(datetime.fromisoformat(source['observed_at_utc']).utcoffset() is not None, 'Observation time needs an offset')
        rows, urls = [], set()
        for row in source['videos']:
            check(isinstance(row, dict) and {'channel', 'title', 'url', 'views', 'duration'} <= row.keys() and
                  all(isinstance(row[k], str) and row[k].strip() for k in ('channel', 'title', 'url')) and
                  type(row['views']) is int and row['views'] >= 0 and
                  type(row['duration']) in (int, float) and 0 < row['duration'] < 86400,
                  'An observation lacks a measured count or comparable video evidence')
            url = urlsplit(row['url'])
            check(url.scheme == 'https' and url.hostname in ('www.youtube.com', 'youtube.com', 'youtu.be') and
                  not (url.username or url.password), 'Use public YouTube video URLs')
            key = parse_qs(url.query).get('v', [''])[0] if url.path == '/watch' else url.path.rsplit('/', 1)[-1]
            check(re.fullmatch(r'[A-Za-z0-9_-]{11}', key) and key not in urls, 'Use distinct public YouTube video IDs')
            urls.add(key)
            rows.append(row)
        return upstream(checkout, name, json.dumps(rows).encode('utf-8'), '.json')
    if name == 'yt-package':
        rows = load(path)
        check(isinstance(rows, list) and 1 <= len(rows) <= 10 and all(isinstance(row, dict) and
              isinstance(row.get('title'), str) and row['title'].strip() and
              isinstance(row.get('thumbnail_text', ''), str) for row in rows), 'Supply title and thumbnail text pairs')
        result = upstream(checkout, name, json.dumps(rows).encode('utf-8'), '.json')
        check([item['title'] for item in result] == [row['title'].strip() for row in rows], 'Title results lost their source pairing')
        return result
    data, suffix = transcript_input(path)
    return upstream(checkout, name, data, suffix)


def route(root, checkout, stage, inputs, *, episode=None, binding=None):
    cache = root/'cache/youtube_skills'
    known = {role for needed in ROUTES[stage].values() for role in needed}
    check(inputs.keys() <= known, 'Unknown evidence role for this stage')
    files = {role: dict(path=str(path), sha256=digest(path)) for role, path in inputs.items()}
    results = []
    for name, needed in ROUTES[stage].items():
        missing = set(needed) - inputs.keys()
        if missing:
            results.append(dict(skill=name, state='skipped', missing=sorted(missing)))
            continue
        used = {key: files[key] for key in needed}
        guide = checkout.blob(f'{name}/SKILL.md')
        guide_sha = sha256(guide).hexdigest()
        guide_path = cache/'guides'/SCORER_COMMIT/(name+'.md')
        immutable_text(guide_path, guide.decode('utf-8-sig').replace('\r\n', '\n'))
        base = dict(skill=name, guide_sha256=guide_sha, guide=str(guide_path), inputs=used)
        try:
            if stage == 'topic-research':
                sources = load(inputs['source_notes'])
                check(isinstance(sources, dict) and isinstance(sources.get('observations'), list)
                      and sources['observations'] and isinstance(sources.get('ranking_status'), str)
                      and sources['ranking_status'].strip(), 'Supply public source notes and an explicit ranking status')
                date.fromisoformat(sources['observed_on'])
                for row in sources['observations']:
                    url = urlsplit(row['url'])
                    check(url.scheme == 'https' and url.hostname and not (url.username or url.password)
                          and isinstance(row['observation'], str) and row['observation'].strip(),
                          'Each source needs a public HTTPS URL and an observed fact')
                results.append(dict(**base, state='editorial_handoff', ai_used=False))
            elif stage == 'creative-story' and name == 'yt-retention':
                plan = load(inputs['retention_plan'])
                check(isinstance(plan, dict) and all(isinstance(plan.get(key), str) and plan[key].strip()
                      for key in ('opening', 'hypothesis', 'measurement')),
                      'Supply an opening, hypothesis and future measurement plan')
                results.append(dict(**base, state='editorial_handoff', ai_used=False))
            elif name == 'yt-retention':
                check(episode is not None, 'Retention routing requires the exact episode brief')
                options = load(inputs['retention_options'])
                check(isinstance(options, dict) and options.get('axis') in ('seconds', 'percent') and
                      options.get('unit') in ('ratio', 'percent') and type(options.get('fixture')) is bool and
                      isinstance(options.get('metadata', {}), dict) and options.get('metadata', {}).keys() <= {
                          'cohort', 'start_date', 'end_date', 'views', 'video_url', 'posted_date'},
                      'Retention needs explicit axis, unit, fixture flag and observation metadata')
                report = import_retention(episode, inputs['retention'], options['axis'], options['unit'],
                    options['fixture'], metadata(**options.get('metadata', {})), position_column=options.get('position_column'),
                    retention_column=options.get('retention_column'))
                results.append(dict(**base, state='advisory', output=report['path'],
                                    output_sha256=digest(Path(report['path'])), ai_used=False))
            elif name in FILES or name in ('yt-script', 'yt-plan'):
                source = inputs[needed[0]]
                key = canonical(dict(pin=SCORER_COMMIT, guide=guide_sha, skill=name, suffix=source.suffix.lower(),
                                     input=files[needed[0]]['sha256'], adapter=digest(Path(__file__))))
                path = cache/'results'/(key+'.json')
                if not path.is_file():
                    result = deterministic(checkout, name, source)
                    check(digest(source) == files[needed[0]]['sha256'], 'Evidence changed while scoring')
                    immutable(path, dict(key=key, result=result, result_sha256=canonical(result)))
                saved = load(path)
                check(saved['key'] == key and saved.get('result_sha256') == canonical(saved['result']),
                      'Cached tool result identity changed')
                results.append(dict(**base, state='advisory', output=str(path), output_sha256=digest(path), ai_used=False))
            else:
                results.append(dict(**base, state='editorial_handoff', ai_used=False))
        except (ValueError, TypeError, KeyError, OSError, subprocess.SubprocessError) as exc:
            detail = str(exc) if isinstance(exc, ValueError) else type(exc).__name__
            results.append(dict(**base, state='blocked_input', reason=detail, ai_used=False))
    report = dict(schema=1, stage=stage, pin=SCORER_COMMIT, tree=SCORER_TREE, binding=binding, results=results)
    scope = binding['brief_sha256'] if binding else 'batches'
    path = cache/'routes'/scope/(canonical(report)+'.json')
    immutable(path, report)
    return dict(report=report, path=str(path))


def record_contribution(root, route_path, skill, artifact, reviewer):
    cache = root/'cache/youtube_skills'
    route_path = route_path.resolve()
    report = load(route_path)
    binding = report.get('binding')
    check(isinstance(binding, dict) and isinstance(binding.get('brief_sha256'), str) and
          len(binding['brief_sha256']) == 64 and all(c in '0123456789abcdef' for c in binding['brief_sha256']),
          'A contribution requires a route bound to the exact episode brief')
    check(route_path == cache/'routes'/binding['brief_sha256']/(canonical(report)+'.json') and
          report['pin'] == SCORER_COMMIT, 'Contribution requires a verified local route record')
    items = [row for row in report['results'] if row['skill'] == skill and row['state'] in ('advisory', 'editorial_handoff')]
    check(len(items) == 1 and reviewer.strip(), 'Select a routed skill and the reviewer who accepted its contribution')
    if items[0].get('output') == str(artifact.resolve()) and 'output_sha256' in items[0]:
        check(digest(artifact) == items[0]['output_sha256'], 'The routed output changed before attribution')
    evidence = dict(schema=1, binding=binding, route_sha256=canonical(report), skill=skill, pin=SCORER_COMMIT,
                    artifact=dict(path=str(artifact.resolve()), sha256=digest(artifact)), reviewer=reviewer)
    path = cache/'contributions'/binding['brief_sha256']/(canonical(evidence)+'.json')
    immutable(path, evidence)
    return dict(contribution=evidence, path=str(path))


def record_creative(root, checkout, episode, review_path, route_paths, out):
    """Bind GPT/Codex editorial decisions to exact authored fields and routed evidence."""
    review = load(review_path)
    decisions = review.get('decisions')
    check(review.get('author') in ('GPT', 'Codex') and isinstance(decisions, list) and decisions,
          'Record a GPT or Codex author and at least one concrete editorial decision')
    binding = dict(episode_id=episode.brief['id'], brief_sha256=episode.hashes['brief_sha256'])
    cache = root/'cache/youtube_skills'
    available = {}
    for path in route_paths:
        report = load(path)
        stage = report['stage']
        route_binding = report['binding']
        scope = route_binding['brief_sha256'] if route_binding else 'batches'
        prior_analytics = stage == 'analytics' and route_binding is not None
        check((route_binding == binding or prior_analytics
               or (route_binding is None and stage in ('topic-research', 'idea-batch')))
              and (scope == 'batches' or re.fullmatch(r'[0-9a-f]{64}', scope))
              and path.resolve() == cache/'routes'/scope/(canonical(report)+'.json')
              and report['pin'] == SCORER_COMMIT and report['tree'] == SCORER_TREE,
              'Use a verified local route for this exact draft or a reusable research or idea batch')
        for item in report['results']:
            if item['state'] not in ('advisory', 'editorial_handoff') or (
                    prior_analytics and item['skill'] != 'yt-retention'):
                continue
            key = (stage, item['skill'])
            check(key not in available, 'Choose one routed result per stage and skill')
            available[key] = (item, route_binding)

    contributions = []
    for decision in decisions:
        stage, skill, pointer = (decision[key] for key in ('stage', 'skill', 'field'))
        guidance, effect = decision['guidance'], decision['effect']
        source = available.get((stage, skill))
        check(source is not None and all(isinstance(text, str) and text.strip() for text in (guidance, effect))
              and isinstance(pointer, str) and pointer.startswith('/'),
              'Each decision needs a routed skill, a brief field, guidance and a concrete effect')
        item, source_binding = source
        field = episode.brief
        for part in pointer[1:].split('/'):
            part = part.replace('~1', '/').replace('~0', '~')
            if isinstance(field, list):
                check(part.isdecimal() and int(part) < len(field), 'Unknown creative decision field')
                field = field[int(part)]
            else:
                check(isinstance(field, dict) and part in field, 'Unknown creative decision field')
                field = field[part]
        guide = checkout.blob(f'{skill}/SKILL.md')
        check(sha256(guide).hexdigest() == item['guide_sha256'], 'Pinned guide evidence changed')
        inputs = {}
        for role, entry in item['inputs'].items():
            path = Path(entry['path'])
            check(digest(path) == entry['sha256'], f'Routed input changed: {role}')
            data = load(path) if path.suffix.lower() == '.json' else None
            if role == 'hooks':
                check(data == episode.brief['hooks'], 'Routed hooks differ from the exact draft')
            if role == 'release_brief':
                check(canonical(data) == binding['brief_sha256'], 'Routed package differs from the exact draft')
            inputs[role] = canonical(data) if data is not None else entry['sha256']
        result_sha = None
        if 'output' in item:
            path = Path(item['output'])
            check(digest(path) == item['output_sha256'], 'Routed output changed')
            saved = load(path)
            if stage == 'analytics':
                options = load(Path(item['inputs']['retention_options']['path']))
                check(options['fixture'] is False and saved.get('data_kind') == 'owner_supplied_observation',
                      'Synthetic retention cannot support a creative decision')
                result = saved
            else:
                result = saved['result']
            if 'title_pairs' in inputs:
                rows = load(Path(item['inputs']['title_pairs']['path']))
                check(any(row['title'].strip() == episode.publishing['title'] for row in rows),
                      'The draft title was not routed for lint')
            result_sha = canonical(result)
        contributions.append(dict(**decision, field_sha256=canonical(field), guide_sha256=item['guide_sha256'],
                                  input_sha256=inputs, result_sha256=result_sha, source_binding=source_binding))
    evidence = dict(schema=1, state='draft_owner_review_required', author=review['author'], binding=binding,
                    pin=SCORER_COMMIT, tree=SCORER_TREE, review_sha256=canonical(review), contributions=contributions)
    immutable(out, evidence)
    return evidence
