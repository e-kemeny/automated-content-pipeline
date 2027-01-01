# Adaptive Understanding V1 — 10A

09D documentation was committed at 1ad0d02. Subsequent user acceptance was
18/18 laptop and 15/15 independent desktop. Private development continues.
Clean Windows verification and redistribution compliance remain release gates.
These checks measure deployment, not highlight quality.

## Frozen path at 1ad0d02

1. desktop/worker/processing.py run creates a new workspace and calls
   dev_test.paths_for and obtain_analysis. The CLI dev_test.run also supports
   reuse. Store each source separately under <root>/<stem>/dev_test_v1/.
2. dense_to_shared.generate calls dense_observations.collect. Its dense.json
   (dense-observations v1) carries full_observations, motion_rows, visual,
   timeline, coverage, source_identity, recipe and content_sha256.
   observation_persistence.collect_observations produces full-observations v1.
   main.analyze_audio uses mono 16 kHz signed PCM, mean absolute amplitude
   per second including the last partial chunk. Starting at second 5, spike
   equals current minus mean of five previous chunks. Score equals current
   plus spike. Every eligible chunk competes, without a minimum peak threshold.
   main.analyze_video_motion uses FFmpeg scdet=t=10 for scene evidence.
   motion.score_motion_frames averages consecutive 160x90 grayscale differences
   at 5 fps by later frame second and max-normalizes. Neither selects anchors.
3. dense_to_shared.adapt calls evaluation.select_highlights on audio.score_rows
   with score and limit 5. Stable descending sort retains input tie order.
   Greedily require at least 15 seconds from every accepted anchor. Return
   chronological order. Fewer than five distinct selections fails without
   padding. windows.build_candidate_windows clamps [-10,+5] to the video.
   shared_analysis.from_existing_signals creates shared_analysis.json v1.
   candidate_windows.data contains five selected windows, not the ranked pool.
   Signal envelopes distinguish not_analyzed from analyzed with empty data.
4. export_shorts.select_windows checks the persisted selection. Both exporters
   reuse it. export_longform.plan_segments expands by 15 seconds each way
   and merges overlaps and gaps up to 5 seconds. Preserve exports/ manifests,
   clips and candidate_review.csv. dev_test.review_text records anchor, bounds,
   detector, score key/value, output path/note and blank human_quality_rating
   and human_notes. A planned path alone does not establish export success.
5. dev_test.obtain_analysis validates dense content, file_identity SHA-256
   and size, dense_observations.recipe (six producer hashes and FFmpeg version),
   absence of optional CLIP for this path and canonical equality to re-adaptation.
   Keep source paths stable for V1. Opt-in V2 source_identity.prepare_v2 and
   plan_signature provide content-based relocation checks. cached_shorts and
   cached_longform validate outputs. Never replace a failed cache silently.

Reproduction from repository root, with Python and FFmpeg/FFprobe available.
Choose a new output root per recording and preserve the source digest, Git
revision, exact tools, manifests and raw JSON. First command encodes new media.

~~~powershell
python dev_test.py videos/my_recording.mp4 --mode both --output-root output/experiment10a
python dev_test.py videos/my_recording.mp4 --mode both --output-root output/experiment10a --cache-only
~~~

## Reuse outside the active path

- main.run_pipeline and motion.add_motion_scores support earlier detector
  comparisons. Audio + scene and audio + motion are experimental. Never use
  their scores to reconstruct the frozen audio ordering.
- dense_observations.visual_input accepts source-bound CLIP frame hypotheses
  with model revision. shared_analysis.from_saved_semantics, evaluate_semantic_clip.py,
  evaluate_temporal_semantics.py and evaluate_multiframe_semantics.compare
  support visual experiments. visual_evidence.extract_evidence and
  ocr_visual_evidence.py support frames, crops and optional OCR.
- transcription.transcribe_media supports timestamped ASR. language_scoring.score_segments
  and apply_results preserve contextual judgments and failures.
  transcript_event_recognition.py, ocr_evidence_interpretation.py and
  multimodal_event_fusion.fuse_events generate or group hypotheses.
  These are optional, not verified gameplay events. No inference runs here.
- multimodal_timeline.build_timeline, timeline_query.py and
  candidate_evidence.build_candidate_evidence support time-aligned inspection.
  narrative_clip_boundaries.build_plan and gameplay_boundary_evaluation.compare
  support experimental boundaries and paired reviews. highlight_evaluation.evaluate_ratings
  handles candidate ratings. retention.align_retention_with_v2 and
  summarize_retention_intervals are descriptive only. Neither retention nor
  selections supply labels. Candidate reviews alone cannot reveal missed events.

## Incremental design, outside production

- **10B discovery only.** Read verified dense data once. Emit a separate
  versioned pool with stable IDs, anchor, supporting interval, discovery route,
  raw measurement references and coverage. Preserve all audio rows and replay
  the five anchors exactly. Add one independently budgeted motion-only proposal
  route without an audio gate. Deduplicate coincident proposals retaining both
  reasons. Freeze the budget and rule on development sources. Report new human
  event coverage at equal total proposal counts and quiet misses. No reranking,
  new inference or export changes.
- **10C evidence.** Query before, during and after each proposal on the same
  source clock. Save actual observed spans, gaps and resolution. Reuse motion,
  audio, scene, available frames, ASR and semantic hypotheses. Missing evidence
  stays unknown. Keep conflicting claims separate. No subsecond event inference
  from speech spans or second bins. Optional game adapters add named evidence
  without making a game profile mandatory.
- **10D speech and semantics.** Align cached interpretations across all proposals.
- **Deferred ranking.** Freeze one explainable fusion rule on development recordings.
  Record each contribution, missing inputs, ties and suppression decisions.
  Keep the ranked list separate from chronological presentation. Compare
  modality ablations before promoting any rule.
- **Deferred boundaries.** For fixed anchors, identify supported setup, action and
  payoff spans separately. Preserve uncertainty and fall back to fixed cuts
  when evidence is weak. Compare with existing paired boundary tools before
  allowing either exporter to consume a new shared selection.
- Keep CPU as reference. Future NVIDIA acceleration must use the same evidence
  contract. Cache each stage by schema, source digest, input artifact digests,
  producer/config versions, timebase, model revision, precision and device where
  applicable. Invalidate descendants on change. Publish separate immutable
  artifacts. Shorts and long-form should share discovery, evidence and ranking.

## Read-only event comparison

Use a shared analysis containing source SHA-256 and a separately reviewed
gameplay-event-annotations v1 file for the same recording. Existing template
creation is optional and writes a new file. Never score a blank template as
a reviewed recording. Use the same frozen annotations for every system.

~~~powershell
$analysis = 'output/experiment10a/my_recording/dev_test_v1/shared_analysis.json'
python gameplay_events.py template --analysis $analysis --output output/experiment10a/events.json
# After human annotation, run the read-only comparison
python evaluate_candidate_events.py $analysis output/experiment10a/events.json
python -B -m unittest test_evaluate_candidate_events test_gameplay_events test_evaluation_v2
git diff --check
~~~

The adapter validates both documents and reconciles reported digest, duration
and common identity fields. It does not open media or authenticate these claims.
Candidate sets may differ. Only analyzed windows with a valid second qualify.
Missing anchors, invalid bounds, nonfinite values and incompatible documents
fail. Human exact_point and exact_interval records qualify unless explicitly
uncertain. Clip-level and uncertain IDs are reported separately. Equal start/end
pairs across labels count as one temporal opportunity with all IDs retained.
Adjudicate repeated labels of the same event with slightly different bounds
before freezing. Event type classification is outside this measurement.

evaluation.evaluate_predictions matches chronological anchors to the unused
eligible region ending earliest, then earliest start. Bounds inclusive, zero
tolerance. Exact points require equality. A shared endpoint can credit only one
region per prediction. Window overlap alone never counts. Duplicate predictions
consume budget and may match separate overlapping regions, never the same
region twice. Unmatched predictions are false positives. Empty denominators
return zero by convention. Report empty/unreviewed sets as unevaluable in
benchmark conclusions. JSON includes matches, misses, counts, precision,
recall, F1 and region identities. Legacy ±5 s results are separate.

## Evaluation protocol

1. Split by complete recording/session before tuning. Keep related edits together.
   Stratify game, commentary, edits and quiet gameplay. Existing studied footage
   belongs in development. Freeze held-out IDs, source digests, rules, budgets
   and versions before scoring. Keep predictions separate from labels.
2. Have reviewers independently watch entire recordings blind to selection.
   Record unique interesting moments, inclusive acceptable anchor intervals or
   exact points, descriptions, type, uncertainty, annotator and adjudication.
   Record reviewed spans and negative stretches. The existing gameplay schema
   nests events under candidates. Its subset supports supplied-label diagnostics
   only. Do not attach missed moments to fictitious candidates. A source-wide
   annotation adapter and coverage record are needed before full recall claims.
3. At fixed discovery budget N, recall = unique matched regions / eligible
   regions. At K=5 after suppression, precision@K = matched predictions / K.
   Compare identical sources and budgets. Report underfill and failed jobs
   separately. Adapter precision divides by actual predictions and equals P@5
   only for five outputs. F1 is the harmonic mean of precision and recall.
   Report per-recording counts and macro means over evaluable recordings.
4. With complete graded pooled judgments, compute nDCG@5 in score order using
   gain 2^grade - 1 divided by log2(rank + 1), rank starting at 1. Divide by
   ideal DCG, omit zero ideal and incomplete pools. Give repeated hits no extra
   gain. Save rank before chronological sorting. Do not infer it from CSV order.
