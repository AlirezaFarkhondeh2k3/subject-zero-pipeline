# V7.4 scene contract — package 7.4A

Status: **V7.4B implemented; Windows acceptance pending.** Schema 2 now has a deterministic pose sampler, picture layer, contact-driven foley, continuous mixer and guarded media entry point. Use `render_v72.py` for approved schema-1 stories. No approved legacy engine or output is replaced. Run the automated tests and Windows ownership self-test before attempting media. The pose fixtures use synthetic voice for automated tests; actual Kokoro timing and user playback remain acceptance gates.

## Coordinates and limits

Logical canvas 1080×1920; logical screen center `[540,910]`. Actor position is at the feet origin. Object coordinates are their catalogue origin; grip/seat/interact/landing anchors and collider rectangles are in local logical units, scaled by object scale. Camera is a separate transform. All positions are finite in −1000…2500. Scale .2…3. Preview 540×960, final 1080×1920, 24 FPS; 48 kHz mono narration and eventual stereo mix; exactly 2,000 samples per frame. Existing environment floor lines are catalogue references, not a pathfinding model. New prop shapes/anchors and gait/reach constants are initial engineering definitions for B to verify against the actual drawings.

The authoritative machine-readable vocabulary is `engine/v74_catalog.json`. Python validates it against the existing V7.2 environment, sound, effect and prop-motion vocabulary. B must test JS dispatch against it as well.

## Production root (schema 2)

| Field | Required | Contract |
|---|---|---|
| `schema` | Yes | Integer 2; bool/string not accepted |
| `id` | Yes | `[a-z][a-z0-9_]{0,47}` |
| `title` | Yes | Nonempty trimmed text, max 100 chars |
| `voice` | No | `am_michael` only (default) |
| `speed` | No | .85…1.15, default 1 |
| `impact_words` | No | Up to 16 nonempty spoken tokens, each ≤40 chars |
| `scenes` | Yes | 2–12, 5–50 whitespace words/scene, ≤220 total words |

All objects reject unknown fields. Numerical fields reject booleans, strings and nonfinite values. Duplicate JSON keys are rejected with their pointer. Identifiers are case-sensitive. Actor, object and event IDs share a unique namespace within each scene. Scene IDs are unique in the episode. Recurring actors and objects retain type across scenes.

## Scene

| Field | Required | Contract |
|---|---|---|
| `id` | Yes | Unique identifier |
| `text` | Yes | Verbatim trimmed spoken text, limits above |
| `environment` | Yes | station, bedroom, laboratory, city, bunker, forest, spaceship |
| `action_word`, `hit_word` | Yes | Each identifies exactly one normalized whitespace token; action at/before hit. Same unique token is permitted for both. Legacy score/scene cues retain original clamps. |
| `camera` | Yes | See below |
| `objects`, `actors` | Yes | Arrays, ≤8 objects and ≤4 actors |
| `effect` | No | none, darkness, rain, flicker, smoke, power_failure; default none |
| `sound` | No | none, announcement, electric, arrival, door, tension, reveal, phone, alarm, power, impact, footsteps; default none |
| `tension` | No | 0…1, default .5 |
| `events` | No | Up to 32 authored events |
| `transition` | No | Incoming cut (default), or dip, 2–6 frames per side; first scene cannot dip |
| `detail` | No | standard (default), sparse, dense |

`reset_entities` is reserved for 7.5, not accepted by 7.4A.

### Actor and object fields

Actor required `{id,x,y}`; optional `scale` (default 1), `look` −1…1 (default 1), `reaction` neutral/uneasy/startled/determined (default neutral). No costume, face, rig override or legacy actor `motion` field. Movement is event-driven.

Object required `{id,type,x,y}`; optional `scale` (1), `layer` back/depth/front (depth), `motion` (catalogue baseline), plus these type-specific fields:

| Type | Motions | Additional fields / contact support |
|---|---|---|
| clock | stopped, reverse | none |
| board | static, flicker | `lines`, `after` |
| train | static, arrive, open | `open` boolean |
| phone | static, ring, message | `lines`, `after`; grip |
| door | static, open, lock | `open` boolean; interact toggles open |
| monitor | static, flicker, change | `lines`, `after` |
| vehicle | static, arrive, depart | collider |
| window | static, reveal, darken | `view` earth or stars |
| equipment | static, activate, alarm | `beacon` boolean; collider |
| keycard | static | grip |
| canister | static | grip |
| chair | static | seat/landing anchors and collider |
| console | static | interact toggles active, collider |

Display `lines` required for board/monitor/phone; `after` optional. Both are arrays of 1–3 nonempty trimmed strings, each max 22 chars. A prop targeted by a physical event must use its baseline motion (or omit motion) and cannot be a deliberate front-layer occluder. Collision/reach tests must still verify it in B. Legacy scene-wide cues remain supported independently. Current interaction fixtures are door and console; the legacy equipment animation is a scene-wide visual cue, not a physical event target.

### Camera and transitions

