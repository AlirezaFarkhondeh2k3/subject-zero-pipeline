"""Reuse the reviewed Apollo 12 artifacts and replace the accepted picture span."""
import json
from pathlib import Path

import documentary_cinematic_sample as proof
from documentary_prototype import ROOT, FPS, PREVIEW, chapter_story, master_clock, verified_candidate
from landscape_comparison import prepare_landscape_film
from v4_cache import Asset, digest, read
from v74_media import canonical, command
from v74_picture import compile_pose
from v75_runner import (
    inspect_asset, picture_code_identity, render_chunk_command, safe_retry, signatures,
    verify_picture, wrap_chunk,
)
from v76_production import verified

PROOF_SHA = 'redacted_historical_evidence'
PROOF_REPORT_SHA = 'redacted_historical_evidence'
BASELINE_MANIFEST_SHA = 'redacted_historical_evidence'


def revision_brief(doc):
    return {**doc, 'cinematic_revision': dict(baseline_manifest_sha256=BASELINE_MANIFEST_SHA,
                                               comparison_sha256=PROOF_SHA,
                                               comparison_report_sha256=PROOF_REPORT_SHA)}


class CinematicRevision:
    def __init__(self, doc):
        baseline = {k: v for k, v in doc.items() if k != 'cinematic_revision'}
        if revision_brief(baseline) != doc:
            raise ValueError('Unexpected cinematic revision identity')
        self.doc = baseline
        self.pointer, self.manifest = verified_candidate(baseline, 'preview')
        if self.pointer['sha256'] != BASELINE_MANIFEST_SHA:
            raise ValueError('Expected the exact reviewed Apollo 12 baseline')
        base = ROOT / 'cache/v75/runs' / baseline['id'] / canonical(baseline)
        self.journal = read(base / 'documentary-preview/run.json')
        completed = read(base / 'cinematic-proof/run.json')
        if (self.journal['state'] != 'complete' or self.journal['manifest'] != self.pointer
                or completed['state'] != 'complete'
                or completed['manifest']['sha256'] != PROOF_REPORT_SHA):
            raise ValueError('Baseline or proof journal differs from the reviewed snapshot')
        self.report = read(verified(ROOT, completed['manifest']))
        if (self.report['baseline'] != self.pointer
                or self.report['source_media'] != self.manifest['artifacts']['media']
                or self.report['proof']['sha256'] != PROOF_SHA):
            raise ValueError('Unexpected proof provenance')
        self.media = verified(ROOT, self.report['proof'])
        self.proof_inputs = completed['stages']['alternate-scene-pair']['inputs']
        if self.proof_inputs['code'] != signatures((Path(proof.__file__).name, proof.TREATMENT.name)):
            raise ValueError('Cinematic treatment code differs from the accepted proof')

    def stage(self, label):
        e = self.journal['stages'][label]
        asset = Asset(ROOT / 'cache/v75/assets', e['stage'], e['inputs'], e['names'])
        state, path = inspect_asset(asset, e['manifest'])
        if state != 'ready' or e['key'] != asset.folder.name:
            raise ValueError(f'Recorded baseline cache stage did not verify: {label}')
        return path

    def clocks(self):
        rows = []
        for chapter in self.doc['chapters']:
            path = self.stage('timeline:' + chapter['id'])
            rows.append((chapter, chapter_story(self.doc, chapter), path,
                         *(read(path / name) for name in ('timeline.json', 'cues.json', 'trace.json'))))
        return rows

    def proof_plan(self, node):
        _, story, data, cues, start, end, inputs = proof.inputs()
        for k in ('parent_start_frame', 'parent_end_frame', 'frames', 'selective_cues', 'contacts'):
            if inputs[k] != self.report[k]:
                raise ValueError(f'Proof clock or direction differs: {k}')
        js = proof.sample_script(data, cues, story)
        expected = self.proof_inputs
        if canonical(js) != expected['js'] or (start, end) != (expected['start'], expected['end']):
            raise ValueError('Reproduced scene plan differs from the reviewed proof')
        takes = [s for s in compile_pose(data, node)['shots'] if s['id'] in proof.SHOTS]
        return story, data, js, start, end, takes

    def check(self, node):
        clocks = self.clocks()
        clock, _ = master_clock((ch, data, cues) for ch, _, _, data, cues, _ in clocks)
        if clock != self.manifest['clock']:
            raise ValueError('Cached chapter clocks differ from the reviewed parent')
        self.stage('master-mix')
        _, _, _, start, end, _ = self.proof_plan(node)
        shots = [s['id'] for s in self.manifest['clock']['shots'] if s['id'] not in proof.SHOTS]
        for shot in shots:
            self.preview_part(shot)
        print(json.dumps(dict(revision_sha256=canonical(revision_brief(self.doc)),
                              baseline_frames=self.manifest['clock']['duration_frames'],
                              replacement_frames=end-start, reusable_preview_shots=shots), indent=2))

    def preview_part(self, shot):
        return self.stage('picture:' + shot) / 'picture.mp4'

    def replacement(self, run, profile, source, bench, node, size, rt, art, plan):
        story, data, js, start, end, _ = plan
        dimensions = f'{size[0]}x{size[1]}'
        if (self.proof_inputs['art'] != art
                or self.proof_inputs['picture_code'] != picture_code_identity()):
            raise ValueError('Scene runtime or installed artwork differs from the accepted proof')

        def build(path):
            out = path / 'picture.mp4'
            if profile == 'preview':
                if size != PREVIEW:
                    raise ValueError('Approved proof is the preview resolution only')
                command(['ffmpeg', '-nostdin', '-v', 'error', '-i', self.media, '-map', '0:v:0',
                         '-an', '-c:v', 'copy', out], path)
            else:
                film = prepare_landscape_film(source, path / 'film', data, story, size=size,
                                              treatments=proof.TREATMENT)
                (film / 'main.js').write_text(js, encoding='utf8')
                wrap_chunk(film, start, end)
                render_chunk_command([node, bench / 'core/render/video.mjs', film, '--size', dimensions,
                                      '--fps', str(FPS), '--workers', '1', '--out', out],
                                     bench, path / 'renderer.stderr.log')

        part = run.get('picture', 'picture:cinematic-pair',
                       dict(profile=profile, proof=PROOF_SHA, size=dimensions, start=start, end=end,
                            js=canonical(js), runtime=rt, art=art,
                            code=signatures((Path(__file__).name, Path(proof.__file__).name,
                                             proof.TREATMENT.name, 'landscape_comparison.py'))),
                       ('picture.mp4',), build, lambda p: verify_picture(p / 'picture.mp4', end-start, dimensions),
                       retry=safe_retry)
        return part / 'picture.mp4'