5. Freeze anchors for boundary comparisons and cap total retained seconds per
   output mode. Use independently labeled desired clip spans for
   evaluation_v2.evaluate_windows (half-open best IoU and union coverage,
   no one-to-one credit). Blind and randomize paired variants. Rate relevance,
   entertainment, context and completeness independently from 1 poor to 5
   excellent, with timing errors and notes. Keep separate keyed dimensions
   alongside existing review IDs. Report paired mean differences and counts
   per dimension. Missing ratings stay missing. Never infer them from one score.
6. Measure wall seconds per stage and per source minute, cold and cached runs
   separately. Sample summed process-tree resident bytes at a fixed cadence
   and report the peak, cadence and shared-memory caveat. Record hardware,
   tool versions and future peak GPU memory. Compare CPU/GPU on identical
   inputs and settings, including output drift. Audit misses, near misses,
   duplicates, quiet events, false alarms, truncation and missing signals
   with timestamps and reasons. No new benchmark outcomes are claimed.

## 10B offline discovery

Run from the repository root. Choose a fresh report filename each time.

~~~powershell
python -B adaptive_discovery.py output/dev_tests/my_recording/dev_test_v1/dense.json --analysis output/dev_tests/my_recording/dev_test_v1/shared_analysis.json --output output/adaptive_discovery_10b.json
python -B -m unittest test_adaptive_discovery test_evaluate_candidate_events test_gameplay_events test_evaluation_v2 test_dense_observations test_observation_persistence test_dense_to_shared
~~~

Optional flags are --analysis for cross-checking, --annotations for a human
gameplay-event-annotations v1 document, and positive integer --before 10,
--after 5, --separation 15 and --limit 5 (maximum 5 motion proposals).
Publication uses highlight_evaluation.publish and exclusive atomic save.
No source decode, producer rerun, inference or desktop integration occurs.

dense_to_shared.adapt validates dense v1 and replays the original five.
The optional shared file must agree on source metadata, dense digest,
Audio-only detector and exact windows. These are artifact checks only.
Source bytes and producer freshness are not independently reverified.
Invalid dense caches, including missing or noncontiguous required motion
and recordings unable to supply five audio anchors, fail closed. Regenerate
separately if needed. The peak helper returns no proposals for missing,
empty or constant data and never bridges gaps in sparse inputs.

For each one-second raw motion mean x, let m be the recording median and
M the maximum. Keep x > m and x >= (m + M)/2. Report x and x/M.
This requires above-typical activity without using audio. Exclude bins
containing a scdet observation (floor of its timestamp). An analyzed empty
scene list means no reported cuts. Require two consecutive eligible bins
to reject single spikes. Use the earliest maximum in each contiguous run,
then greedily keep descending peaks, earlier first on ties, at least
separation seconds apart, stopping at limit. One long camera pan can
still qualify. Fast edits, noise, extreme outliers and near-constant signals
can cause false positives or misses. These defaults are experimental.

The adaptive-discovery v1 JSON stores source_video, config, dense provenance,
original audio windows and motion proposals in strength order. Each proposal
records its half-open support span. The full audio pool remains in the
digest-referenced dense cache. Merge by anchor distance, independent of
context overlap. Attach each peak strictly closer than separation to the
nearest frozen anchor (earlier on ties), retaining both timestamps and
scores. Otherwise add a motion-only anchor. Expanded rows are chronological
with source-digest:second IDs, route, evidence and context. Context contains
original audio, motion and scene rows by timestamp in [t-before,t+after)
clamped to source duration, with per-stream status. Times are seconds.
A merged peak outside a custom short context retains its own support.
No context interval changes a production cut.

Compare all expanded anchors against the five originals for discovery.
More proposals alone can raise recall. For equal_budget_seconds reserve
up to two strongest novel motion anchors and fill to five from the original
five by descending audio score then earliest time. This allocation does
not combine scores. Both comparisons reuse 10A compare on anchor points.
Additional regions are previously unmatched eligible regions now matched.
Check losses too using unmatched. Candidate-based annotations alone cannot
measure full-recording recall. No evaluation key appears without annotations.

Development cache my_recording yielded audio seconds 40, 69, 84, 146, 170.
Motion 40, 71 and 156 attached to 40, 69 and 146. Motion 190 added a sixth
anchor. Equal budget retained 69, 84, 146, 170 and 190. Quiet-event detection was
tested with synthetic fixtures.

### Qualitative review of the BedWars recording

After watching the original recording, the reviewer judged the new motion
candidate at 190 seconds a solid highlight. The original audio candidate at
40 seconds contained more fighting and was better overall. Motion discovery
therefore found an additional worthwhile moment, but the reviewer preferred
keeping 40 seconds when the five-candidate budget forced a choice.

This comparison supports separating discovery from final ranking. Retain all
six candidates for 10C so multimodal evidence from before, during and after
each moment can inform the choice without excluding either clip in advance.

The recording was already edited. Earlier cuts may have removed stretches
where independent motion discovery could add value. Keep this recording as
a regression fixture and evaluate quality on unedited gameplay with independent
human annotations covering each full recording. This single qualitative
comparison does not establish a statistically validated improvement.

## 10C candidate evidence

Run from the repository root with the 10B inputs above and a fresh output path.

~~~powershell
python -B adaptive_evidence.py output/adaptive_discovery_10b.json output/dev_tests/my_recording/dev_test_v1/dense.json --output output/adaptive_evidence_10c.json
python -B -m unittest test_adaptive_evidence test_adaptive_discovery test_evaluate_candidate_events test_gameplay_events test_evaluation_v2 test_dense_observations test_observation_persistence test_dense_to_shared
~~~

The offline adapter replays discover with the saved configuration. Canonical
equality of the entire discovery document except optional evaluation is
required, including source identity, dense content digest, proposal support,
contexts and allocation. This checks consistency between artifacts. It cannot
authenticate the original video or detect a changed file on disk without
reading it. No media decode, annotation lookup, ranking or export occurs.

The adaptive-evidence v1 JSON contains source_video, discovery_sha256
(canonical discovery excluding evaluation), discovery_config, original
provenance including source digest, producer recipe and coverage, clocks,
modalities, recording_medians, config and limitations. Each chronological
candidate retains ID, second, route and original audio and/or motion evidence.
New intervals and mean_changes replace the discovery context in this report
only. Optional visual coverage is recorded without interpreting CLIP labels.

### Measurements

For integer anchor t, let L=t-radius and R=t+radius+1. Use [L-before,L),
[L,R), [R,R+after), intersected with [0,duration). Defaults are --before 5,
--radius 2 and --after 5, all positive integers. The central span includes
the anchor bin and two bins on either side. These spans leave clip cuts intact.

- A bin belongs by integer start second. Partial final bins count once.
  Coverage is count / expected_bins when nonempty. Missing seconds are listed.
  The dense v1 contract still rejects missing required streams and malformed
  caches. Within intervals absent values stay null and observed zero stays zero.
- Audio x is mean absolute 16 kHz PCM amplitude. Motion x is the mean absolute
  consecutive grayscale pixel difference divided by 255, sampled at 5 fps
  and grouped by later frame second. For observed bins report mean=sum(x)/n,
  peak=max(x), population SD=sqrt(sum((x-mean)^2)/n). Changes subtract adjacent
  means in time order, null when either side is empty.
- Normalize each channel to a binary indicator x > recording median of that
  channel. Report longest consecutive true run in bins, breaking at gaps.
  For common seconds only, divide counts of both, audio only, motion only
  and neither by paired count. No pairs gives null fractions. Constant
  signals never exceed their median. Below or equal can still be audible.
- Scene times use emitted scdet timestamps (threshold 10). Frequency is
  detection count / observed interval length in seconds. Empty analyzed
  spans of positive length with no detections yield zero. Clock offsets
  remain unverified even though both reported stream starts are zero.

### Edited BedWars regression recording

232 bins per signal, 43 scene detections, no cached semantic frames.
Medians were 3095.32 PCM and 0.13216 motion. Each span has five paired bins.
Means below follow before / during / after. The last columns cover during only.

| Anchor (s) | Audio | Motion | Both above | Motion only | Scene count |
|---:|---|---|---:|---:|---:|
| 40 | 2699 / 3058 / 3066 | .1809 / .1481 / .1678 | 2/5 | 1/5 | 1 |
| 69 | 2976 / 3067 / 3731 | .1114 / .1405 / .1587 | 0/5 | 2/5 | 2 |
| 84 | 3192 / 3930 / 3004 | .0886 / .1675 / .1589 | 3/5 | 1/5 | 1 |
| 146 | 2416 / 3100 / 2912 | .1281 / .1792 / .1313 | 2/5 | 2/5 | 2 |
| 170 | 3052 / 3418 / 2511 | .1245 / .0850 / .1121 | 1/5 | 1/5 | 2 |
| 190 | 3329 / 3152 / 2856 | .1287 / .1764 / .1394 | 3/5 | 1/5 | 0 |

At 40 s the central audio peak was higher (4310 vs 3687) and audio rose
from the lead-in while it declined at 190 s. All five lead-in bins at 40 s
had elevated motion alone. Yet 190 s had a longer central above-median motion
run (four vs three bins), more joint activity and higher mean motion. The
40 s interval also includes a discontinuity at 42.483333 s. Edits, camera
movement and soundtrack can affect these measures. They cannot establish
how much fighting occurred or explain the preference conclusively.

For future ranking keep the expanded pool, freeze a transparent ranking experiment
and compare modality ablations at equal budgets on independently annotated
unedited sessions. Keep this edited recording for regression only. Neither
the observed preference nor these descriptive differences validate a ranking.

