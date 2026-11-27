# Phase 1 story quality review

New V7.6 episodes need a passing spoken-story review and explicit story approval before the production CLI can start synthesis. Preview and final review use the existing V7.6 commands and media hashes. The two installed baseline story approvals are preserved by their exact brief and approval digests.

## Daily batch workflow

1. Draft and evaluate alternatives in a manually initiated GPT/Codex session using the relevant pinned YouTube guides. Batch public research and owner review. Checkpoint and pause creative generation if GPT/Codex usage is exhausted. Verify structural direction and retain the routed evidence and editorial decisions. [Creative workflow](YOUTUBE_SKILL_INTEGRATION.md#creative-workflow-before-rendering)
2. Run `story-qc` without an assessment to get the brief digest and early duplicate matches. Complete [the assessment template](../stories/templates/v77_story_assessment.json) against the exact spoken script. Score 0 for absent or contradictory, 1 for weak or ambiguous and 2 for clear. Supply a verbatim quote and a short explanation for each positive score. Full character/goal and entry-context credit requires evidence in the first two beats. Document why a zero is earned. Review the copied words in context and check the scene plan for continuity. Use the existing renderer catalogue when judging whether each visible event can be depicted.
3. Record the plot's trigger, causal mechanism and payoff in short, consistent descriptions. Use plot wording that survives a change of setting or name. Mark `confidence` as `uncertain` if spoken meaning, provenance or similarity is unresolved. The gate holds for human review. A human may correct an assessment against the same spoken text, or revise the brief and obtain new evidence. Phase 1 performs zero automatic revisions. Later automation may draft one revision, then returns the case to the owner.
4. Run `story-qc` with the assessment. Review its decision, reasons, evidence and matches. `PASS` requires at least 11/14, positive scores for all seven dimensions, clear confidence and no duplicate matches. Two or more absent core narrative elements with clear confidence, an invalid scene plan or an exact normalized cross-episode copy produce `REJECT`. A borderline score, missing or uncertain assessment, or possible duplicate produces `REVISE`. Only a passing, explicitly approved revision can enter the renderer.

```powershell
$py = 'D:\Apps\anaconda\envs\voiceover\python.exe'
$brief = 'stories\my_episode.brief.json'
$assessment = 'stories\my_episode.assessment.json'
& $py -B produce.py check $brief --repo tools/youtube-agent-skill
& $py -B produce.py story-qc $brief
& $py -B produce.py story-qc $brief --assessment $assessment
& $py -B produce.py approve $brief --story --assessment $assessment --repo tools/youtube-agent-skill
```

`story-qc` reports JSON and returns 0 on `PASS` or 2 on `REVISE` or `REJECT`. `check` remains the renderer contract check. The hook score is editorial input and has no effect on quality acceptance. `approve --story` repeats duplicate checks under a shared approval lock and writes the review with the existing immutable snapshots. `run` rechecks the stored report against the exact approved revision before it can invoke the guarded renderer. A changed brief or report requires a new review. Use the existing preview and final commands after explicit owner approval. [V7.6 production workflow](V76_PRODUCTION.md)

Schema-2 `check` reports advisory `creative_review` findings with scene IDs. It looks for recurring required monitor text, dominant compositions, sparse authored physical change alongside a repeated pattern, and opening and closing beats that lean on display text. Repeat `--compare BRIEF` to compare the ordered composition against selected schema-2 briefs. The comparison uses camera mode, initial zoom rounded to a tenth, actor count and prop types. A creative finding leaves the compiler's exit status and approval evidence intact. The check can miss a similar composition with a small parameter change or flag an intentional visual motif. Review the story aloud for motive, suspense, causality and payoff, then inspect whether the decisive beats read without narration. Visual quality, meaningful action and deliberate stillness still require editorial judgment. [Director guidance](../.agents/skills/subject-zero-director/SKILL.md)

Exact comparisons normalize case, Unicode and punctuation. Possible copies use ordered narration similarity (at least 0.70 on 24+ normalized words) and matching reviewed trigger/mechanism/payoff descriptions. The corpus covers approved episodes in the local library. Earlier V7.6 records supply narration but lack semantic fingerprints. Revisions of the same episode are excluded from cross-episode matching. Rewritten plots with inconsistent motif descriptions still need a cold reader. Interpret a score as an editorial decision with evidence and a reviewer identity.

## Before and after

**Before.** “Inside the bunker, you find someone with your exact face.” The narrator exchanges a keycard with the double and later sees it already in use. Viewers have no stated reason the narrator went into the bunker or why the handoff matters. The `bunker_gap` fixture returns `REVISE`.

**After.** “Inside the bunker, your double holds your rescue keycard. You're tonight's flood operator. You came to open the shelter for the families upstairs.” The shared scratch fades as the double gains access and each corresponding door locks. The operator sends families through the manual hatch and holds it until the last child crosses. The final lock takes the operator's name. The `bunker_repair` fixture returns `PASS` with review because the role, rescue objective, clue and consequence are audible. Renaming the bunker to a station and the flood operator to a rail operator still returns `REVISE` for similarity. [Development fixtures](../stories/fixtures/story_quality/development.json)

**Forest revision.** The small model's rescue story ends with the beacon relit, leaving its strange radio call unexplained. A revision gives the warning a function. “You're the volunteer on storm watch. You came to relight the beacon before the hikers reach the washed-out bridge. Then your radio says, in your own voice, ‘Leave the light off.’ The log plays the same warning every year just before somebody relights the beacon. From here, you can see where it points. Straight at the bridge.” The rescuer leaves the light dark, radios a detour and hears the log record the warning she just gave. The objective becomes keeping hikers safe, and the final recording explains the opening voice. This is an editorial example for scene planning.

## Fixture results

The expected decisions were committed before the implementation at `e2f8d25`. The following figures test decision logic given supplied editorial scores, staged duplicate references and a shared manually assigned motif for the paraphrase. They measure this fixture set. An independently blinded reader and a qualified semantic model remain separate validation work.

| Split | Exact decisions | False acceptance | False non-pass among expected passes |
| --- | ---: | ---: | ---: |
| Development with annotations | 7/7 | 0/5 | 0/2 |
| Held out with annotations | 8/8 | 0/6 | 0/2 |
| Held out without annotations | 5/8 | 0/6 | 2/2 held for review, 0/2 hard rejects |

Without annotations, `pressure_log` and `missing_call` are false non-passes under a binary pass metric. Both are routed to `REVISE`. `clinic_jump` also routes to `REVISE` until a reviewer confirms its missing entry and causal payoff, and `call_paraphrase` needs matching plot annotations to surface the semantic similarity reason. `uncertain_provenance` holds even with a passing numeric score. The corpus includes an exact copy, a renamed copy and a substantially rephrased plot. CLI tests verify that missing approval, unsupported direction, exact duplicate and changed review evidence cannot invoke the renderer. [Held-out fixtures](../stories/fixtures/story_quality/heldout.json)
