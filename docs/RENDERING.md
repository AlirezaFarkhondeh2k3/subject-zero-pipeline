# Rendering

The default quickstart validates and compiles the shot clock offline. Media rendering runs through the guarded Windows entry point. It requires NVIDIA telemetry via `nvidia-smi`, an idle compute device, compatible Chrome, FFmpeg/FFprobe, Node.js, and local Kokoro model files. GPU telemetry is checked before launching a worker and during production. Keep other generation work idle when running a media job.

## External runtime

- Put the official Lemo-Opuscar source at `runtime/lemo_style_reference`. The production environment used commit `439b98af08b04400f8fd8a8dd19cd773c0c96532`. The code reads the Sci-Fi Toon demo's drawing modules, score and foley source. Check the upstream license before redistributing any output that uses upstream assets.
- Install the corresponding Lemo browser render core at `runtime/lemo_style_benchmark/full` with `playwright-core` 1.63.0 in its local `node_modules`. Preflight checks for `core/render/video.mjs` and the Playwright package manifest. Set `PLAYWRIGHT_CHROME` to the installed Chrome executable when using a different path.
- Install Kokoro, its inference dependencies and the required voice locally in your rendering environment. The render processes use offline cache mode. The `requirements.txt` file covers the offline development and test path.
- The optional YouTube skill checkout belongs at `tools/youtube-agent-skill`. Its commit, tree and callable files are verified against the pins in `engine/v76_creative.py`.

For a separate render checkout, these commands populate the two expected source trees. Install the browser and local speech dependencies before running a production job.

```powershell
$lemo = "https://github.com/lemomo-ai/lemo-opuscar.git"
$ref = "439b98af08b04400f8fd8a8dd19cd773c0c96532"
git clone $lemo runtime/lemo_style_reference
git -C runtime/lemo_style_reference checkout --detach $ref
git clone $lemo runtime/lemo_style_benchmark/full
git -C runtime/lemo_style_benchmark/full checkout --detach $ref
npm --prefix runtime/lemo_style_benchmark/full install --no-save --ignore-scripts playwright-core@1.63.0
```

The offline examples and suite are verified independently of these media setup steps. Record the exact local model files and runtime versions when reporting a production result.

## Production operations

Create your own versioned brief and a matching story assessment. Run `produce.py check BRIEF` and `produce.py story-qc BRIEF --assessment REVIEW`. Use `produce.py approve BRIEF --story --assessment REVIEW` once the assessment is accepted. Run `produce.py run BRIEF` to produce the preview. Read `produce.py status BRIEF`, play the exact preview and approve its SHA-256 with `produce.py approve BRIEF --preview --preview-sha256 HASH`. Run again for the final candidate, review its playback, and record exact final acceptance with `produce.py approve BRIEF --final --final-sha256 HASH`. The local release check adds separate package and disclosure evidence.

Factual documentaries use the shared Sci-Fi Toon profile. Validate the directed brief with `engine/documentary_centralia_rebuild.py --toon --brief BRIEF --check`. Use `tools/run_documentary_local.py --help` for guarded preview, package, status and final commands. Validate chapter questions, sources and native evidence cues, then inspect the rendered preview before finalizing it. Use separate 16:9 and 9:16 compositions.

Store runtime dependencies, production media and local approval evidence in the ignored local directories. Keep package and generation records available when retrying interrupted work. [QC](V75A_QC.md) · [Recovery](V75B_RECOVERY.md)
