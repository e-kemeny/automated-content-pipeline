# Gameplay Content Pipeline

A Python engineering and research project for gameplay analysis and reusable video exports.

> 🚧 **In Development**

## Overview

Gameplay Content Pipeline is being built incrementally toward an automated workflow from gameplay footage to edited content. The current export workflow consumes persisted shared analysis to produce reviewable clips and a chronological assembled video, without rerunning analysis.

## Current Progress

- Portable file handling with `pathlib` and video duration probing with ffprobe.
- FFmpeg-based mono 16 kHz audio extraction and per-second audio activity/spike scoring against a rolling five-second baseline.
- FFmpeg scene-change detection and normalized multimodal ranking with experimental **70% audio / 30% visual** weighting. Each audio candidate uses the strongest nearby visual evidence within ±5 seconds.
- Greedy score-ranked selection with **15-second minimum separation** to suppress redundant highlights, followed by chronological output.
- Automatic Audio + Scene clip generation: 10 seconds before each selected event and 5 seconds after, clamped to video bounds.
- Human-labeled Top-5 and Top-10 evaluation, diagnostic clips for error analysis, and a terminal tool for human interval annotations.
- Shared Analysis V1 persists source identity, visual/acoustic evidence, timestamped speech, independent language signals, semantic events, candidate windows, and provenance. Missing signals remain explicitly not_analyzed.
- Optional local English transcription and experimental contextual relevance, humor, reaction, and narrative-context scoring are implemented as separate cached analysis stages.
- Shorts and Long-form exporters validate saved evidence and source identity, write manifests, and reuse verified outputs. The unified CLI delegates to both.

The Audio + Scene clip generation above describes the original main.py runner.
The current saved shared-analysis artifact instead contains **five preselected
Audio-only anchors** (40, 69, 84, 146, 170 seconds), not a complete candidate pool
or fresh multimodal ranking. Export does not reconstruct missing evidence.
Shorts can consume an explicitly declared compatible complete pool, but that is
not what this artifact contains; Long-form V1 uses preselected anchors.

**Shorts defaults to horizontal highlight MP4s**, retaining the source aspect
ratio, with fixed [-10,+5] second context. Optional vertical center cropping is
available through export_shorts.py --format vertical. Long-form expands anchors by 15 seconds
on each side, merges gaps up to 5 seconds, and assembles chronological footage.
This is a baseline assembly policy, not a validated narrative editor.

Not implemented: intelligent reframing, subtitles, music, publishing, a GUI, or
semantic/language-driven selection and validated narrative editing.

## Experimental Evaluation

The V1 harness matches predicted timestamps to human labels with ±5-second tolerance and one match per ground-truth event, reporting precision, recall, and F1. Both cutoffs use the same greedy selection rules.

An evaluation-only motion experiment samples **5 FPS at 160×90 grayscale**, measures mean absolute consecutive-frame difference, and averages it per second. Maximum-normalized motion replaces scene evidence in a separate Audio + Motion ranking, using the same association window and 70/30 weighting. Production clips still use Audio + Scene.

| Detector | Top-5 F1 | Top-10 F1 |
|---|---:|---:|
| Audio-only | 0.3333 | 0.4348 |
| Audio + Scene | 0.3333 | 0.4348 |
| Audio + Motion | 0.2222 | 0.4348 |

**Motion did not improve the baseline:** Top-5 F1 fell and Top-10 F1 tied. These experimental results come from **one already-edited Minecraft BedWars video**; they do not establish generalization. These baseline detectors are signal-based heuristics. Separate pretrained local-model experiments exist; no model was trained for this project.

## Current Research Direction

Human error analysis revealed that point timestamps poorly represented longer gameplay sequences worth retaining. Ground Truth V2 represents these as human-labeled time intervals with semantic types: `intro`, `transition`, `combat`, `objective`, `victory`, and `other`. Objectives can include meaningful events such as bed breaks.