## 10D speech and semantic evidence

Run from the repository root after 10C with a matching shared analysis and
a fresh output filename. The CLI publishes atomically without replacement.

~~~powershell
python -B adaptive_semantics.py output/adaptive_evidence_10c.json output/adaptive_discovery_10b.json output/dev_tests/my_recording/dev_test_v1/dense.json output/shared_analysis_v1.json --output output/adaptive_semantics_10d.json
python -B -m unittest test_adaptive_semantics test_adaptive_evidence test_adaptive_discovery test_transcription test_language_scoring test_semantic_clip test_multimodal_timeline test_evaluate_candidate_events test_evaluation_v2 test_dense_observations test_dense_to_shared test_observation_persistence
~~~

### Contract and audit

adaptive-semantics v1 embeds unchanged 10C evidence, including discovery
routes, intervals, source and dense provenance. The adapter replays 10C from
the discovery report and dense cache and requires canonical equality.
multimodal_timeline.reconcile requires matching declared SHA-256 and common
media fields across artifacts. Paths may differ. It does not rehash media.
evidence_sha256 and shared_sha256 identify canonical input documents.
Use a trusted shared analysis for the entire recording. Both output modes
can eventually reference this one report. No production consumer changed.

channels stores availability, counts and original provenance. The original
10C visual status refers only to the dense file. The additional clip channel
comes from shared analysis. Candidate IDs and seconds link the two layers.
Before, during and after use exactly the 10C half-open bounds.

- transcription.validate_segments checks ASR and optional word timings and
  probabilities. Require positive spans with text. Each interval points to
  zero-based segments with overlap max(0,min(ends)-max(starts)) in seconds.
  speech_seconds sums intersections with the union of ASR spans, avoiding
  double counting. Coverage divides by interval length. Changes subtract
  preceding coverage from following coverage. Empty time or missing input
  gives null coverage. Analyzed with no overlap gives zero over positive time.
  This means no detected speech there. Pauses inside spans and missed speech
  remain possible. Silence carries no quality judgment.
- segments retains exact source text, timing and metadata. Words are whole
  segment whitespace tokens. Rate = 60 times words / segment seconds.
  Partial overlaps reference the same full segment without distributing
  words, scores or emotional intent across seconds.
- language_scoring.contract and fingerprint check language-v1 configuration
  and transcript signature. Match index, timestamps and text exactly.
  Preserve scores, status and failure reasons per dimension. Failed scores
  remain null. Qwen estimates contextual relevance, humor, reaction and
  narrative context (including possible setup) with one neighbor each side.
  No separate anticipation or outcome detector is inferred. Transcript rule
  matches and multimodal_event_fusion groups are hypotheses and excluded.
  narrative_clip_boundaries stays separate. No keyword rules are applied.
- dense_observations.visual_input checks source-bound CLIP point samples.
  frame_indices reference clip_hypotheses at start <= timestamp < end.
  Preserve original frame scores and labels separately from motion and cuts.
  Missing streams give null references, analyzed empty lists give [].
  Interval-level visual predictions and unsupported language contracts fail
  closed. A missing channel requires a compatible upstream analysis to enable it.

### Real edited BedWars fixture

The offline CPU join took 0.68 s wall time including startup and publication.
No new inference, decoding or downloads. No peak memory measurement.
Historical CPU timings in shared_analysis_v1.json were 39.98 s for 19
faster-whisper small.en int8 segments, 541.50 s for all four Qwen2.5-1.5B-Instruct
signals together and 92.65 s for 232 openai/clip-vit-base-patch32 frames.
Full model revisions, prompts where applicable and options are in channels.
ASR word alignment was off. Optional upstream environments are described by
requirements-transcription.txt, requirements-language.txt and requirements-clip.txt.
Only standard Python and repository modules are needed here. CLIP supports
device selection. No GPU path was tested or changed.

Seconds covered per five-second span. R/H/N/C are reaction, humor, narrative
context and contextual relevance for the one overlapping central segment.
Last column counts winning prompt labels across five central samples.

| Anchor | Before / during / after | R / H / N / C | CLIP hypotheses |
|---:|---|---|---|
| 40 | 5 / 4.21 / 3.65 | .7 / .2 / .8 / .9 | victory 3, kill 2 |
| 69 | 1.79 / 4.37 / 5 | .7 / .8 / .6 / .9 | victory 3, objective 2 |
| 84 | 5 / 5 / 1.55 | .7 / .2 / .8 / .9 | combat 2, kill 2, objective 1 |
| 146 | 5 / 5 / 5 | .7 / .2 / .8 / .9 | death 2, objective 1, kill 1, victory 1 |
| 170 | 5 / 5 / 5 | .8 / .5 / .7 / .9 | death 3, kill 1, combat 1 |
| 190 | 4.01 / .31 / 5 | .7 / .2 / .8 / .9 | death 3, kill 1, combat 1 |

At 40 s the 31.60-42.21 segment includes "I love the bed break".
At 190 s the 192.69-212.80 segment includes "he's afk half the time".
Only its first 0.31 s overlaps [188,193). Neither phrase has a known
word time. Central speech coverage differs sharply despite identical text
scores and stronger sustained central motion at 190. CLIP uses game-specific
prompts and does not confirm the actions or explain the human preference.
The 131.94-159.97 segment alone covers all three 146 s spans.

Nine synthetic checks exercise overlap, gaps, edge truncation, optional
word metadata, failed scores, frame endpoints, mismatches and replay.
The real run checks integration only. For 10E audit temporal precision
and modality coverage against independent full-session annotations on
unedited gameplay before testing ranking. Keep edited footage for regression.

## 10E.1 evidence quality

Run from the repository root. Use a new output filename for each audit.

~~~powershell
python -B evidence_quality.py output/adaptive_semantics_10d.json output/adaptive_discovery_10b.json output/dev_tests/my_recording/dev_test_v1/dense.json output/shared_analysis_v1.json --output output/evidence_quality_10e1.json
python -B -m unittest test_evidence_quality test_adaptive_semantics test_adaptive_evidence test_adaptive_discovery test_transcription test_language_scoring test_semantic_clip test_multimodal_timeline test_evaluate_candidate_events test_evaluation_v2 test_gameplay_events
~~~

The offline audit reconstructs 10D from the embedded 10C evidence and
source-matched inputs, then checks canonical equality. It stores reported
source identity, canonical digests and channel provenance in evidence-quality
v1. It checks consistency without reading video or authenticating input files.
No inference or annotation access occurs. Missing channels retain their status.
Null statistics indicate no samples. Pearson r uses complete vectors only
and is null for constant columns or fewer than two rows.

### Language

All 19 rows passed strict raw JSON replay across all four channels. The
table uses population SD. Frequencies list score followed by count in parentheses.

| Dimension | Min | Max | Mean | Median | SD | Unique | Frequencies |
|---|---:|---:|---:|---:|---:|---:|---|
| Relevance | .75 | .9 | .8842 | .9 | .0460 | 2 | .75 (2), .9 (17) |
| Humor | 0 | .8 | .2395 | .2 | .1561 | 5 | 0 (1), .2 (15), .25 (1), .5 (1), .8 (1) |
| Reaction | .25 | .8 | .6421 | .7 | .1656 | 4 | .25 (2), .3 (1), .7 (14), .8 (2) |
| Narrative context | 0 | .8 | .6868 | .8 | .2200 | 6 | 0 (1), .25 (1), .4 (1), .6 (1), .7 (2), .8 (13) |

Seven distinct raw responses and seven vectors. In table order (.9, .2,
.7, .8) occurs 13/19 times (68.42%), or 12 repeats beyond the first
(63.16%). Zero-based segments 3 ("The first pack is Sleepless 16x"),
5 ("I love the bed break") and 17 ("he's afk half the time") share it.
The saved prompts match their distinct targets and neighboring context.
language-v1 asks Qwen for four independent subjective judgments, with
sampling off and 160 new tokens maximum. The parser rejects malformed,
duplicate or missing fields without rounding or default scores. The cache
reuses a transcript/contract as a whole. Repetition already exists in
the stored generations. These artifacts cannot explain why Qwen repeated.

Pearson r for reaction/context .900, relevance/context .876 and
relevance/reaction .812 suggests potential redundancy. Humor with relevance
.252, reaction .287 and context .103. Only the first two segments vary from
.9 relevance, so apparent relationships can depend on the introduction.
Neither concentration nor correlation proves model accuracy or independence.

### Vision and speech

The seven Minecraft prompts won kill 65, victory 59, death 48, objective 32,
combat 20, transition 7 and neutral 1 times. semantic_clip.timeline_runs
reconstructed all 232 one-second samples from scaled image/text logits.
Winning softmax over these prompts ranged .1873-.9187 (mean .3930,
median .3665, population SD .1273). Median top-two gap .1054, minimum
.0038. The JSON includes per-prompt logit and softmax summaries. Adjacent
winners repeated 88/231 times across 144 runs, longest five samples.
All 18 candidate spans have five frames each. The 40 and 190 s centers
have different mixtures (see 10D), but 170 and 190 have identical winner
counts. Frequent victory and rare neutral warrant blind frame review.
A forced choice can label unrelated footage. No calibrated confidence,
verified event count or accuracy follows from these samples.

19 ASR spans range 4.16-28.03 s (mean 10.38, median 8.55, population SD
6.13). Their union covers 197.23/231.433288 s (85.22%), no overlaps.
Ten gaps including the trailing fraction total 34.20 s. The longest
is [187.01,192.69). Six segments span multiple contexts. Segment 16
covers all three 170 s spans and part of the 190 s lead-in. Segment 8
bridges 69 and 84 s contexts. See the 10D table for interval coverage.
VAD was enabled but there are no word timings, word probabilities or
independent transcript references. Span coverage cannot measure speaking
time or locate reactions. No individual words are assigned to intervals.

