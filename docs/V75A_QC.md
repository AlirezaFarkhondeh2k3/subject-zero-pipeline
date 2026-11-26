# V7.5A — Automated QC

Install the ZIP overlay at the workspace root. It changes `v74_contract.py` (optional reset list) and `v74_media.py` (automatic QC gate); adds `v75_qc.py`, versioned policy, tests and this guide. No camera/pose, audio, renderer runtime or safety code changes. Keep both approved previews.

## Local acceptance (Anaconda Prompt)

```bat
cd /d "C:/video-project"
conda activate voiceover
python -B -m unittest discover -s tests -p "test_v74*.py" -v
python -B -m unittest discover -s tests -p "test_v75_qc.py" -v
```

Expected: 48 baseline + 12 QC tests. The latter generates synthetic CPU test-pattern H.264/AAC and real procedural mix in a temporary directory; no Kokoro calls, no browser or GPU rendering. The earlier resource warning from the upstream score remains nonfatal.

Run QC on the two existing approved manifests; no rerender or NVIDIA preflight is needed for this read-only media analysis. Run one command at a time:

```bat
python -B engine\v75_qc.py --manifest "output\v74\v74_contact\6c6a4d3cd3e6c7824320b9153948cd50375e5454b067a2da4ca6b99ee92e4cb5\preview\51a05fcd17164c40880dae0ae25efc20\manifest.json"
python -B engine\v75_qc.py --manifest "output\v74\v74c_signal\ec40fac154cfc35f58c394e8fdcc2dd6d651cbd951acd0f729e2e3b22bab6f1b\preview\48377df79e344a378d8d7ed95b03c2df\manifest.json"
```

Each writes `qc.json` and `qc.md` beside the manifest. Use `--report PATH_TO_NEW_JSON` for a revised audit without replacing old evidence. `--root PATH` overrides the installed workspace root. `PASS`/`WARN` exit 0; `FAIL` exits 5. A warning is not automatic creative approval. Review the listed frame/word/sample ranges. A failure or unavailable required evidence blocks promotion. Historical source digest mismatches are warnings, not evidence of corruption if the current pose replay agrees; V7.5A fresh candidate source mismatches fail. Previous media are not replaced.

New render attempts automatically run the same QC before updating `latest.json`, and preserve failed candidate and diagnostic files without updating the pointer. This is not yet the V7.5B cache/immutable-release protocol or V7.6 approval system. Standalone QC writes separate reports; does not update any latest pointer.

## Checks and limits

- Verify artifact SHA-256 and length, production hash, scene/frame coverage, exact narration/timestamps and caption groups, authored events, native camera interval and holds. Recompile the pose trace with the current deterministic sampler to detect contact, collision and trace differences. Check rig source identity and project contact anchors, warn on offscreen contact and same-environment discontinuity. Review of actual artwork, occlusion and semantic content stays manual.
- Inspect five 48 kHz stereo PCM stems, sample counts, finite values, score floor .003 and ambient/mix floor .0003 over interior 250ms windows, and 10ms narration energy. Check foley component IDs and integer placement against the expected schedule, with attack timing warning. Ledger is not proof of perception in the final mix.
- Probe actual H.264/yuv420p, 540x960 preview or 1080x1920 final, 24 fps, exact decoded frame PTS/count, AAC stereo 48 kHz packet continuity and decoded length with 65 ms A/V tolerance. Full decode with FFmpeg `-xerror`. Measure input loudness -15 to -13 LUFS and true peak <= -1 dBTP; count decoded sample clipping separately.
- Downsample to 96x170 grayscale in a temporary file for a bounded-memory scan; flag 12+ blank frames outside authorized dips; report 24+ near-still frames as review warnings, and fail exact downsample duplicates if trace indicates material visible projected motion. A downsample is a proxy, not perceptual freeze detection. Intentional static acting, blank stylization and close-ups may need threshold calibration. No automatic creative scoring or guarantee of visual legibility.
- Attribution: FFmpeg/FFprobe perform actual inspection; professional QC techniques referenced from QCTools (https://github.com/bavc/qctools). No external code/assets/frameworks imported. The thresholds follow the local implementation plan and are provisional until calibrated on real Windows previews.

Synthetic test pass is not a claim that the actual Windows previews have been audited. Owner runs both manifest commands and supplies their QC output before V7.5A closes. No new full render required for initial calibration; automatic worker integration is exercised by the next normal render.
