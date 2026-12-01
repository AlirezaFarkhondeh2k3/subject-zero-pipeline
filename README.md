# Subject Zero Pipeline

Subject Zero Pipeline turns a reviewed story brief into a reproducible local video production job. It supports portrait Shorts and landscape documentaries, with cue-driven animation, word-timed captions, resumable builds, and release checks bound to the exact files a reviewer saw.

## Architecture

```mermaid
flowchart LR
    A[Editorial agent drafts script and source ledger] --> B[Director specifies shots and spoken cues]
    B --> C[Python validates the brief and review evidence]
    C --> Q[(Local SQLite job queue)]
    Q --> D[Kokoro narration and versioned frame timeline]
    D --> E[Node, browser canvas and FFmpeg]
    E --> F[QC and exact preview review]
    F --> G[Final render and release eligibility review]
    G --> H[Local package and optional private YouTube upload]
    I[Studio export or read-only Analytics] --> J[Retention mapped to scenes and words]
    J --> A
```

The editorial agent proposes hooks, verifies factual claims against sources, and prepares narration and metadata. The director converts the approved narration into supported sets, camera moves, actions and word cues. The local supervisor validates the brief, journals jobs, and reuses stages only when their stored inputs and outputs match. The reviewer signs off on concrete evidence at each gate. An agent guide is available in [agents](agents/README.md).

The execution path after brief approval uses declared inputs and local software. Kokoro supplies word onsets for shot events and captions. The pose compiler resolves supported interactions, the browser draws frames, and FFmpeg muxes and inspects media. Changes to a reviewed artifact invalidate its approval binding. The system records deterministic checks for timing, decode and loudness alongside human playback review. Local outputs depend on runtime and model versions.

## Try the offline workflow

Use Windows 11, Python 3.11, Node.js 22 or newer and FFmpeg 6 or newer with `ffprobe`, H.264, and AAC support. Commands below assume PowerShell and the repository root. The schema, queue, mock YouTube and timeline tests use local fixtures.

```powershell
python -m venv .venv
$python = ".\.venv\Scripts\python.exe"
& $python -m pip install -r requirements.txt

& $python produce.py check stories/fixtures/v76_bunker_key.brief.json
& $python produce.py status stories/fixtures/v76_bunker_key.brief.json
& $python engine/documentary_centralia_rebuild.py --toon --brief examples/inventory-documentary.json --check
& $python engine/documentary_centralia_rebuild.py --toon --brief examples/inventory-short.json --check
& $python -B -m unittest discover -s tests
```

The documentary examples are short synthetic exercises with placeholder source URLs. Replace them with researched source links and production-length narration when designing a real film. The validator compiles pose and cue timing with a synthetic speech clock in these commands.

## Workflow

| Stage | Entry point |
| --- | --- |
| Validate a Short and review story quality | `produce.py check`, `produce.py story-qc` |
| Render or resume an approved Short and inspect its gate | `produce.py run`, `produce.py status` |
| Plan, preview and deliver a documentary | `tools/run_documentary_local.py` |
| Run bounded queue work and inspect its journal | `produce_queue.py` |
| Verify local release eligibility and exact artifacts | `produce.py release-qc`, `phase6.py verify-package` |
| Ingest retention and propose one comparison for human review | `produce.py retention`, `produce.py feedback` |

Shorts and documentaries use separate framing and approval paths. For factual work, populate the source ledger and tie visible evidence to spoken cues. The external render environment, local review and installation paths are documented in [rendering](docs/RENDERING.md). Review the supported primitives in the [scene contract](docs/V74_SCENE_CONTRACT.md).

For YouTube, start with local release packages or the mocked clients in the tests. The optional Windows integration uses explicitly configured channel and storage paths, separate OAuth scopes for private delivery and Analytics, and exact approval checks. [YouTube setup](docs/YOUTUBE.md)

## Demonstrated results

Development records document two cold Windows CPU previews with 37.8–38.4 seconds of produced media in 316–362 seconds wall time, using 2,354–2,415 MiB peak process-tree RSS. A resumed final reused audio, timing and four of five picture chunks, took 85 seconds and produced 921 frames at 1080 × 1920 and 24 fps. Recorded QC for that final measured 0.000 s audio/video duration difference, −14.3 LUFS, and −1.4 dBTP. These are specific historical runs. Hardware, media length and cache state affect results.

The offline suite tests scene and cue validation, queue recovery, review bindings, captions, encoded-media checks, retention mapping, and YouTube behavior with injected responses. Tests that require private historical fixtures or external renderer runtime declare those dependencies. See [verification and benchmark scope](docs/VERIFICATION.md).

## Contributing

Read [CONTRIBUTING.md](CONTRIBUTING.md) before opening a pull request. The [roadmap](docs/ROADMAP.md) covers portability, independently reproducible media fixtures, and future measurement work.

Project code and original documentation are available under the [MIT License](LICENSE). External models, assets, tools and reference material have separate terms. See [third-party notices](THIRD_PARTY_NOTICES.md).