Required `from:[x,y,z]`; optional `to:[x,y,z]` (same as from), `shake` 0…30 (default 0), `mode` glide/static/track (glide), `target` only for track (required local actor or object ID). Zoom .65…2.5. `static` cannot have differing from/to values. In track mode x/y are offsets relative to the target, otherwise world centers. Incoming `transition` is `{kind:"cut"}` or `{kind:"dip",frames:4}` (integer 2–6). Dips will use existing frame clock rather than extend it.

## Authored events and resolution

Every event requires `id`, `kind`, `at`; duration events also require `until`. A cue is `{word_index:0,offset_ms:0}` where index is zero-based in that scene's whitespace tokens and offset is an optional integer −500…500 ms. Normalized token must be nonempty. Index, not word matching, disambiguates repeated words. Normalization is identical to `v4_captions.norm` (Unicode casefold alphanumeric characters). Every event can optionally specify a legacy `sound`; none means no explicit sound. Default hand is right when applicable. All references are to entities of the correct type in the same scene.

| Kind | Required beyond id/kind/at | Optional beyond sound | Intended state (B) |
|---|---|---|---|
| walk, run | until, actor, to | — | Move to world `[x,y]`; preserve held prop |
| grab | until, actor, object | hand | Attach grippable object on completion |
| release | actor, object | to | Detach at onset; optional checked landing |
| handoff | until, actor, other, object | hand (receiver) | Transfer owned prop on completion |
| interact | until, actor, object | hand | Toggle door/console state on contact |
| sit | until, actor, object | — | Align to chair; occupy until stand |
| stand | until, actor | — | End seat occupancy on completion |
| fall | until, actor | — | Controlled fall/settle, standing and not holding |
| react | until, actor, reaction | other OR object | Blend and hold reaction, optionally gaze at target |

Example:

```json
{"id":"take_card","kind":"grab","actor":"zero","object":"card","at":{"word_index":1},"until":{"word_index":6},"hand":"right","sound":"electric"}
```

`render_v74.compile_timeline(story, voice48k, word_rows)` takes raw mono float PCM and raw rows `[word,start,end,source]` from the existing speech front end. It performs V6.2 `compact_pauses` exactly once and calls the unchanged V7.2 `timeline` function. Returns `(data,cues,padded_voice,stats)`. The original joined script, caption groups, legacy cue times, duration and padded voice remain unchanged relative to that existing path. Every input word must match exact narration, with ordered finite intervals and at least 80% native (`kokoro`) rows. The `.06` second V7.2 lead is retained. No AI calls occur in this compilation.

Output `data` includes `schema:2`, `fps`, `sample_rate`, `duration_frames`, legacy `duration` and `shots`, `pose_status:"pending"`. Each shot preserves legacy scene fields and clock, adds global half-open `[start_frame,end_frame)`, `raw_word_rows` before compaction and `word_rows` after compaction/lead, `legacy_cues` original and clamped times, resolved `events`, and empty `gait_contacts` pending B. Resolved events retain author fields, add JSON `pointer`, integer `at_frame` and `until_frame` (where applicable), `at_resolved`/`until_resolved` records with source word, times, requested seconds, frame, quantization error in ms, `sound_frame` (contact/completion for contact events, otherwise onset). Timeline `stats` contains existing coverage, timing and duration statistics plus `timing_warnings` for estimated contact cues. No event onset is silently clamped. Frame resolution is ceil with floating-point tolerance, not nearest rounding. Duration events span ≥2 frames; completion must be no later than the last visible frame. Scenes shorter than 36 frames require rewrite.

Intervals are checked for conflicting locomotion/physical reach/body, reaction, and prop channels. A reach/handoff is conservatively exclusive for participants' body during the reach (stationary required). Adjacent intervals can meet at a boundary. The B sampler implements the full complete→instant release→begin replay, grip ownership, occupied hands, seating, reach, swept collision, gait contacts and continuity. Structural validation alone does not certify geometry. The B sampler rejects held props, unsettled drops or occupied seats at a cut before media generation.

## Installation and acceptance

Install `v74_contract.py`, `v74_catalog.json`, `render_v74.py` in engine; tests and fixtures in their matching directories. The fixtures are engineering demonstrations, not final creative episodes. `v74_contact.json` has five scenes and 13 authored events (grab/carry/handoff/release, console contact, open door passage, chair/stand, run/fall/react and dip). `v74_invalid.json` deliberately requests teleport; expect exit 2. The revised contact fixture passed the B sampler with synthetic word timing; actual Kokoro timing remains to be tested.

```bat
python -B -m unittest discover -s tests -p "test_v74_contract.py" -v
python -B engine\render_v74.py stories\fixtures\v74_contact.json --validate-only
python -B engine\render_v74.py stories\fixtures\v74_invalid.json --validate-only
python -B engine\v73_director.py stories\v73_remote_control.brief.json --self-test
python -B engine\render_v72.py stories\v72_last_evacuation.json --validate-only
python -B engine\render_v72.py stories\v73_remote_control.json --validate-only
```

## V7.4B installation and acceptance