### Blind review of unedited sessions

10A nests events under disclosed candidates. Use recording-review v1
instead for independent collection. It reuses source claims and event
time conventions without exposing proposals. It is separate from the
10A comparison CLI. Assign a session to development or held_out before
review and keep related recordings together. Maintain a private split
register by session and digest. The validator checks one document only.

After confirming a recording is raw, supply its lowercase SHA-256 and
duration in seconds. Replace the PowerShell variables with verified metadata.
Give the reviewer only the recording and empty JSON. Use one file per reviewer.

~~~powershell
python -B recording_review.py template output/session01.json --sha256 $sha --duration $seconds --split development --reviewer R1
# Edit the JSON while watching the complete recording, then validate
python -B recording_review.py validate output/session01.json
~~~

Optional --game records the title. Add objects with numeric start_seconds
and end_seconds to reviewed for every watched interval, including stretches
with no events. Leave events empty if none were found. Unreviewed gaps
remain unknown. Complete requires the union to cover the entire source.

For each event add an object to events with unique text event_id,
start_seconds, end_seconds, description, certainty ("certain" or "uncertain")
and integer rating. Use positive spans within reviewed time. Optional
peak_seconds must lie within the event, including endpoints. Optional setup,
action and payoff each use the same two time fields within the event.
Omit unknown stages. Rate editorial interest using the following anchors.

1. Routine activity that can be cut.
2. Minor context useful only alongside another moment.
3. Worth keeping with surrounding setup.
4. Strong standalone highlight.
5. Defining moment essential to this session.

Freeze independent reviews before revealing outputs. Adjudicate uncertainty
separately. The local inventory contains the edited regression video and
an empty test.mp4, with no confirmed raw gameplay.

### 10E.2 recommendation

Collect blind full-session reviews and a separate held-out set. Check
temporal alignment and missed moments at fixed budgets. Consider audio,
motion continuity and scene changes as observable baselines. Use ASR overlap
as context with missingness explicit. Hold back raw Qwen vectors, CLIP
winner labels and inferred word timing pending independent validation.
Test incremental predictive value separately from semantic correctness.

## 10E.2B experimental ranking

~~~powershell
python -B adaptive_ranking.py output/adaptive_discovery_10b.json output/dev_tests/my_recording/dev_test_v1/dense.json output/adaptive_evidence_10c.json output/adaptive_semantics_10d.json --top-five --output output/adaptive_ranking_10e2b.json
python -B -m unittest test_adaptive_ranking test_adaptive_discovery test_adaptive_evidence test_adaptive_semantics test_evidence_quality
~~~

Choose a fresh output path. The offline CLI replays discovery and evidence
from cache and checks the 10D embedded evidence digest and candidate mapping.
It ignores Qwen, CLIP and speech for scoring. No inference or clip changes.

Use the central 10C interval only. In --weights 1 1 1 1 order, features are
mean PCM amplitude, mean motion, longest consecutive above-median motion
run divided by expected bins, and fraction of paired bins above both
recording medians. Defaults give each 25%. Supply finite nonnegative
relative weights with a positive total. Drop disabled, constant or
incompletely observed features pool-wide and renormalize remaining weights.
Sum weight times (x-min)/(max-min) using expanded-pool extrema per feature.
A normalized zero can represent an observed minimum. No usable features
means null scores and no selection. Sort descending, then earlier anchor,
then ID. Optional --top-five lists up to five seconds in rank order without
further suppression. The report always retains the full pool.

Edited fixture order (seconds) was 84, 190, 146, 40, 69, 170. Motion and
joint activity favored 190 over the reviewer's preferred 40. Equal weights
can emphasize correlated motion features. Scores depend on the pool and
cannot be compared across recordings. Independent raw gameplay validation
remains deferred. No improvement established.

## 10E.3A controlled ablations

Run from the repository root with a fresh output filename.

~~~powershell
python -B ranking_ablation.py output/adaptive_discovery_10b.json output/dev_tests/my_recording/dev_test_v1/dense.json output/adaptive_evidence_10c.json output/adaptive_semantics_10d.json --output output/ranking_ablation_10e3a.json
python -B -m unittest test_ranking_ablation test_adaptive_ranking test_adaptive_discovery test_adaptive_evidence test_adaptive_semantics test_evidence_quality
~~~

All runs use the same expanded pool, five slots and equal weights among
enabled usable features under 10E.2B. A = audio, M = motion intensity,
C = continuity, J = joint activity. The JSON retains raw values, ranges,
contributions, scores, exclusions and membership changes. Rank shift is
run minus full (negative moves up). Spearman is Pearson on aligned average
ranks for exact ties. Selection still uses the original deterministic
tie break. Undefined correlations are null. No usable feature means
abstention. Feature Pearson correlations use pairwise complete observations.

Edited fixture results in descending order. The sixth anchor is excluded.
Overlap counts shared selections with full.

| Features | Selected seconds | Excluded | Overlap | Spearman |
|---|---|---:|---:|---:|
| A | 84, 170, 190, 146, 69 | 40 | 4 | .371 |
| M C | 146, 190, 84, 40, 69 | 170 | 5 | .771 |
| A M | 84, 190, 146, 40, 69 | 170 | 5 | 1 |
| A M J | 84, 190, 146, 40, 170 | 69 | 4 | .943 |
| A M C | 84, 190, 146, 40, 69 | 170 | 5 | 1 |
| A M C J | 84, 190, 146, 40, 69 | 170 | 5 | 1 |

The frozen spike-based selection was 40, 69, 84, 146, 170 chronologically.
It never considered 190. A uses mean central activity across six candidates.
All six variants place 190 ahead of 40 despite the earlier review preference.
Removing all motion-related terms moves 170 from sixth to second and 40
from fourth to sixth. Removing J alone or both C and J preserves full order.

Raw Pearson r (six anchors each) was AM -.062, AC .129, AJ .409, MC .957,
MJ .620 and CJ .812. Shared motion information may influence several terms.
Five of six slots force at least four shared selections. These are sensitivity
checks only. For 10F repeat frozen variants on independently annotated raw
sessions, separating discovery coverage from ranking at fixed budget.

## 10F.1 experimental boundaries

Run with a fresh output path. This replays cached ranking validation and
keeps every ranked anchor. No media processing or production changes.

~~~powershell
python -B adaptive_boundaries.py output/adaptive_discovery_10b.json output/dev_tests/my_recording/dev_test_v1/dense.json output/adaptive_evidence_10c.json output/adaptive_semantics_10d.json output/adaptive_ranking_10e2b.json --output output/adaptive_boundaries_10f1.json
python -B -m unittest test_adaptive_boundaries test_windows test_narrative_clip_boundaries test_adaptive_discovery test_adaptive_evidence test_adaptive_ranking test_ranking_ablation
~~~

Defaults fixed before the run (seconds): --minimum 8, --maximum 25,
--lookback 15, --lookahead 10, --quiet 2. Use --audio-factor 1 and
--motion-factor 1 to multiply each recording median. A second is active
if either raw mean exceeds its threshold. From an active anchor scan each
side independently for the nearest two consecutive complete quiet bins.
Use their midpoint, preferring the closest scdet timestamp inside that
half-open span (earlier on ties). A scene alone cannot trigger a cut.

Reuse windows.build_candidate_windows for the fixed [-10,+5] reference.
Fall back per side at gaps or absent quiet runs, both sides for missing
or quiet anchors. Clamp targets to the search range and recording, then
clamp duration, preserving start where possible and shifting to contain
the anchor bin. Constraints take priority over quiet or fixed targets.
Infeasible searches return no proposal. Invalid settings fail. Invalid
upstream caches fail replay rather than receiving fabricated observations.

Action denotes the contiguous active run containing the anchor, clipped
to the proposal. Setup and payoff denote remaining leading and trailing
time, possibly empty. These are heuristic partitions only. No Qwen, CLIP
or ASR values drive cuts. The annotation-based expansion-only planner is
unchanged. Overlaps are reported pairwise without merging or suppression.

Edited fixture in saved rank order. All originals last 15 s. Deltas are
seconds of context before / after, positive for additions.

| Anchor | Original | Proposal | Length | Delta | Start / end reason |
|---:|---|---|---:|---|---|
| 84 | 74-89 | 80.45-89 | 8.55 | -6.45 / 0 | quiet scene / fixed |
| 190 | 180-195 | 188-199 | 11 | -8 / +4 | quiet / quiet |
| 146 | 136-151 | 144-152 | 8 | -8 / +1 | quiet / fixed extended to minimum |
| 40 | 30-45 | 30-45 | 15 | 0 / 0 | fixed / fixed |
| 69 | 59-74 | 64.067-74 | 9.933 | -5.067 / 0 | quiet scene / fixed |
| 170 | 160-175 | 168-176 | 8 | -8 / +1 | quiet / quiet extended to minimum |

No overlaps in either set. Fixed targets here indicate no qualifying run.
At 170 the minimum moved the end from 174 to 176, outside the quiet span.
All five changes removed lead-in. One-second bins cannot establish precise
events, and shorter clips may lose setup. Compare both variants blindly
on unedited sessions before drawing conclusions about completeness or pace.

## 10F.2 blind boundary review

From the repository root, reproduce with a fresh folder under output.
The first command has already run locally. It reads JSON only.

