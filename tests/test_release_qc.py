import copy
from pathlib import Path
import shutil
import subprocess
import unittest
from unittest.mock import patch

import test_v76_production as production_fixture
import v76_production as production
from v4_cache import digest, save
from v74_contract import load
from v74_media import canonical, file_entry
from v75_qc import POLICY_PATH as RENDERER_POLICY, check_media as renderer_media, finding, run
from v76_retention import final_review
import release_qc as qc


def media_qc(frames, warnings=False):
    evidence = {'FRAME_PTS': dict(expected=frames, decoded=frames),
                'AV_ALIGNMENT': dict(difference_seconds=0.0),
                'LOUDNESS': dict(lufs=-14.0, dbtp=-1.3), 'DECODED_CLIPPING': dict(count=0)}
    rows = [finding(code, True, code, evidence=evidence.get(code)) for code in qc.MEDIA_CHECKS]
    if warnings:
        rows.append(finding('STILLNESS_REVIEW', False, 'Review deliberate holds', severity='warning'))
    return dict(overall='warn' if warnings else 'pass', findings=rows)


class ReleaseQC(unittest.TestCase):
    def setUp(self):
        self.fixture = production_fixture.Gates()
        self.addCleanup(self.fixture.doCleanups)
        self.fixture.setUp()
        self.episode = self.fixture.e
        self.root = self.fixture.root
        self.warning = True
        dep_dir = self.root/'sources'
        dep_dir.mkdir()
        for name in ('toon.js', 'chars.js', 'test_zero_scifi_scene.py', 'score.py',
                     'sfx.py', 'v74_audio.py', 'v74_picture.py'):
            path = dep_dir/name
            path.write_text(name, encoding='utf-8')
            self.fixture.deps[path.relative_to(self.root).as_posix()] = digest(path)
        self.enterContext(patch.object(production, 'invoke_renderer', self.render))
        self.enterContext(patch.object(production, 'legacy_approval', return_value=True))

    def render(self, root, story, profile):
        code = self.fixture.render(root, story, profile)
        entry = self.fixture.latest[profile]
        path = root/entry['path']
        manifest = load(path)
        if 'stages' in manifest:
            return code
        voice = dict(voice='am_michael', model=dict(revision='a'*40))
        manifest.update(stages=dict(voice=dict(inputs=voice)), runtime=dict(chrome=['fixture']))
        save(path, manifest)
        self.fixture.latest[profile] = file_entry(path, root)
        report_path = path.with_name('qc.json')
        report = load(report_path)
        report.update(build_sha256=digest(path), **media_qc(manifest['duration_frames'], self.warning))
        save(report_path, report)
        return code

    def ready(self, approved=True):
        self.fixture.approve()
        status = self.episode.run()
        release = load(Path(status['release']))
        if approved:
            final_review(self.episode, release['final']['media']['sha256'])
        return release

    def filled_intake(self, template):
        intake = copy.deepcopy(template)
        intake.update(content_kind='fiction', synthetic_disclosure=dict(decision='required', reason='Fixture'))
        intake['metadata'].update(description='Fiction. Fixture attribution.', category_id='24', made_for_kids=False)
        evidence = self.root/'rights.txt'
        evidence.write_text('Synthetic fixture evidence', encoding='utf-8')
        for asset in intake['assets']:
            asset.update(status='cleared', origin='Fixture', license_or_permission='Fixture terms',
                         attribution='Fixture attribution.', evidence=[file_entry(evidence, self.root)])
        intake['review']['playback'] = dict.fromkeys(qc.PLAYBACK, True)
        intake['review']['warnings'] = {key: dict(decision='accepted', reason='Fixture playback passed')
                                        for key in template['review']['warnings']}
        return intake

    def test_clean_release_requires_explicit_independent_approval(self):
        self.warning = False
        self.ready()
        report, template = qc.audit_release(self.episode)
        self.assertEqual(report['decision'], 'review_required')
        intake = self.filled_intake(template)
        report, _ = qc.audit_release(self.episode, intake)
        self.assertEqual(report['decision'], 'pass')
        self.assertFalse(qc.manifest_path(self.episode, report).exists())
        with self.assertRaisesRegex(ValueError, 'hash changed'):
            qc.approve_release(self.episode, intake, '0'*64, 'owner')
        path = qc.approve_release(self.episode, intake, canonical(report), 'owner')
        self.assertEqual(qc.approve_release(self.episode, intake, canonical(report), 'owner'), path)
        self.assertEqual(qc.verified_publish_manifest(self.episode, path)['report'], report)
        claim = qc.media_claim(self.episode, report['final_media_sha256'])
        claim.unlink()
        with self.assertRaises(FileNotFoundError):
            qc.verified_publish_manifest(self.episode, path)
        self.assertEqual(qc.approve_release(self.episode, intake, canonical(report), 'owner'), path)
        self.assertEqual(qc.verified_publish_manifest(self.episode, path)['report'], report)

    def test_pending_rights_disclosure_and_every_exact_warning_block(self):
        self.ready()
        _, template = qc.audit_release(self.episode)
        valid = self.filled_intake(template)
        cases = (
            ('RIGHTS', lambda x: x['assets'][0].update(status='unresolved')),
            ('RIGHTS', lambda x: x['assets'].pop()),
            ('RIGHTS', lambda x: x['assets'].append(x['assets'][0])),
            ('RIGHTS', lambda x: x['assets'][0].update(sha256=x['assets'][1]['sha256'])),
            ('RIGHTS', lambda x: x['assets'][0].update(attribution='Missing required credit')),
            ('OWNER_REVIEW', lambda x: x['synthetic_disclosure'].update(decision='unresolved')),
            ('OWNER_REVIEW', lambda x: x['review']['warnings'].clear()),
            ('OWNER_REVIEW', lambda x: next(iter(x['review']['warnings'].values())).update(decision='revise')),
            ('OWNER_REVIEW', lambda x: x['review']['playback'].update(phone_captions=False)),
            ('OWNER_REVIEW', lambda x: x.update(content_kind='factual')),
            ('METADATA', lambda x: x['metadata'].update(description='Fiction ' + 'é'*2500)),
            ('METADATA', lambda x: x['metadata'].update(tags=['Same', 'same'])),
            ('METADATA', lambda x: x['metadata'].update(made_for_kids=None)),
        )
        for check_id, mutate in cases:
            with self.subTest(check_id=check_id, mutate=mutate):
                intake = copy.deepcopy(valid)
                mutate(intake)
                report, _ = qc.audit_release(self.episode, intake)
                self.assertEqual(report['decision'], 'blocked')
                self.assertIn(check_id, [f['check_id'] for f in report['findings'] if f['status'] == 'fail'])
        report, _ = qc.audit_release(self.episode, valid)
        self.assertEqual(report['decision'], 'warn')
        (self.root/'rights.txt').write_text('Changed rights evidence', encoding='utf-8')
        self.assertEqual(qc.audit_release(self.episode, valid)[0]['decision'], 'blocked')

    def test_foreign_review_duplicate_media_and_changed_policy(self):
        self.ready()
        _, template = qc.audit_release(self.episode)
        intake = self.filled_intake(template)
        with self.assertRaisesRegex(ValueError, 'bind the exact release'):
            qc.audit_release(self.episode, dict(intake, final_review_sha256='0'*64))
        report, _ = qc.audit_release(self.episode, intake)
        path = qc.approve_release(self.episode, intake, canonical(report), 'owner')
        claim = qc.media_claim(self.episode, report['final_media_sha256'])
        original = load(claim)
        save(claim, dict(original, brief_sha256='0'*64))
        with self.assertRaisesRegex(ValueError, 'belongs to another release'):
            qc.verified_publish_manifest(self.episode, path)
        save(claim, original)
        changed = self.root/'policy.json'
        save(changed, dict(load(qc.POLICY), av_tolerance_seconds=0.06))
        with patch.object(qc, 'POLICY', changed), self.assertRaisesRegex(ValueError, 'eligibility evidence changed'):
            qc.verified_publish_manifest(self.episode, path)

    def test_missing_local_approval_and_substituted_media(self):
        release = self.ready(approved=False)
        with self.assertRaisesRegex(ValueError, 'separate owner final approval'):
            qc.audit_release(self.episode)
        media = release['final']['media']
        final_review(self.episode, media['sha256'])
        (self.root/media['path']).write_bytes(b'changed')
        with self.assertRaisesRegex(ValueError, 'verified local final'):
            qc.audit_release(self.episode)

    def test_caption_structure_and_exact_duration(self):
        path = self.root/'subs.srt'
        path.write_text('1\n00:00:00,000 --> 00:00:01,000\nFirst\n\n2\n00:00:01,000 --> 00:00:02,000\nLast\n', encoding='utf8')
        good = path.read_text(encoding='utf8')
        self.assertEqual(qc.check_captions(path, 48), 2)
        for bad in (good.replace('02,000','02,001'), good.replace('01,000 --> 00:00:02','00,999 --> 00:00:02'),
                    good.replace('02,000','02.000'), good.replace('\n2\n','\n3\n')):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                path.write_text(bad, encoding='utf8')
                qc.check_captions(path, 48)

    def test_decode_measurements_and_historical_duration(self):
        policy = load(qc.POLICY)
        legacy = policy['legacy_brief_sha256'][1]
        frames = 834
        clean = media_qc(frames)
        self.assertEqual(qc.check_media(clean, frames, legacy, policy)['fps'], 24)
        with self.assertRaisesRegex(ValueError, 'duration'):
            qc.check_media(clean, frames, '0'*64, policy)
        cases = (('VIDEO_STREAM', 'status', 'fail'), ('FULL_DECODE', 'status', 'unavailable'),
                 ('AV_ALIGNMENT', 'evidence', dict(difference_seconds=0.066)),
                 ('DECODED_CLIPPING', 'evidence', dict(count=1)),
                 ('LOUDNESS', 'evidence', dict(lufs=-14, dbtp=-0.9)))
        for code, field, value in cases:
            with self.subTest(code=code), self.assertRaises(ValueError):
                bad = media_qc(frames)
                next(x for x in bad['findings'] if x['code'] == code)[field] = value
                qc.check_media(bad, frames, legacy, policy)

    @unittest.skipUnless(shutil.which('ffmpeg') and shutil.which('ffprobe'), 'FFmpeg required')
    def test_wrong_resolution_and_rate_fail_actual_renderer_evidence(self):
        duration_frames = 24
        timeline = self.root/'timeline.json'
        trace = self.root/'trace.json'
        save(timeline, dict(duration_frames=duration_frames))
        save(trace, dict(shots=[dict(frames=[{'dip': 1} for _ in range(duration_frames)])]))
        for size, fps in (('540x960', 24), ('1080x1920', 25)):
            with self.subTest(size=size, fps=fps):
                path = self.root/f'{fps}.mp4'
                run(['ffmpeg', '-nostdin', '-v', 'error', '-f', 'lavfi', '-i',
                     f'color=blue:size={size}:rate={fps}', '-f', 'lavfi', '-i',
                     'sine=frequency=440:sample_rate=48000', '-frames:v', str(duration_frames), '-t', '1',
                     '-c:v', 'libx264', '-preset', 'ultrafast', '-threads', '1', '-c:a', 'aac', '-ac', '2', path],
                    stdout=subprocess.DEVNULL)
                rows = renderer_media(path, {'timeline.json': timeline, 'trace.json': trace}, 'final', load(RENDERER_POLICY))
                stream = next(row for row in rows if row['code'] == 'VIDEO_STREAM')
                self.assertEqual(stream['status'], 'fail')
                report = media_qc(900)
                report['findings'][0] = stream
                with self.assertRaisesRegex(ValueError, 'VIDEO_STREAM'):
                    qc.check_media(report, 900, '0'*64, load(qc.POLICY))
