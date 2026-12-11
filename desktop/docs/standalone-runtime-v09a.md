# Milestone 09A - Standalone runtime foundation

Starting HEAD: a9103ca (08B). Only the unusual preexisting untracked root file was
present; it remains untouched. No production Python files or algorithms changed.

## Execution contract

`runtime_resources.rs` is the single native resolver. Debug builds (including
`tauri build --debug --no-bundle`) preserve development execution. Release builds
require private resources. This is a compile-time choice, not a frontend flag or
an environment-variable fallback. Resource roots come from Tauri resource_dir,
never the working directory. Tests exercise both choices with inert fixtures.

Development retains CONTENT_PIPELINE_PYTHON, then VIRTUAL_ENV, then python.exe;
FFprobe/FFmpeg remain developer PATH tools. Pipeline imports use the build checkout
location. Worker/adapter bytes must match the executable build. Rebuilding is
required after editing adapters. Debug executables are NOT portable releases.

Release layout (relative to the trusted application resource directory):

```
worker/worker.py
worker/processing.py
pipeline/<22 unchanged Python modules>
runtime/inventory.json
runtime/python/python.exe
runtime/python/python314.dll
runtime/python/python314.zip
runtime/python/<required .pyd, DLL, ._pth, licenses and supporting files>
runtime/media/ffmpeg.exe
runtime/media/ffprobe.exe
runtime/media/<required DLLs, licenses, notices>
```

The exact pipeline list is `runtime_resources::PIPELINE` and is mapped explicitly
in tauri.conf.json. It includes dev_test, dense_to_shared, dense_observations,
observation_persistence, main, motion, evaluation, windows, shared_analysis,
source_identity, transcription, media_probe, pipeline, export_shorts,
export_longform, multimodal_timeline, timeline_query, semantic_events,
highlight_evaluation, clip_boundary_experiment, candidate_evidence and
inspect_candidate_evidence. Some research helpers are import dependencies, not new
processing stages. No GT files, retention data, models or saved analyses are needed.

Inventory schema: `{"schema_version":1,"files":{"python/python.exe":"<sha256>",...}}`.
Every private runtime file except the inventory itself must be listed, nonempty,
contained, regular, and SHA-256 matched. Paths cannot traverse or use reparse
points. The five named Python/media components above are mandatory. Worker and
pipeline sources must match bytes embedded at compile time; extra pipeline files
are rejected. Inventory hashes detect mismatches but are NOT independent publisher
authentication: future signed installation and protected resource ACLs must anchor
trust. Format/ABI compatibility still requires real execution testing. No binaries
or inventory with invented release hashes are shipped in 09A.

Worker launch uses an absolute private interpreter with -I -B. The worker's child
PATH and cwd are private media locations. The desktop processing adapter supplies
a narrow subprocess facade to loaded pipeline modules: only ffmpeg/ffprobe run and
Popen calls are accepted, their first argument becomes the verified absolute
private executable, shell/executable overrides are rejected, and missing tools
fail without search. Stdlib subprocess is not globally patched. Existing argument
lists, encoding settings and supervision remain intact. This binding is tested
in an isolated interpreter with the actual pipeline import closure.

Health, diagnostic jobs, processing, and source probing all use the resolver.
Packaged source probing uses absolute FFprobe. Output selection and job launch
reject destinations inside application resources; the adapter checks again before
mkdir. Unique user-selected workspaces and scratch files remain separate. Existing
job cancellation, artifact hashing, Review authorization and Export actions remain
unchanged. No additional frontend permissions or dependencies were introduced.

## Runtime and licensing preparation

Current machine: Windows, CPython 3.14.0; the private layout targets CPython 3.14
x64. Pin an exact supported patch release in 09B, including its DLL, zipped stdlib,
extension modules, runtime DLLs and isolated ._pth configuration. The processing
path uses stdlib only; no pip, torch, ASR or model dependencies are needed. Python
3.11 is an inferred pipeline API floor, not this package's tested compatibility.
The [official embeddable distribution guidance](https://docs.python.org/3.14/using/windows.html#the-embeddable-package)
explains the private runtime; include Python's license and third-party notices.

The local FFmpeg reports 9.0-full_build-www.gyan.dev, --enable-gpl,
--enable-version3, --enable-static and libx264/libx265, among many optional libraries.
That installed build was inspected, NOT selected or approved for redistribution.
The frozen exporters require libx264/AAC and collection requires scdet, scale,
fps and audio decoding. An LGPL-only build cannot simply be assumed compatible
with the existing libx264 requirement. Audit the exact intended vendor archive,
configuration, all linked libraries, licenses, source availability obligations and
notices before bundling; retain corresponding source/build provenance and obtain
appropriate licensing review. See [FFmpeg legal guidance](https://ffmpeg.org/legal.html).
No claim is made that redistributing the currently installed build is permitted.

Windows WebView2 remains required. The installer must detect/install a supported
Evergreen runtime (with an offline strategy if required); Tauri's eventual installer
configuration and Microsoft redistribution terms need verification. Installed
users will run compiled Rust + frontend assets + private Python/media resources;
Node/npm/Rust/Cargo and repository checkout are build-time tools only.

## Remaining stages and risks

- 09B: select and authenticate exact runtime distributions; audit licenses; stage
  binaries/DLL closure, Python isolation and manifests; test real packaged execution.
- 09C: signed installer/resource permissions, WebView2 prerequisite handling,
  install/uninstall/upgrade and recovery without touching user workspaces.
- 09D: clean-machine offline validation, Unicode/space paths, standard-user access,
  playback/export/cancellation regression and complete redistribution checklist.

Current bundle.active remains false. Source resource mappings are implemented;
private binary resource staging is intentionally not configured until 09B.
An incomplete release must fail, not use the developer's global tools. Inventories
are reread/hashed per resolution (cost to measure with real binaries). No protection
against a hostile same-user writer replacing resources after validation is claimed;
installation ACLs/signing and deployment hardening remain necessary. New pipeline
imports require updating the explicit closure and its tests. Standalone installation
has NOT been verified.

## Verification

- Frontend: 76 passed, 0 failed/skipped (unchanged baseline).
- Rust: 53 passed, 0 failed/ignored (46 baseline + 7 resolution tests).
- Desktop worker: 28 passed, 0 failed/skipped (22 existing + 6 private-tool tests).
- TypeScript, frontend production build, locked Cargo check and native debug
  executable build passed. Initial compile errors were corrected before these runs.
- No production Python test rerun: production modules remain byte-unchanged.
- Packaged fixtures are inert bytes, not runnable Python/media binaries. Tests
  establish path/inventory/command policy, not ABI compatibility or installation.
- Actual native smoke used the existing 180x320, 80-second portrait synthetic video
  with Unicode filename. Development worker health and source probing succeeded.
  Both-mode processing completed in a new isolated workspace beneath
  output/desktop_smoke_v08a4/content-pipeline-processing-1797014555299491300-1.
  Exports showed five 15-second Shorts and one 80-second long-form video with real
  metadata. Export-to-Review selected the requested clip; authorized portrait
  video rendered and playback advanced. Existing source/exports were not replaced.
- Remaining manual checks: audio quality, broader machine/DPI regression, and all
  real private-runtime/clean-machine installer acceptance in later milestones.
  No claim of standalone deployment success is made.
