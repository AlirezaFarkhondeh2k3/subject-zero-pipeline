# V7.5B — Verified resume and scene caching

## Install and owner gate

Apply the overlay to the approved V7.5A workspace (`C:/video-project`). No new dependencies. Existing V7.4 previews, audio assets and earlier scripts are preserved. The V7.4 entry point now routes media modes through `v75_runner.py` inside the same Windows Job Object and GPU guard. 82°C maximum, 10-second startup telemetry timeout, 1.5-second live telemetry timeout and one software-rendering worker remain unchanged.

From Anaconda Prompt:

```bat
cd /d "C:/video-project"
conda activate voiceover
powershell -NoProfile -Command "Expand-Archive -LiteralPath 'V75B_update.zip' -DestinationPath '.' -Force"
python -B -m unittest discover -s tests -p "test_v74*.py" -v
python -B -m unittest discover -s tests -p "test_v75*.py" -v
python -B engine\v75_safety.py --self-test
python -B engine\render_v74.py stories\fixtures\v74c_signal.json --preview --resume
```

Expected: 48 V7.4 tests, 12 QC tests and 18 recovery tests (78 total). Stop the first preview with Ctrl+C **after** a second or later `STAGE picture:<scene>: missing; building` appears and the new scene is rendering. Do not close Windows or kill unrelated processes. Then:

```bat
python -B engine\render_v74.py stories\fixtures\v74c_signal.json --preview --status
python -B engine\render_v74.py stories\fixtures\v74c_signal.json --preview --resume
python -B engine\render_v74.py stories\fixtures\v74c_signal.json --preview --resume
```

The first resume should report previously finished stages/chunks as `reused`, and build the incomplete scene and remaining stages. The final unchanged run should report all stages and QC reused and the same candidate path. Review the new video, its QC report, continuous sound, cuts and captions. Warnings require owner judgment. Do not approve a QC failure. A thermal stop requires cooling and a new safety check before retry.

## Stages

Content-addressed immutable generations under `cache/v75/assets/<stage>/<key>/<generation>/`. Stage pointers (`ready.json`) store exact expected inputs and member SHA-256 digests. Run journal under `cache/v75/runs/<story>/<production>/<profile>/run.json`. `--status` checks recorded generations without GPU telemetry or rendering; it does not promise current source keys still match. On the next render, dependencies and input keys are recomputed. Never edit or delete cache files during rendering.

- Voice: full joined text, voice, speed, selected local Kokoro snapshot and package/source identity. Raw 48 kHz NPY and rows reusable across story IDs/profiles. Snapshot revision, size/mtime for large model file, hash of smaller files; offline only. If snapshot identification fails, verify `HF_HOME` / `HF_HUB_CACHE`; do not download a new model.
- Timeline: exact raw artifacts, validated story, resolver/pose source identities and Node version. Contains timeline, trace, cues, padded voice and statistics.
- Mix: existing whole-episode sound generation, exact timeline, trace and padded voice hashes, sources and library identities. The current approved mixer seeds effects from the entire timeline. A visual-only edit can therefore legitimately invalidate the mix; do not change the seed merely to increase cache hits.
- Picture: one scene per chunk, with absolute frame indices and the original caption wrapper. Key includes resolved shot, pose trace, outgoing dip dependency, global film data, intersecting caption intervals, impact words, profile, renderer and runtime identities. The film is still prepared with the full data/cues; wrapper limits sampled frames only. An edit to one scene can reuse other scenes when their actual input keys stay identical. Timing, global duration or impact words changes may invalidate many chunks. First render can be slower because each chunk starts a browser; resume is the improvement.
- Join: explicit frame-derived segment durations and stream-copy concat; verify frame count, dimensions, rates, PTS and complete decode before committing. Never concatenate separately mixed audio.
- Mux: exact joined picture and mix digests, approved AAC loudness and encoding parameters.
- QC: new manifest-bound decoded audit on new candidates; an unchanged candidate may reuse QC only when its pointer, manifest, policy/source hashes, dependencies, runtime, and artifact digests match. `latest.json` is promoted only on deterministic PASS/WARN. It is a technical candidate pointer, not owner approval. Failed candidates remain for diagnosis and cannot replace the prior pointer.

`--resume` is the default. `--rebuild-stage voice|timeline|mix|picture|join|mux|qc` may be repeated, e.g. `--preview --rebuild-stage picture`. For picture it forces every scene in that attempt. An interrupted forced attempt retains completed forced generations when resumed without the flag. Unchanged downstream bytes may be reused. A known browser/context-close failure may retry once in a fresh generation after a fresh safety check; unknown encoder errors, context loss, disk errors, safety stops, and QC failures are not automatically retried. Failed staging generations remain unreferenced. Full power-loss durability and reclaiming old generations are not promised. Preserve both approved V7.4 baseline previews; no legacy cache migration is attempted.

Historical QC wording for a mismatched rig source now correctly says it differs. To rerun an existing historical audit with the updated QC source, use a different `--report` filename so prior evidence remains intact.

## Evidence and limitations

Implementer: 48 baseline + 12 QC + 18 recovery tests passed in the isolated Linux environment. Synthetic narration and a substituted picture-render subprocess exercised interruption, resume, actual H.264/AAC join/mux, QC and unchanged candidate reuse. Three actual H.264 chunks with unequal lengths passed frame PTS and decoded pixel concatenation checks. Twelve actual Chromium screenshots (four selected scenes, start/middle/end) matched the full-film picture including caption wrapper. Not a full Windows Lemo render; native Kokoro snapshot identification and live Windows Ctrl+C/Job Object/thermal behavior still require owner verification. No new external libraries, models, accounts or API calls. No full-resolution render until owner approval.