V2 interval evaluation, descriptive retention alignment, fixed-window baselines,
dynamic-boundary V1/V2, CLIP/temporal CLIP, and multiframe semantic experiments
now exist. Frozen findings, including negative results, remain in results/.
Audio quiet periods were poor standalone boundaries; conservative V2 evidence
often fell back to fixed cuts. Semantic and language judgments remain experimental
and do not drive exports. Retention is descriptive viewer behavior, not ground
truth or a quality score; early and late absolute values are not directly ranked.

The focus is reusable evidence and reviewable outputs before changing selection
or claiming generalization beyond this single already-edited video.

## Run exports

From the repository root, with FFmpeg/ffprobe on PATH and a compatible saved
analysis plus its matching source video available locally:

    python pipeline.py videos/my_recording.mp4 --analysis output/shared_analysis_v1.json --mode both --dry-run
    python pipeline.py videos/my_recording.mp4 --analysis output/shared_analysis_v1.json --mode both

Modes: shorts, longform, both (default). --force explicitly refreshes owned
outputs under exporter safety checks. Both mode reports independent outcomes
and exits nonzero on partial failure. Outputs and manifests live under
output/<source-stem>/shorts/ and output/<source-stem>/longform/.
Missing analysis is an error, not a request to run models. Media and saved
runtime artifacts are Git-ignored and are not supplied by a fresh clone.

## Test and develop

    python -m unittest discover -q
    python test_motion.py

The second command runs four standalone checks not discovered by unittest.
The audit baseline is 263 unit tests plus four motion checks. Tests use fixtures
and mocks; they do not require model downloads. Export uses Python's standard
library and FFmpeg/ffprobe; optional analysis stages have separate environments.

See [developer setup](docs/developer_setup.md) for the observed environment and
dependency caveats; there is no verified one-command full installation.

## Architecture and repository map

Analysis producers -> shared_analysis.py / persisted JSON -> export consumers.
Both output modes read the same artifact; export never recomputes its evidence.
Schema validation, chronological timing, missing-data states and provenance keep
experimental signals distinct from selection inputs.

- pipeline.py, export_shorts.py, export_longform.py: current export entry points.
- shared_analysis.py, windows.py, semantic_events.py: reusable representations.
- main.py: original analysis/evaluation/clipping runner; executes at module load.
- transcription.py / transcribe_video.py: optional speech stage.
- language_scoring.py / score_language.py: optional experimental language stage.
- evaluate_*.py, dynamic_windows*.py, semantic_clip.py, temporal_semantics.py,
  multiframe_semantics.py, motion.py: research tooling.
- evaluation.py / evaluation_v2.py: separate point and interval evaluators.
- annotate.py, ground_truth_v2.json, retention.py, analyze_retention.py,
  error_analysis.py: human annotation and descriptive diagnostics.
- test_*.py, docs/, results/: tests, usage/schema notes, frozen research reports.
- videos/, output/: ignored local media, artifacts, caches and environments.

Details: [unified CLI](docs/pipeline_cli_v1.md),
[shared schema](docs/shared_analysis_architecture.md),
[repository audit and cleanup plan](docs/repository_audit.md).

## Windows export-only setup

Run `./setup.ps1 -CheckOnly`, then `./setup.ps1 -InstallMissing` to enable
approval-gated WinGet installation of missing Python 3.14 x64 and FFmpeg/FFprobe.
The flag is not consent: exact commands are shown before a separate approval.
Default `./setup.ps1` keeps guided system setup. `-SkipSmokeTest` skips functional
smoke testing; diagnostics still run. PATH is never refreshed automatically.
The export profile needs no third-party Python packages or ML dependencies.
See [Windows installer V2](docs/windows_installer_v2.md) for bootstrap, approvals,
restart/recovery behavior and unverified second-machine installation limits.

## GPU environment diagnostics

Run `python -B -S gpu_check.py` for read-only NVIDIA hardware, driver and memory
metadata. CUDA runtime, PyTorch CUDA and actual inference remain unverified.
See [GPU environment V1](docs/gpu_environment_v1.md) for laptop/desktop scope
and future RTX 4090 validation steps. No models or drivers are installed.