~~~powershell
python -B blind_boundaries.py prepare output/adaptive_boundaries_10f1.json output/blind_10f2 --seed 1002
python -B -m unittest test_blind_boundaries test_adaptive_boundaries test_gameplay_boundary_evaluation test_clip_boundary_experiment test_human_boundary_benchmark test_evidence_quality
~~~

Python Random(seed) shuffles the complete report then independently shuffles
side assignments for differing windows. Keep private_key.json, seed, source,
this methodology and all results away from reviewers. The private key retains
the source claim, report digest, mapping and identical records. The review ID
binds the form to the key. Summary and export reconstruct the key first.
Use the original key and Python environment for reproducibility.

The edited fixture has six anchors, one identical pair (40 s) kept only for
audit and five eligible pairs. Mean planned adaptive minus fixed duration
is -5.903 s. Duration is descriptive. Different lengths and prior familiarity
can compromise blinding. No actual preferences or quality findings yet.

### Coordinator commands for later

Only export reads media. It checks source identity, stages ten neutral MP4s
using the existing horizontal experiment encoder and requires a fresh clips
directory. Keep the blank template and give each reviewer only a separate
copy of review.json and the clips folder. Never share the parent directory.

~~~powershell
python -B blind_boundaries.py export output/adaptive_boundaries_10f1.json output/blind_10f2 videos/my_recording.mp4
Copy-Item output/blind_10f2/review.json output/blind_10f2/responses.json
# After collecting that reviewer's completed responses
python -B blind_boundaries.py summary output/adaptive_boundaries_10f1.json output/blind_10f2 output/blind_10f2/responses.json
~~~

### Reviewer instructions (share this subsection only)

Watch each pair in listed order, A then B. Rate each video independently
before choosing a preference. Keep IDs, order and filenames intact. Edit
only ratings, flags, preference and optional comments in your JSON copy.

| Rating | 1 | 2 | 3 | 4 | 5 |
|---|---|---|---|---|---|
| Setup | No context | Confusing opening | Enough to follow | Clear lead-in | Immediately clear and economical |
| Action | Main action absent | Major part lost | Core visible | Minor cut only | Complete throughout |
| Payoff | Outcome absent | Outcome mostly lost | Outcome inferable | Clear but rushed | Full natural resolution |
| Pacing | Unwatchably slow or rushed | Frequent drag or jumps | Acceptable rhythm | One minor lull or rush | Consistently well timed |
| Publishability | Discard | Major re-edit | Usable after edits | Minor polish | Publish as shown |

Use true for each observed issue, false for checked and absent, null if
unassessed. Use preference "A", "B", "tie" for equal merit or "uncertain"
when unable to judge. Use null for unanswered fields. Length alone is
neither a benefit nor a flaw.

### Summary interpretation

Responses count non-null preferences including uncertainty. Each paired
criterion uses both available ratings independently of preference, reporting
adaptive minus fixed with its own sample count. Failure means are positive
fractions among assessed flags by variant. Identical pairs never enter these
statistics. Summaries are private, per reviewer and exploratory. Independent
unedited gameplay validation remains deferred.

## 10G.1 unified benchmark

From the repository root, choose a fresh output name for each run.

~~~powershell
python -B adaptive_benchmark.py output --dense output/dev_tests/my_recording/dev_test_v1/dense.json --shared output/shared_analysis_v1.json --split development --key output/blind_10f2/private_key.json --responses output/blind_10f2/review.json --output output/adaptive_benchmark_10g1_repeat.json
python -B -m unittest test_adaptive_benchmark test_evaluate_candidate_events test_evidence_quality test_ranking_ablation test_adaptive_ranking test_adaptive_boundaries test_blind_boundaries test_adaptive_discovery test_adaptive_evidence test_adaptive_semantics
~~~

The runner replays cached joins, default ranking, equal-weight ablations
and default boundary planning. It checks canonical equality and input
digests, not source bytes. It rejects mismatches and underfilled selections.
No video or model access. The benchmark is private because it can unblind
review results.

- Discovery compares five frozen audio anchors with six expanded proposals
  on edited BedWars. The extra anchor is 190 s. Neither has repeated times.
- Ranking at K=5 preserves frozen chronological selection (40, 69, 84,
  146, 170). No original full-pool rank is inferred. Expanded audio orders
  84, 170, 190, 146, 69, 40. Audio plus motion and full both order 84,
  190, 146, 40, 69, 170. All three retain four frozen selections.
  The report includes 10E.3A comparisons against full including tie-aware
  Spearman (expanded audio .371, two-feature 1).
- Boundaries compare all six anchors independently of K. Positive context
  deltas add footage. Five changed pairs average 5.903 s shorter. One
  identical pair is excluded. The blank form supplies no quality judgments.
- Performance records historical CPU stage times separately (ASR 39.98 s,
  CLIP 92.65 s, language 541.50 s counted once). No end-to-end, benchmark
  wall time, GPU or memory measurement was supplied. Optional --measurements
  accepts JSON with semantics_sha256 (inputs.semantics) and runs, each with
  device cpu or gpu, mode cached_aggregation or end_to_end, seconds and
  optional peak_rss_bytes and peak_vram_bytes. These are external claims.

For 10G.2 keep each unedited session in a separate folder with the same
six artifact filenames listed in adaptive_benchmark.FILES plus .json.
Supply its dense and shared paths. Assign development or held_out before
review and maintain a separate session register. Never tune on held-out
results. Add --review with a complete independent recording-review v1
matching the source and split. Optional --key and --responses must match
the same blind boundary plan. Omit both when unavailable.

Each distinct certain event interval counts once regardless of rating.
Reuse inclusive zero-tolerance one-to-one matching. Unmatched predictions
inside already credited regions are duplicate hits. Missing, partial or
no-certain-event reviews leave event metrics unavailable with reasons.
Report discovery precision, recall and F1 separately from selected-set
precision@5 and recall@5. Paired ratings use adaptive minus fixed.
The edited fixture establishes reproducibility only.

## 10H.1 experimental hardware selection

Run from the checkout with the intended interpreter. Omit --output for
stdout only or choose a fresh filename in an existing directory. Keep the
report local because it includes machine paths.

~~~powershell
python -B hardware_capabilities.py --device auto --output output/hardware_desktop_10h1.json
python -B hardware_capabilities.py --device cpu --visual cuda
python -B -m unittest test_hardware_capabilities test_gpu_check test_gpu_runtime_check test_deployment_check test_environment_check
~~~

--transcription, --visual, --language and --encoding override --device.
CPU explicitly selects CPU. Auto requires NVIDIA hardware and driver,
software prerequisites, reported support, an implemented adapter and
a verified workload for that stage. Otherwise CPU is proposed even if
CPU prerequisites are missing. Explicit cuda instead returns a null device,
an error and nonzero exit. No CLI flag can assert verification. Production
does not consume these recommendations.

The report reuses gpu_check XML parsing and environment_check metadata.
It queries PATH tools and the current interpreter independently of desktop
private resources. Driver CUDA describes driver capability. Installed Torch
and CTranslate2 are queried in bounded child processes for CUDA availability
and visible CUDA device count respectively. Queries may load driver libraries
but never request tensors or run models. Missing or failed probes leave
support unknown. FFmpeg hardware-family names use encoder suffixes and
can include software implementations. The list is not exhaustive.
verified=null means untested.

Faster-whisper accepts a device, CLIP can choose CUDA, the language adapter
is CPU-only and both exporters use libx264. On the laptop, the RTX 5060 was
visible but Torch reported no CUDA build, CTranslate2 was absent and NVENC
was only advertised. All proposals were CPU.

10H.2 should verify each intended workload separately with explicit approval,
including transcription compute types, model outputs and encoder compatibility.
Bind checks to stage, hardware, driver, executable and package versions.
Invalidate on changes. Measure memory and timing separately. Arithmetic
alone cannot certify a workload.

## 10H.2A isolated Windows CUDA environment

Use standard CPython 3.14 AMD64. From the repository root in PowerShell,
check python points to that installation. Use a fresh ignored environment.
If the desktop already has .venv-gpu, preserve it and substitute
.venv-gpu-10h2a throughout. Never install this over the production or
previous desktop environment. Allow about 2.8 GB download plus disk
space for extraction. Use a new report filename on repeat runs.

~~~powershell
python -c "import sys, platform; print(sys.executable,sys.version,platform.machine())"
if (Test-Path .venv-gpu) { throw 'Choose a new environment name first' }
python -m venv .venv-gpu
.\.venv-gpu\Scripts\python.exe -B -m pip --isolated --disable-pip-version-check --require-virtualenv install --no-cache-dir --only-binary=:all: --index-url https://pypi.org/simple --progress-bar off -r requirements-gpu-10h2a.txt
.\.venv-gpu\Scripts\python.exe -B -m pip check
.\.venv-gpu\Scripts\python.exe -B -c "import torch,sys; print(sys.executable,torch.__version__,torch.version.cuda,torch.cuda.is_available(),torch.cuda.get_arch_list()); print(torch.cuda.get_device_name(0),torch.cuda.get_device_capability(0)) if torch.cuda.is_available() else None"
New-Item -ItemType Directory -Force output | Out-Null
.\.venv-gpu\Scripts\python.exe -B hardware_capabilities.py --output output/hardware_desktop_10h2a.json
~~~

