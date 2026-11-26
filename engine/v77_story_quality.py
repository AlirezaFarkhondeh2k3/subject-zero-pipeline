"""Pre-synthesis decisions from spoken evidence and approved episode history."""
from difflib import SequenceMatcher
from pathlib import Path
import re
import unicodedata

from v74_contract import ContractError, check, choice, fields, load, number, string
from v74_media import canonical


DIMENSIONS = (
    'hook_fidelity', 'character_goal', 'setting_entry', 'trigger_escalation',
    'causal_reveal', 'meaningful_ending', 'scene_continuity',
)
CRITICAL = ('character_goal', 'setting_entry', 'trigger_escalation', 'causal_reveal', 'meaningful_ending')
MOTIFS = ('trigger', 'mechanism', 'payoff')
LEGACY = Path(__file__).with_name('v77_legacy_approvals.json')
WORDS = re.compile(r"[^\W_]+(?:'[^\W_]+)*", re.UNICODE)


def words(text):
    return WORDS.findall(unicodedata.normalize('NFKC', text).casefold().replace('’', "'"))


def plot_key(plot):
    return tuple(tuple(words(plot[name])) for name in MOTIFS)


def prior_episodes(root, brief):
    """Use immutable approved revisions. Exclude alternatives of the same episode."""
    for path in sorted((Path(root) / 'output/episodes').glob('*/*/approvals/story.json')):
        revision = path.parent.parent
        if revision.parent.name == brief['id']:
            continue
        approval = load(path)
        previous = load(revision / 'brief.json')
        brief_hash = canonical(previous)
        check(brief_hash == revision.name == approval.get('brief_sha256')
              and previous['id'] == revision.parent.name,
              'BAD_REFERENCE', '/history', f'Approved brief differs from its revision: {revision}')
        plot = None
        if 'quality_sha256' in approval:
            report = load(revision / 'story_quality.json')
            check(canonical(report) == approval['quality_sha256'] and passing(report, brief_hash),
                  'BAD_REFERENCE', '/history', f'Approved story review changed: {revision}')
            plot = report['assessment']['plot']
        yield dict(id=previous['id'], brief_sha256=brief_hash, script=previous['script'], plot=plot)


def duplicate_matches(brief, references, plot=None):
    spoken = words(brief['script'])
    matches = []
    for reference in references:
        other = words(reference['script'])
        kinds = []
        similarity = 0.0
        if spoken == other:
            kinds.append('EXACT_NARRATION')
        elif min(len(spoken), len(other)) >= 24:
            similarity = SequenceMatcher(None, spoken, other, autojunk=False).ratio()
            if similarity >= 0.70:
                kinds.append('SIMILAR_NARRATION')
        if plot and reference.get('plot') and plot_key(plot) == plot_key(reference['plot']):
            kinds.append('SIMILAR_PLOT')
        if kinds:
            matches.append(dict(id=reference['id'], brief_sha256=reference['brief_sha256'],
                                kinds=kinds, narration_similarity=1.0 if 'EXACT_NARRATION' in kinds
                                else round(similarity, 3)))
    return matches


def validate_assessment(brief, review, brief_hash):
    fields(review, ('schema', 'brief_sha256', 'reviewer', 'confidence', 'scores', 'plot'), (), '/assessment')
    check(type(review['schema']) is int and review['schema'] == 1 and review['brief_sha256'] == brief_hash,
          'BAD_REFERENCE', '/assessment/brief_sha256', 'Assessment belongs to a different brief or schema')
    string(review['reviewer'], '/assessment/reviewer', 100)
    choice(review['confidence'], ('clear', 'uncertain'), '/assessment/confidence')
    fields(review['scores'], DIMENSIONS, (), '/assessment/scores')
    early = ' '.join(beat['text'] for beat in brief['beats'][:2])
    for name, finding in review['scores'].items():
        path = f'/assessment/scores/{name}'
        fields(finding, ('score', 'evidence', 'note'), (), path)
        number(finding['score'], [0, 2], path+'/score', integer=True)
        string(finding['note'], path+'/note', 500)
        evidence = finding['evidence']
        source = early if finding['score'] == 2 and name in ('character_goal', 'setting_entry') else brief['script']
        valid = isinstance(evidence, str) and len(evidence) <= 500 and (
            (not evidence and finding['score'] == 0) or (len(words(evidence)) >= 3 and evidence in source))
        check(valid, 'BAD_REFERENCE', path+'/evidence', 'Quote audible narration verbatim; use opening beats for full context credit')
    fields(review['plot'], MOTIFS, (), '/assessment/plot')
    for name in MOTIFS:
        string(review['plot'][name], '/assessment/plot/'+name, 100)
        check(len(words(review['plot'][name])) >= 2, 'INVALID_VALUE', '/assessment/plot/'+name,
              'Supply a short plot description without names or locations')


def evaluate(brief, references=(), assessment=None):
    """The caller supplies a structurally validated V7.6 brief."""
    brief_hash = canonical(brief)
    result = dict(schema=1, brief_sha256=brief_hash, narration_sha256=canonical(words(brief['script'])),
                  decision='REVISE', reasons=[], score=None, matches=[], assessment=None)
    reasons = result['reasons']
    references = list(references)
    result['matches'] = duplicate_matches(brief, references)
    if any('EXACT_NARRATION' in match['kinds'] for match in result['matches']):
        result.update(decision='REJECT')
        reasons.append('EXACT_DUPLICATE')
        return result
    if assessment is None:
        reasons.append('ASSESSMENT_REQUIRED')
    else:
        try:
            validate_assessment(brief, assessment, brief_hash)
        except ContractError as exc:
            reasons.append(f'ASSESSMENT_INVALID: {exc}')
        else:
            result['assessment'] = assessment
            result['matches'] = duplicate_matches(brief, references, assessment['plot'])
            scores = {name: finding['score'] for name, finding in assessment['scores'].items()}
            result['score'] = sum(scores.values())
            reasons.extend('MISSING_'+name.upper() for name, score in scores.items() if score == 0)
            if assessment['confidence'] == 'uncertain':
                reasons.append('SEMANTIC_REVIEW_REQUIRED')
            elif sum(scores[name] == 0 for name in CRITICAL) >= 2:
                result['decision'] = 'REJECT'
            if result['score'] < 11:
                reasons.append('BELOW_RUBRIC_THRESHOLD')
    if result['matches']:
        reasons.append('NEAR_DUPLICATE_REVIEW_REQUIRED')
    if not reasons:
        result['decision'] = 'PASS'
    return result


def passing(report, brief_hash):
    return isinstance(report, dict) and report.get('schema') == 1 and report.get('decision') == 'PASS' and (
        report.get('brief_sha256') == brief_hash and isinstance(report.get('assessment'), dict))


def legacy_approval(approval):
    return canonical(approval) == load(LEGACY).get(approval['brief_sha256'])