Optional PyTorch runtime diagnostics: `python gpu_runtime_check.py --check-only`
queries devices without tensor execution; the default command verifies tiny CUDA
arithmetic. See [GPU runtime verification V1](docs/gpu_runtime_verification_v1.md).
This is separate from exports and does not install dependencies or run models.

## RTX 4090 deployment verification

The desktop passed basic CUDA arithmetic in its separate GPU environment; actual
ML inference, model compatibility and performance remain unverified.
Run `python deployment_check.py` for detection, or add `--execute-cuda` to opt
into the tiny execution check, using the intended environment's interpreter.
See [verified RTX 4090 configuration and workflow](docs/rtx4090_deployment_v1.md).

## Experimental GPU vision inference

Optional vision_inference.py --video videos/my_recording.mp4 runs pretrained
ResNet-18 on temporary sampled frames in a CUDA environment. Weights must already
be cached unless --allow-model-download is supplied. This is an ImageNet
classification experiment, not production video understanding or highlight scoring.
See [GPU vision inference V1](docs/gpu_vision_inference_v1.md) for desktop commands,
output safety and interpretation limits.

## Optional vertical Shorts

    python pipeline.py videos/my_recording.mp4 --analysis output/shared_analysis_v1.json --mode shorts --format horizontal
    python pipeline.py videos/my_recording.mp4 --analysis output/shared_analysis_v1.json --mode shorts --format vertical
    python pipeline.py videos/my_recording.mp4 --analysis output/shared_analysis_v1.json --mode both --format vertical
    python pipeline.py videos/my_recording.mp4 --analysis output/shared_analysis_v1.json --mode shorts --format vertical --cache-only

Vertical mode produces 1080x1920 center-cropped H.264/AAC clips. Selection and timing stay unchanged;
vertical outputs use a separate cache directory. Horizontal export remains default.
In both mode, format affects only Shorts. Longform-only rejects vertical format;
cache-only never generates missing outputs.
See [vertical Shorts V1](docs/vertical_shorts_v1.md) for cache rules and crop limitations.

## Multimodal observation timeline

    python multimodal_timeline.py --analysis output/shared_analysis_v1.json

The standalone data layer aligns saved audio, scene, transcript and optional
ResNet frame observations in video time. It preserves payloads and provenance;
it performs no inference, multimodal reasoning or highlight ranking.
See [multimodal timeline V1](docs/multimodal_timeline_v1.md) for supported schemas,
identity safeguards and optional --transcript/--vision inputs.

### Query existing timeline observations

Run the following for compact JSON evidence retrieval:

    python timeline_query.py --timeline output/multimodal_timeline_v1.json --start 45 --end 60

Optional modality filtering and atomic file output are described in [Timeline Query V1](docs/timeline_query_v1.md). Queries preserve observations and provenance; they perform no inference or ranking.

### Inspect evidence for saved candidates

    python candidate_evidence.py --candidates output/shared_analysis_v1.json --timeline output/multimodal_timeline_v1.json

[Candidate Evidence V1](docs/candidate_evidence_v1.md) retrieves observations for persisted windows, preserving scores and provenance without ranking or inference. Reports distinguish missing signals from empty window matches; temporal coverage remains unknown.

### Read a candidate evidence report

    python inspect_candidate_evidence.py --evidence output/candidate_evidence_v1.json

[Candidate Evidence Inspection V1](docs/candidate_evidence_inspection_v1.md) displays original windows/scores, modality counts, coverage limitations, and bounded transcript/model-prediction previews. Use --format json for structured stdout. It performs no ranking, inference, or file writes.

### Recover sparse cached audio/scene evidence

    python recover_timeline_evidence.py --dynamic-v2 output/dynamic_window_v2.json

[Evidence recovery V1](docs/audio_scene_evidence_recovery_v1.md) retrieves selected audio rows and retained scene references without reanalysis. These incomplete, repeated records have unverified source identity and cannot be merged with separate transcript artifacts under current identity rules.

### Persist full detector outputs (opt-in new analysis)

    python observation_persistence.py --video videos/my_recording.mp4 --output output/full_observations_v1.json

