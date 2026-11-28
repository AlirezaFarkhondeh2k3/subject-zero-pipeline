"""Validate documentary explanation beats and bind them to narration frames."""
from math import ceil

from v74_contract import norm


PHASES = ('reveal', 'action', 'result')


def validate_explanation(plan, scene, sources):
    if not isinstance(plan, dict) or plan.get('shot') != scene['id']:
        raise ValueError(f"{scene['id']}: explanation must refer to this shot")
    for field in ('question', 'claim', 'baseline', 'answer'):
        if not isinstance(plan.get(field), str) or not plan[field].strip():
            raise ValueError(f"{scene['id']}: explanation needs {field}")
    if plan.get('source') not in sources:
        raise ValueError(f"{scene['id']}: explanation source is absent from the shot evidence")
    steps = plan.get('steps')
    if not isinstance(steps, dict) or set(steps) not in (set(PHASES), {*PHASES, 'exit'}):
        raise ValueError(f"{scene['id']}: explanation needs reveal, action and result")
    words = [norm(word) for word in scene['text'].split()]
    indices = []
    for phase in (*PHASES, *(['exit'] if 'exit' in steps else [])):
        step = steps[phase]
        if not isinstance(step, dict) or any(not isinstance(step.get(k), str) or not step[k].strip()
                                             for k in ('cue', 'picture')):
            raise ValueError(f"{scene['id']}: {phase} needs a spoken cue and visible action")
        word = norm(step['cue'])
        if not word or words.count(word) != 1:
            raise ValueError(f"{scene['id']}: {phase} cue must uniquely identify a spoken word")
        indices.append(words.index(word))
    if indices != sorted(set(indices)):
        raise ValueError(f"{scene['id']}: explanation cues must follow narration order")


def explanation_frames(plan, shot, fps):
    """Return exact onset frames and an exclusive end for the completed result."""
    if plan['shot'] != shot['id']:
        raise ValueError(f"{shot['id']}: explanation clock is for a different shot")
    frames = {}
    for phase, step in plan['steps'].items():
        token = norm(step['cue'])
        rows = [(onset, origin) for word, onset, _, origin in shot['word_rows'] if norm(word) == token]
        if len(rows) != 1 or rows[0][1] != 'kokoro':
            raise ValueError(f"{shot['id']}: {phase} needs one native word onset")
        frames[phase] = ceil(rows[0][0] * fps)
    frames.setdefault('exit', shot['end_frame'])
    reveal, action, result, end = (frames[key] for key in (*PHASES, 'exit'))
    if not (shot['start_frame'] < reveal < action < result < end <= shot['end_frame']):
        raise ValueError(f"{shot['id']}: explanation frames are out of order or outside the shot")
    if min(action - reveal, result - action) < ceil(fps / 2) or end - result < ceil(fps * .75):
        raise ValueError(f"{shot['id']}: explanation needs two half-second steps and a 0.75-second result hold")
    return frames


def explanation_clock(plan, data):
    shot = next((shot for shot in data['shots'] if shot['id'] == plan['shot']), None)
    if shot is None:
        raise ValueError(f"{plan['shot']}: explanation shot is absent from the picture clock")
    return dict(shot=plan['shot'], **explanation_frames(plan, shot, data['fps']))