The new files are `engine/v74_pose.mjs` (or `.mjs.txt`), `engine/v74_scene_engine.js.txt`, `engine/v74_picture.py`, `engine/v74_audio.py`, `engine/v74_media.py`, `engine/v75_safety.py`, and `tests/test_v74_pipeline.py`. Replace the V7.4A `render_v74.py`, `v74_catalog.json`, `test_v74_contract.py` and contact fixture with their B versions. Keep all legacy engines intact. The chair seat socket was lowered to -72 logical px and the contact fixture's actor/camera positions changed to improve clearance and readability; the original narration is unchanged.

The sampler validates each frame in Node; the browser imports the same pose source and draws the resolved pose with original toon primitives. It supports bounded two-dimensional contact, not a full physics simulation. Legacy moving vehicle footprints and open door side footprints are conservative. Gait phases are distance-based; seating, falling, and landing are constrained animations. Cross-scene persistent holding and seating are intentionally unsupported. Depth and occlusion are approximate, not pixel-perfect contact or collision analysis. An owner preview is required to assess pose quality and legibility.

`python -B -m unittest discover -s tests -p "test_v74*.py" -v` runs the 38 tests. `python -B engine\v75_safety.py --self-test` checks Windows Job Object ownership and descendant termination, plus GPU telemetry and idle compute status. This Windows-specific test was not executable in the development container. Do not start a preview unless it passes. Media mode refuses unsafe/unavailable telemetry and uses the 82°C limit, one SwiftShader worker, CPU Kokoro, local existing runtime and an owned process tree. Do not disable the guard. It checks NVIDIA compute contexts at preflight, not every possible unrelated Windows process.

`python -B engine\render_v74.py stories\fixtures\v74_contact.json --preview` produces a candidate and prints the path. `--audio-only` and `--final` are separate modes. Do not render final until preview is approved. Media attempts are stored under `cache/v74/<id>/<production_sha256>/<attempt>/`, candidates and manifests under `output/v74/<id>/<production_sha256>/<profile>/<attempt>/`. The manifest is a candidate record, not V7.5 release QC. The next version will add deeper decoded media QC and stage/chunk recovery. If an attempt fails, inspect its diagnostics rather than deleting existing files. Exit 2 is input/contact failure, 3 safety/dependency stop, 4 runtime failure, 130 user interruption.

Development evidence: 38 automated checks passed using the original renderer timing and local Node, including synthetic narration and actual Lemo audio synthesis. 12 browser stills rendered, no JS errors, repeated seek screenshot byte match; local loopback navigation was blocked here, so the browser test used bundled equivalent module sources. Windows module loading, Job Object behavior, actual Kokoro timing and full media rendering remain unverified. Synthetic audio measured -14.00 LUFS, -6.99 dBTP, score minimum -34.37 dBFS; these are fixture measurements, not a production narration measurement.

## V7.4C — Optional narration-timed camera glide

Schema 2 remains unchanged for existing cameras. An optional `timing` object on `camera` contains exactly `at` and `until`, each a normal cue `{word_index, offset_ms?}`. Example: `{"mode":"glide","from":[510,940,1.08],"to":[545,915,1.23],"timing":{"at":{"word_index":3},"until":{"word_index":10}}}`. Effective mode must be glide (default), `to` explicit and distinct, shake zero/omitted. Use the usual coordinate and zoom bounds. Both cues must use native `kokoro` rows from the final compacted and lead-padded timeline. Resolve with the existing ceil-to-frame function. `start_frame <= at_frame < until_frame < end_frame`; separation at least 18 frames. No clamping or shifting the narration.

`timeline.json` shot adds `camera_timing` with `at_frame`, `until_frame`, `at_resolved`, `until_resolved`; the latter two include word, index, timing source, offset, requested seconds, frame and quantization error. Trace contains the same sampled camera used by the browser. Endpoints are held exactly through onset and from completion, with the existing smoothstep during the interval. Static/track and untimed glides retain their exact old sampling; shot boundaries, events, voice and captions remain unchanged.

Invalid shape/field/mode/endpoints use existing `INVALID_TYPE`, `UNSUPPORTED_FIELD`, `MISSING_FIELD`, `INVALID_VALUE`, `INVALID_NUMBER`; out-of-shot uses `EVENT_OUT_OF_SCENE`. Estimated endpoints use `CAMERA_CUE_NOT_NATIVE`; too-short, zero or reversed frame intervals use `CAMERA_WINDOW_TOO_SHORT`. Field pointers identify failed cue.

The cinematic recipes and editorial checks live in the director skill and the separate fixture shot list. They are not extra JSON keys or automatic creativity checks.

## V7.5A — Continuity review and deterministic QC

Optional scene `reset_entities` is an array of unique local actor/prop IDs. It waives only the same-environment adjacent-scene continuity comparison for those entities. It does not waive identity, ownership, collision, timing, or other checks. Do not use it merely to suppress an unexplained continuity warning. Original stories need no edits.

For a candidate manifest, run `python -B engine\v75_qc.py --manifest PATH`. The report is separate from the immutable candidate and does not confer creative approval. See `docs/V75A_QC.md`.