[Full Observation Persistence V1](docs/full_observation_persistence_v1.md) saves actual audio amplitudes/scores and sparse scene events with source content identity. This explicitly processes the video; saved artifacts can later normalize into timelines without reanalysis. Default exports are unchanged.

### Experimental human-rating evaluation

    python highlight_evaluation.py template --analysis output/shared_analysis_v1.json --output output/highlight_ratings_v1.json

[Highlight Evaluation V1](docs/highlight_evaluation_v1.md) creates unrated templates and evaluates manually entered 1–5 ratings with descriptive summaries, explicit ties, and conditional pairwise score agreement. It does not change production ranking or process video.

### Experimental clip-boundary comparison

    python clip_boundary_experiment.py plan --analysis output/shared_analysis_v1.json --video videos/my_recording.mp4 --output output/clip_boundary_plan_v1.json

[Clip Boundary Evaluation V1](docs/clip_boundary_experiment_v1.md) proposes fixed earlier/later offsets, optionally exports isolated variants, and compares explicit human reviews. Planning verifies source identity/duration without encoding; production ranking and exports remain unchanged. These are heuristic boundaries, not semantic detection.

### Human gameplay-event annotations

    python gameplay_events.py template --analysis output/shared_analysis_v1.json --output output/gameplay_events_template_v1.json

[Gameplay Event Ground Truth V1](docs/gameplay_events_v1.md) creates empty human annotation templates, distinguishes precise times from clip-level uncertainty, and supports read-only event queries and optional timeline alignment. It performs no gameplay detection or scoring; existing models and audio/scene evidence are not treated as reliable BedWars event recognizers.

### Experimental transcript event hypotheses

    python transcript_event_recognition.py --timeline output/multimodal_timeline_v1.json --output output/transcript_event_hypotheses_v1.json

[Transcript Gameplay Event Recognition V1](docs/transcript_event_recognition_v1.md) applies narrow deterministic phrases and exclusion guards to saved speech. Results preserve utterance timing and explicit event-time uncertainty; they are not visual detections or human ground truth. The 19-segment saved-transcript smoke test yielded zero completed-event hypotheses and four excluded matches.

### Game-agnostic visual evidence

    python visual_evidence.py --video videos/my_recording.mp4 --output-root output/visual_evidence_v1

[Visual Evidence Extraction V1](docs/visual_evidence_v1.md) explicitly samples real PNG frames on CPU with measured normalized PTS and content identity. Optional JSON profiles and crops prepare evidence for future OCR/vision; unknown games use generic extraction. This performs no OCR, game identification or event classification and does not alter production exports.

### Optional OCR over saved visual evidence

    python ocr_visual_evidence.py --check-backend
    python ocr_visual_evidence.py --manifest output/visual_evidence_v1/visual_evidence_manifest.json --output output/ocr_visual_evidence_v1.json --mode both

[OCR Visual Evidence V1](docs/ocr_visual_evidence_v1.md) validates saved frame/crop hashes and produces separate text observations through an optional Tesseract subprocess backend. Missing OCR is explicitly unavailable, never empty-text success. No OCR engine was found on the development laptop; real recognition remains unverified. No gameplay-event classification is performed.

## Adaptive Understanding V1

The [10A architecture and evaluation guide](docs/adaptive_understanding_v1.md) documents the frozen audio baseline, read-only event comparison and offline discovery experiment.