The [PyTorch cu128 index](https://download.pytorch.org/whl/cu128/torch/)
publishes the CPython 3.14 Windows x64 wheel and SHA-256. The manifest
pins that URL and nine required Python dependencies from PyPI. pip comes
from venv. No torchvision, torchaudio, ASR, Transformers or model downloads.
The [2.11 architecture table](https://github.com/pytorch/pytorch/blob/v2.11.0/RELEASE.md)
lists Blackwell 12.0 and Ampere 8.6 for CUDA 12.8.
[NVIDIA device capabilities](https://developer.nvidia.com/cuda/gpus) place
the 5060 at 12.0 and the 4090 at 8.9. [Ada compatibility](https://docs.nvidia.com/cuda/ada-compatibility-guide/index.html)
allows 8.6 cubins on 8.9. [Driver compatibility](https://docs.nvidia.com/deploy/cuda-compatibility/minor-version-compatibility.html)
permits newer drivers to run older CUDA builds. The driver display does
not select the wheel or establish the installed toolkit version.

Keep this test pin separate from requirements-clip.txt and requirements-language.txt
(torch 2.13.0) and multiframe torchvision. [CTranslate2 4.8.2](https://pypi.org/project/ctranslate2/4.8.2/#files)
has a cp314 Windows x64 wheel. [faster-whisper 1.2.1](https://pypi.org/project/faster-whisper/1.2.1/)
and [Transformers 4.57.6](https://pypi.org/project/transformers/4.57.6/)
publish universal wheels. Their declared ranges overlap at tokenizers
0.22.2 and huggingface-hub 0.36.2. This does not verify the full dependency
closure. Faster-whisper specifies CUDA 12 cuBLAS and cuDNN 9 while the
[CTranslate2 installation guide](https://opennmt.net/CTranslate2/installation.html)
mentions cuDNN 8 for convolution. Verify exact wheel DLL resolution and
architecture separately before combining environments. Do not assume
Torch private DLLs serve other packages.

10H.2B should verify small device arithmetic, synchronization and comparison
against CPU on each machine with approval. Check workload compatibility
separately before changing device policy. No operational or speed claim.

## 10H.2B bounded CUDA verification

Use a fresh ignored report path. Run one command for the intended machine
from the checkout with the 10H.2A environment. The example desktop uses
the parallel environment name to preserve its earlier installation.

~~~powershell
# Laptop
.\.venv-gpu\Scripts\python.exe -B gpu_runtime_check.py --verify-report output/gpu_verification_10h2b.json
# RTX 4090 desktop (pending)
.\.venv-gpu-10h2a\Scripts\python.exe -B gpu_runtime_check.py --device cuda:0 --verify-report output/gpu_verification_4090_10h2b.json
# Original interpreter, mocked regression tests
python -B -m unittest test_cuda_verification test_gpu_runtime_check test_hardware_capabilities test_deployment_check test_gpu_check test_environment_check
~~~

Default tiny arithmetic and --check-only retain their earlier meanings.
--verify-report is exclusive with --check-only. It requires a compatible
compiled SM and at least 512 MiB free before each size. Failed verification
returns nonzero. Inspect status and error before using any measurements.
No CPU fallback. Use a dedicated process because precision and thread
settings apply to that process. No models, inference or media.

Two square FP32 inputs per size come from a CPU generator seeded by the
side length, uniform in [-0.5, 0.5). Check device placement, both transfers,
addition, multiplication, row sums, mean and matmul. Compare finite results
elementwise with abs(GPU-CPU) <= 1e-4 + 1e-4 * abs(CPU). Highest FP32
matmul precision disables TF32. Two warmups and seven timed repetitions
per operation use median wall milliseconds with CUDA synchronization on
both sides. GPU compute includes dispatch and result allocation with inputs
resident. Upload copies both inputs and download copies one output.
Inclusive independently times upload, matmul and download. Ratios divide
CPU matmul median by the corresponding GPU median.

### Laptop sample

Windows 11, Ryzen 9 270 (4 intra-op, 8 inter-op threads), RTX 5060 Laptop
GPU (12.0), driver 621.40, Python 3.14.0 and torch 2.11.0+cu128.
All 28 checks passed. Matmul max/mean absolute error by size below.

| N | CPU ms | GPU ms | Upload ms | Download ms | Inclusive ms | Compute x | Inclusive x | Max / mean error |
|---:|---:|---:|---:|---:|---:|---:|---:|---|
| 256 | 0.3140 | 0.1061 | 0.4520 | 0.2374 | 0.8262 | 2.96 | 0.38 | 2.38e-6 / 2.03e-7 |
| 512 | 1.5522 | 0.0872 | 1.3764 | 0.6964 | 2.5079 | 17.80 | 0.62 | 3.34e-6 / 3.11e-7 |
| 1024 | 12.1856 | 0.3840 | 4.8987 | 2.5011 | 8.2289 | 31.73 | 1.48 | 5.96e-6 / 6.29e-7 |
| 2048 | 118.4959 | 4.1617 | 9.8296 | 4.9115 | 7.4458 | 28.47 | 15.91 | 4.39e-5 / 2.25e-6 |

Row sums reached 7.63e-6 maximum absolute error. Other non-matmul
checks had zero observed error. PyTorch peak allocated/reserved memory
was 104.125/126 MiB. CUDA device-wide free memory was 7385120768 bytes
of 8518369280 before workloads and 7219445760 afterward. Device snapshots
include other usage and cannot measure process peaks.

At 2048 the inclusive median was below the isolated upload median.
Separate runs are variable and non-additive. Repeat under controlled
conditions before interpreting ratios. These are synthetic timings only.
10H.2C should repeat on the desktop, examine timing stability and define
separate approved workload checks. Generic arithmetic never verifies
transcription, CLIP, language or NVENC or enables production acceleration.

### 10H.2C.1 Transcription environment

Windows AMD64, standard CPython 3.14. On a fresh RTX 4090 machine run from
the repository root in PowerShell. Skip the first three lines for an already
verified 10H.2A environment and set $gpu to the same relative path.
Use new report names on every retry. Keep the venv and reports local.

```powershell
py -3.14 -m venv .venv-gpu
$gpu = '.\.venv-gpu\Scripts\python.exe'
& $gpu -m pip --isolated --require-virtualenv install --only-binary=:all: --index-url https://pypi.org/simple -r requirements-gpu-10h2a.txt
New-Item -ItemType Directory -Force output | Out-Null
& $gpu -m pip list --format=json | Out-File -Encoding utf8 -NoClobber output/before_desktop.json
& $gpu -m pip --isolated --require-virtualenv install --only-binary=:all: --index-url https://pypi.org/simple -r requirements-gpu-transcription-10h2c1.txt
& $gpu -m pip check
& $gpu hardware_capabilities.py --transcription-details --output output/transcription_desktop.json
& $gpu gpu_runtime_check.py --verify-report output/cuda_desktop.json
```

The base manifest pins the official PyTorch cu128 wheel by digest.
[CT2 4.8.2](https://pypi.org/project/ctranslate2/4.8.2/#files) provides
cp314-win_amd64. [faster-whisper 1.2.1](https://pypi.org/project/faster-whisper/1.2.1/)
is pure Python and specifies CUDA 12 cuBLAS and cuDNN 9 for recent CT2.
The older cuDNN 8 guidance in the [installation guide](https://opennmt.net/CTranslate2/installation.html)
does not match this Windows wheel. The optional child probe holds absolute
WinDLL handles for Torch's CUDA 12 runtime, cuBLAS Lt and cuBLAS, then
CT2's cuDNN 9.10.2. No PATH edits. Keep Torch workloads separate because
Torch ships a different cuDNN 9 build. Lazy component resolution remains untested.

[NVIDIA architectures](https://developer.nvidia.com/cuda/gpus) and the
[cuDNN matrix](https://docs.nvidia.com/deeplearning/cudnn/backend/v9.10.2/reference/support-matrix.html)
cover Ada 8.9 and Blackwell 12.0 with CUDA 12.8. Check the actual CT2 wheel
on each machine. FP32, FP16, INT8 with FP16 or FP32 are [candidate types](https://opennmt.net/CTranslate2/quantization.html).
Use the per-device query before choosing any of them.

**Initial hardware availability incident.** On Python 3.14.0 the laptop added
18 wheels (85,114,937 bytes). Both imports, four DLL loads and pip check passed.
Windows reported `CM_PROB_PHANTOM` for the RTX 5060 Laptop with only Radeon
active. CT2 detected zero devices and the PyTorch check stopped before
arithmetic. The cause remains unconfirmed.

**Successful manual retry.** After NVIDIA availability was restored,
`output/transcription_retry.json` recorded one NVIDIA GeForce RTX 5060 Laptop GPU
with driver 621.47 (driver-reported CUDA 13.5). PyTorch reported CUDA available.
The CUDA 12 runtime, cuBLAS, cuBLAS Lt and cuDNN 9 loaded successfully.
CTranslate2 detected one CUDA device and reported seven supported compute types:
`bfloat16`, `float16`, `float32`, `int8`, `int8_bfloat16`, `int8_float16` and
`int8_float32`.

`output/cuda_retry.json` confirmed PyTorch 2.11.0+cu128 (CUDA build 12.8)
was preserved. All 28 synthetic correctness checks passed on `cuda:0`
(compute capability 12.0) across sizes 256, 512, 1024 and 2048.

### 10H.2C.2 Offline transcription benchmark

From the repository root on Windows, use the verified 10H.2C.1 environment.
For an RTX 4090 repeat, recreate that environment with the pinned manifests
above. Supply the identical videos/my_recording.mp4, output/shared_analysis_v1.json
and local output/transcription_models/models--Systran--faster-whisper-small.en/snapshots/d1d751a5f8271d482d14ca55d9e2deeebbae577f
directory (config.json, model.bin, tokenizer.json and vocabulary.txt).
Check the active GPU, power cap, CT2 device 0 compute types and CUDA arithmetic
on that machine first. Use a fresh output name for every run.

```powershell
$gpu = '.\.venv-gpu\Scripts\python.exe'
nvidia-smi
& $gpu -B hardware_capabilities.py --transcription-details
& $gpu -B gpu_runtime_check.py --verify-report output/cuda_prebench_desktop.json
& $gpu -B transcription_benchmark.py --output output/transcription_benchmark_desktop.json
```

Laptop command: `.\.venv-gpu\Scripts\python.exe -B transcription_benchmark.py`.
The default report output/transcription_benchmark_10h2c2.json references nine
transcripts in its sibling directory with the suffix _runs. The runner checks the
recording SHA-256 and model revision against saved ASR provenance and pins
the local weights digest. Additional model file hashes are recorded for comparison.
Only use trusted local files. Offline loading bypasses the production download helper.

One FFmpeg mono 16 kHz extraction and WAV decode supplies all trials.
Fixed serial order below, four CPU threads, one model worker, device 0,
English transcription, beam 5, temperature 0, VAD on, word timestamps off.
Each loaded model first transcribes the opening 30 seconds. CUDA FP32 must
produce validated speech before full trials. Each timed call includes VAD
and complete generation. Exclude imports, model setup, warm-up, validation,
serialization and cleanup from inference. Stage totals add shared preparation
once and one initialization to three timed calls per configuration. These
are component sums, not cold-start wall times. Sampling and fixed order
may introduce overhead and thermal bias. The historical CPU INT8 time
included setup and other work and is excluded from speedups.

#### Recorded laptop results

RTX 5060 Laptop, driver 621.47, WDDM, AC connected, 90 W reported cap.
Python 3.14.0, faster-whisper 1.2.1 and CTranslate2 4.8.2. The shared
231.4333125 s PCM input took 0.245 s to prepare. CT2 confirmed requested
placement and precision before and after inference. All three warm-ups
produced five segments each. Each full run produced 17 valid chronological
segments, identical within each configuration. An earlier attempt finished
generation but could not serialize the infinite VAD limit. Its transcripts
remain separate. The table uses only the complete retry with the unchanged
limit represented as `unbounded`.

| Backend | Init s | Inference s in order | Median s | Stage total s | Speedup | Reduction | RTF | Audio s/s |
|---|---:|---|---:|---:|---:|---:|---:|---:|
| CUDA FP32 | 0.842 | 3.895, 3.939, 3.912 | 3.912 | 12.832 | 6.44x | 84.48% | 0.01690 | 59.16 |
| CPU FP32 | 0.621 | 25.809, 25.200, 24.889 | 25.200 | 76.765 | 1x | 0% | 0.10889 | 9.18 |
| CUDA FP16 | 0.622 | 3.104, 3.087, 3.088 | 3.088 | 10.147 | 8.16x | 87.75% | 0.01334 | 74.95 |

Speedup divides fresh CPU median by each median. RTF divides median by PCM
duration. NVIDIA-SMI device MiB before / loaded / highest sampled / after
cleanup were 0 / 1212 / 1416 / 104 for CUDA FP32, 104 throughout CPU and
104 / 680 / 754 / 114 for CUDA FP16. Windows process working set sampled
maxima were 689, 1768 and 1004 MiB respectively. Polling waits 400 ms after
each reading and can miss peaks. WDDM device totals include other processes
and retained allocations. No per-process GPU attribution or allocator peaks.

Compare each GPU run to CPU run one. Case-fold and tokenize Unicode letters
and digits, splitting punctuation and underscores. Word Levenshtein edits
divided by CPU words were 0/340 for FP32 and 1/340 for FP16 ("hello sir"
versus "hello star" at 162.93–183.65 s). Align exact normalized segments
in order with SequenceMatcher, excluding repeated or empty strings. All
17 FP32 and 16 FP16 matched segments had zero start and end shifts. The
changed FP16 segment and its CPU counterpart remain unmatched by that rule.
No missing outputs or invalid timestamps. CPU agreement cannot establish
accuracy without an independent transcript.

Prefer FP16 for further throughput experiments, retaining FP32 as the
agreement reference. Results cover this edited recording and machine only.
No automatic GPU selection, RTX 4090 verification or production changes.

### 10H.2D Offline CLIP benchmark

From the repository root on Windows AMD64, start with the verified 10H.2C.1
environment above. PyPI provides a universal Transformers wheel, cp314 Pillow
and regex, and cp310-abi3 safetensors for CPython 3.14. The additive manifest
pins hashes for those four wheels (19,870,562 bytes). No torchvision needed.
For the RTX 4090 repeat, recreate the pinned environment on that machine,
check GPU visibility and use fresh output names. Supply the same
`videos/my_recording.mp4`, `output/clip_semantic_timeline.json`,
`output/clip_frames/000001.png` through `000232.png` and trusted local
`output/clip_model_cache/models--openai--clip-vit-base-patch32/snapshots/3d74acf9a28c67741b2f4f2ea7635f0aaf6f0268/`.
FFmpeg and ffprobe must be available. Run each command only after the preceding check succeeds.

```powershell
$gpu = '.\.venv-gpu\Scripts\python.exe'
nvidia-smi
& $gpu -m pip --isolated --disable-pip-version-check --require-virtualenv install --no-cache-dir --only-binary=:all: --no-deps --require-hashes --index-url https://pypi.org/simple -r requirements-gpu-visual-10h2d.txt
& $gpu -m pip check
& $gpu -B hardware_capabilities.py --transcription-details
& $gpu -B gpu_runtime_check.py --verify-report output/cuda_visual_desktop.json
& $gpu -B visual_benchmark.py --output output/clip_desktop.json
```

Laptop run: `.\.venv-gpu\Scripts\python.exe -B visual_benchmark.py`.
The default output/visual_benchmark_10h2d.json stores configuration, RGB and
snapshot hashes, actual timings, memory bytes and disagreements. Its sibling
directory stores first-trial observations. All repeats returned identical
rows within each configuration. Use a new filename and unused sibling directory.

The source digest and 0–231 s grid match the frozen timeline. Each cached
PNG's RGB bytes matched the source decoded with `fps=1:start_time=0:round=up`.
That verification pass is excluded. Shared costs were PNG decode 6.738 s,
slow RGB processor (224 px center crop and snapshot normalization) 4.529 s,
and processor setup/tokenization 0.146 s. The historical 92.65 s included
source extraction and repeated text processing and is unsuitable for speedups.

Both CUDA precisions passed two batch-one frames against the direct model
forward with exact logits before measurements. Check placement, dtype and
finite 512-dimensional normalized embeddings. Compute the seven frozen
text embeddings once per trial since the prompts are invariant in eval mode.
Use the same projected L2 normalization, scaled text-image dot products and
semantic_clip softmax/tie ordering on every device. Four CPU threads,
inference mode, highest FP32 matmul precision, TF32 disabled. Serial order
below, one batch warm-up then three full trials each. Batch 16 ends with 8.
Synchronize CUDA around each timed operation. Image includes normalization.
Stage sums shared costs, one measured model initialization and per-trial input
transfer/cast, text, image, similarity and CPU result materialization.
This estimates one complete cached-input pass. Excludes warm-up, validation,
memory polling, report writes and cleanup. Shared costs and initialization
were measured once, so ranges reflect trial variation only.

RTX 5060 Laptop, 8151 MiB, driver 621.47, AC, 90 W reported at execution.
Medians below. Speedups use the matching fresh CPU median. Top-3 requires
the same unordered set. Memory columns are MiB.

| Device / batch | Image s | FPS | Image gain | Stage s | Stage gain | Top-1 / top-3 vs CPU (232) | Sampled device | Torch allocated / reserved peaks |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| CPU FP32 1 | 10.853 | 21.4 | 1x | 22.424 | 1x | 232 / 232 | — | — |
| CUDA FP32 1 | 1.222 | 189.9 | 8.88x | 13.262 | 1.69x | 232 / 232 | 1749 | 592 / 634 |
| CUDA FP16 1 | 1.208 | 192.1 | 8.99x | 12.987 | 1.73x | 227 / 229 | 1435 | 310 / 320 |
| CUDA FP16 4 | 0.283 | 820.0 | 38.36x | 12.032 | 1.86x | 226 / 229 | 1435 | 316 / 320 |
| CUDA FP16 8 | 0.142 | 1636.8 | 76.57x | 11.892 | 1.89x | 228 / 230 | 1459 | 320 / 344 |
| CUDA FP16 16 | 0.104 | 2231.7 | 104.40x | 11.844 | 1.89x | 227 / 228 | 1459 | 332 / 344 |

Device-wide usage sampled after each batch includes other allocations and
can miss peaks. PyTorch allocator peaks reset after warm-up. Device usage
returned to about 1137 MiB after each cleanup. A 3 GiB free-memory guard
precedes CUDA model initialization. No batch 32 trial.

FP32 maximum logit error was 0.0000496. FP16 batch one reached 0.05018
(mean 0.01272), with minimum image cosine 0.9999917. At 11 s CPU favored
victory by 0.02734 while FP16 tied and selected death by prompt order.
FP16 batches 4/8/16 matched batch-one winners on 231/229/230 frames and
top-three sets on 232/231/231. Try batch 4 for throughput with low allocator
usage and stable FP16 results. Batch 16 saved only 0.188 s inclusive over 4.
Keep FP32 batch one for CPU agreement. No independent labels establish
event accuracy. One edited recording and fixed trial order limit conclusions.
No desktop GPU result or production device selection follows from this run.

### 10H.2E Offline Qwen benchmark

From the repository root on the RTX 4090 desktop, reproduce the pinned Windows
AMD64 3.14 environment through 10H.2D. Bring the same
`output/shared_analysis_v1.json` and trusted local directory
`output/language_model_cache/models--Qwen--Qwen2.5-1.5B-Instruct/snapshots/989aa7980e4cf806f80c7fef2b1adb7bc71aa306/`
(config, generation config, tokenizer JSON files, merges, vocab and model.safetensors).
No extra attention package or model download is required. Verify CUDA first.
Choose fresh filenames for each run.

```powershell
$gpu = '.\.venv-gpu\Scripts\python.exe'
nvidia-smi
& $gpu -m pip check
& $gpu -B hardware_capabilities.py --transcription-details
& $gpu -B gpu_runtime_check.py --verify-report output/cuda_language_desktop.json
& $gpu -B language_benchmark.py --output output/language_desktop.json
```

Laptop invocation: `.\.venv-gpu\Scripts\python.exe -B language_benchmark.py`.
See output/language_benchmark_10h2e.json and its same-stem directory for
run summaries and per-segment text, token IDs, timing and strict parse results.
The runner checks the saved transcript/contract signature, hashes snapshot
files and checks the weight digest. It uses the original 19 segments with
previous/next context, language-v1 system prompt, standard Qwen chat template
and generation prompt, no truncation or padding, 4096 input limit, at most
160 new tokens and EOS as pad. Greedy decoding overrides the snapshot's
sampling default. Transformers warns about inactive temperature, top-p
and top-k settings. No repair, scoring changes or reranking.

Qwen/Qwen2.5-1.5B-Instruct stores 1,543,714,304 parameters as BF16.
Budget batch one for weights plus two KV tensors across 28 layers, two
KV heads, head width 128 and up to 4256 tokens, plus a conservative
1280 MiB allowance for activations, buffers and runtime overhead.
The guard checks free memory after CUDA initialization and again before
model load. The allowance is an estimate, not a guarantee.

Four CPU threads, highest matmul precision, TF32 disabled. Run serially
in FP16 CUDA, optional FP32 CUDA, CPU FP32 order. Each configuration loads
once and warms up on the first two segments, requiring valid scores before
the full workload. Use evaluation and inference mode. Generation includes
prefill and complete autoregressive decode with explicit CUDA synchronization.
Stage sums one tokenizer/model initialization and 19 prompt, transfer,
generation, result copy, text decode and parse intervals per trial. Excludes
warm-up, imports, identity checks, file I/O for results and cleanup.
GPU trials reuse the same initialization measurement. Segment latency
excludes initialization. Compare GPU medians with one fresh CPU trial,
not the historical 541.50 s. Device-wide samples every ~200 ms can miss
peaks and include other programs. PyTorch allocator peaks reset after warm-up.

#### Laptop results

RTX 5060 Laptop, 8151 MiB, driver 621.47, AC, 90 W reported during the
benchmark. Python 3.14.0, PyTorch 2.11.0+cu128, Transformers 4.57.6,
native SDPA on both devices. CUDA had 7043 MiB free after initialization.
FP32 required an estimated 7402 MiB (5889 weights, 233 KV, 1280 reserve),
so it was skipped. FP16 required 4341 MiB (2944, 116, 1280 before rounding).

| Configuration | Tokenizer / model s | Generation s | Generated tokens/s | Stage s | Median segment s (range) |
|---|---:|---:|---:|---:|---:|
| CUDA FP16, three trials | 0.235 / 3.139 | 24.382, 24.266, 24.491 | 34.53 median | 27.783, 27.665, 27.889 | 1.275 (1.241–1.486) |
| CPU FP32, one trial | 0.198 / 5.671 | 316.408 | 2.66 | 322.310 | 16.413 (16.123–18.606) |

Each trial consumed 6474 input tokens and generated 842. Median GPU generation
was 12.98x faster (92.29% less time), stage 11.60x (91.38% less time).
Device-wide MiB before load / loaded / sampled maximum / cleanup:
1081 / 4215 / 4299 / 1137. Torch peak allocated / reserved: 2994 / 3184 MiB.

All 76 measured responses passed strict parsing. Every GPU trial matched
all 19 CPU token sequences and vectors. All four dimensions had zero mean
and maximum absolute differences. Seven distinct vectors occurred per trial.
The same relevance/humor/reaction/narrative_context vector (0.9, 0.2, 0.7, 0.8)
occurred 13/19 times, reproducing the historical concentration. Matching
responses cannot establish identical internal logits or semantic accuracy.
Use CUDA FP16 batch one for further experiments on this hardware. Larger
batches, RTX 4090 results and independent judgments remain open. One edited
video and one CPU timing limit generalization. No production activation.

### 10H.3 Offline H.264 export benchmark

Run from the repository root in PowerShell. On the RTX 4090 desktop copy
the identical videos/my_recording.mp4 and output/shared_analysis_v1.json.
Use the original Python environment, FFmpeg and FFprobe on PATH (laptop
Gyan 9.0 full), NVIDIA driver and nvidia-smi. No ML environment needed.
Check for libx264, h264_nvenc with P4/P6, SSIM and PSNR. VMAF is optional.
Use a fresh name and allow several GB of disk space.

```powershell
nvidia-smi
ffmpeg -hide_banner -encoders | Select-String 'libx264|h264_nvenc'
ffmpeg -hide_banner -h encoder=h264_nvenc
python -B encoding_benchmark.py --name encoding_benchmark_desktop
```

Laptop command: `python -B encoding_benchmark.py`. The default report
output/encoding_benchmark_10h3.json records the source and plans, exact FFmpeg
commands, diagnostics, trial order (rotate x264, P4, P6 left each round),
probe data and telemetry triples (device MiB, encoder %, watts).
The trial directory is exclusive. For manual comparison open
`output/encoding_benchmark_10h3/trials/` and compare portrait_x264_1.mp4
with portrait_p4_1.mp4 and portrait_p6_1.mp4 at native size. Repeat with
longform_*.mp4. Inspect fast pans, text edges and lip-sync around the
74 s join. No human playback judgment or publishing-platform validation.

Reuse the existing source checks and plans. Encoder commands mirror the
inline exporters with no overwrite and extra diagnostics. No hardware
decode or GPU filtering. Five-second portrait warm-up per configuration,
then three full trials each. Portrait uses the first 30–45 s window and
production center crop (1080×1920, 44.1 kHz). Landscape uses 25–99 and
131–185 s (1920×1080, CFR, PCM stereo 48 kHz MKVs, concat with video copy).
Both are 60 fps yuv420p, stereo AAC 192k and fast-start MP4. Compare
libx264 fast CRF 18 with h264_nvenc P4 and P6, HQ tune, VBR CQ 19,
-b:v 0. CRF and CQ are distinct controls. Times sum complete FFmpeg processes
including concat, excluding probes, quality analysis and Python orchestration.
FPS divides decoded frames by wall seconds. Real-time multiple divides
output duration by wall seconds. No isolated encoder timings.

Full FFprobe frame reads check decoded counts, monotonic 60 Hz presentation
and accumulated audio sample times within 2 ms. Stream starts must be within
25 ms of zero, durations and A/V differences within 50 ms. Compare against
source seeks with the same crop or concatenated intervals on a common
60 Hz frame grid. Use all frames for SSIM/PSNR and every fifth for VMAF.
Reuse metrics only for identical compressed video SHA-256 within a workload.
Device samples include all processes and can miss peaks. No CPU utilization
estimate. Timings are local measurements with possible background load.

#### RTX 5060 Laptop results

Driver 621.47, 8151 MiB, AC, 88 W cap at benchmark start. FFmpeg identified
h264_nvenc on the encoded streams. Peak sampled dedicated encoder utilization
was 100%, device usage 289 MiB and power 33.93 W across NVENC trials.
One five-second smoke clip and all three warm-ups passed. The 18 timed MP4s
decoded as H.264 High 4.2, yuv420p with stereo AAC and fast-start.
Portrait had 900 frames and matched 15 s streams. Landscape had 7680 frames,
127.999 s video and 128 s audio. Maximum measured video grid drift was
0.34 ms or less. Each configuration repeated the same video payload three times.

| Workload | Encoder | Median s (range) | Speedup | File MB | Video Mbps | SSIM | PSNR dB | VMAF |
|---|---|---:|---:|---:|---:|---:|---:|---:|
| Portrait | x264 | 8.934 (8.744–8.955) | 1x | 25.26 | 13.26 | .993785 | 47.77 | 99.56 |
| Portrait | P4 | 2.198 (2.180–2.322) | 4.06x | 46.10 | 24.37 | .996454 | 51.98 | 99.91 |
| Portrait | P6 | 3.664 (3.662–3.694) | 2.44x | 49.02 | 25.93 | .996695 | 52.32 | 99.91 |
| Landscape | x264 | 70.533 (70.317–70.603) | 1x | 217.90 | 13.41 | .993356 | 46.69 | 99.23 |
| Landscape | P4 | 15.776 (15.699–15.833) | 4.47x | 424.41 | 26.31 | .995980 | 50.89 | 99.66 |
| Landscape | P6 | 28.659 (28.480–29.504) | 2.46x | 435.71 | 27.02 | .996163 | 51.12 | 99.67 |

P4 is the experimental speed choice. P6 gained at most 0.34 dB PSNR over
P4 at higher size and runtime. P4 files grew 82.5% and 94.8% versus x264.
These are different operating points on one edited recording. Neither
perceptual equivalence nor equal-quality speedup was established. The first
run stores its recommendation alongside the report in
`encoding_benchmark_10h3/recommendation.json`. Future runs include it inline.