[10B adaptive discovery](docs/adaptive_understanding_v1.md#10b-offline-discovery) compares the frozen five anchors with sustained motion proposals from cached observations. It writes a separate report without changing exports.

[10C candidate evidence](docs/adaptive_understanding_v1.md#10c-candidate-evidence) describes audio, motion, scene changes and their timing across every expanded candidate without reranking clips.

[10D speech and semantic evidence](docs/adaptive_understanding_v1.md#10d-speech-and-semantic-evidence) aligns cached ASR spans, language judgments and CLIP hypotheses with the expanded pool. No new inference or ranking.

[10E.1 evidence quality](docs/adaptive_understanding_v1.md#10e1-evidence-quality) audits cached model outputs and documents blind, full-recording annotation for unedited gameplay.

[10E.2B experimental ranking](docs/adaptive_understanding_v1.md#10e2b-experimental-ranking) reports per-feature contributions for the full cached pool without changing exports.

[10E.3A controlled ablations](docs/adaptive_understanding_v1.md#10e3a-controlled-ablations) compare six equal-weight feature subsets on one cached pool, separately from the frozen audio baseline.

[10F.1 experimental boundaries](docs/adaptive_understanding_v1.md#10f1-experimental-boundaries) compares cached activity-based suggestions with fixed Shorts windows without exporting media.

[10F.2 blind boundary review](docs/adaptive_understanding_v1.md#10f2-blind-boundary-review) prepares seeded A/B forms and a separate private key. Local review clip export requires an explicit command.

[10G.1 unified benchmark](docs/adaptive_understanding_v1.md#10g1-unified-benchmark) compares cached discovery, selection, boundary and performance evidence while keeping unavailable human metrics explicit.

Run `python -B hardware_capabilities.py` for [10H.1 experimental device recommendations](docs/adaptive_understanding_v1.md#10h1-experimental-hardware-selection). Detection does not verify workloads or change execution.

[10H.2A isolated Windows GPU setup](docs/adaptive_understanding_v1.md#10h2a-isolated-windows-cuda-environment) pins a separate PyTorch CUDA environment for compatibility checks only.

[10H.2B bounded CUDA verification](docs/adaptive_understanding_v1.md#10h2b-bounded-cuda-verification) adds optional FP32 correctness and synthetic timing checks. Production device selection stays unchanged.

### GPU transcription preflight (10H.2C.1)

See [isolated setup and retry commands](docs/adaptive_understanding_v1.md#10h2c1-transcription-environment).
The RTX 5060 Laptop passed all 28 PyTorch CUDA checks after GPU availability
was restored. CTranslate2 detected one device and reported seven compute types.
The [10H.2C.2 offline benchmark](docs/adaptive_understanding_v1.md#10h2c2-offline-transcription-benchmark)
subsequently verified small.en on this laptop. Run
`.\.venv-gpu\Scripts\python.exe -B transcription_benchmark.py --output output/asr_repeat.json`
after preparing the documented local inputs. Median inference for one recording
was 25.200 s CPU FP32, 3.912 s CUDA FP32 and 3.088 s CUDA FP16.
FP16 differed by one normalized word from CPU. Production remains CPU INT8.

### Offline GPU CLIP benchmark (10H.2D)

After [isolated setup](docs/adaptive_understanding_v1.md#10h2d-offline-clip-benchmark),
run `.\.venv-gpu\Scripts\python.exe -B visual_benchmark.py --output output/clip_repeat.json`.
On the RTX 5060 Laptop, CUDA FP32 matched all 232 CPU prompt winners.
FP16 batch 4 is a throughput experiment (12.032 s inclusive versus CPU
22.424 s). Prompt agreement measures consistency only. Production is unchanged.

### Offline GPU Qwen benchmark (10H.2E)

After [isolated setup](docs/adaptive_understanding_v1.md#10h2e-offline-qwen-benchmark),
run `.\.venv-gpu\Scripts\python.exe -B language_benchmark.py --output output/qwen_repeat.json`.
On the RTX 5060 Laptop, CUDA FP16 scored 19 segments in 27.783 s
(median of three) versus 322.310 s for one CPU FP32 trial. Generated tokens
matched exactly. The same score vector still occurred 13 times. Semantic
quality remains unverified and production settings are unchanged.

### Offline NVENC experiment (10H.3)

[Setup and manual review](docs/adaptive_understanding_v1.md#10h3-offline-h264-export-benchmark)
for `python -B encoding_benchmark.py --name encoding_benchmark_repeat`.
On one RTX 5060 Laptop recording, P4 cut FFmpeg wall time by 75% for a
portrait Short and 78% for long-form, with files 83% and 95% larger.
Production remains libx264 fast CRF 18.
