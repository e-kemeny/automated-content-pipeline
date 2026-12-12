# Milestone 09B - Private local runtime and packaged execution

**LOCAL DEVELOPMENT AND TESTING ONLY. PUBLIC REDISTRIBUTION IS BLOCKED.**
The user explicitly authorized a GPL-enabled FFmpeg for this local-only milestone.
This is not an installer, signed release, clean-machine validation or licensing clearance.

## Starting state and architecture

HEAD: `083e19c` (09A committed). Only the unusual preexisting root-level untracked
file was present; it remains untouched. No production Python, Rust runtime logic,
frontend UI, encoding settings or dependency versions changed.

`tools/prepare_runtime.py` uses the standard library and the existing Tauri source
resource mappings. It prepares the existing 09A resolver's layout and schema, not
another resolver. `src-tauri/tauri.local-runtime.conf.json` is an opt-in resource
mapping overlay; ordinary debug/browser development remains unchanged. Existing
release-mode resolution, source-byte checks, integrity checks, private subprocess
facade, Windows process supervision and output containment remain authoritative.
FFmpeg/FFprobe remain separate subprocess executables; no library linking.

## Pinned inputs and verification

| Input | Exact URL | SHA-256 |
| --- | --- | --- |
| CPython 3.14.11 Windows x64 embeddable | https://www.python.org/ftp/python/3.14.11/python-3.14.11-embed-amd64.zip | `52b9775fe08eb7344068fb2ea161482cd78fdccbbe921603271cd60aaaec5964` |
| Gyan FFmpeg 9.1 essentials, Windows x64 static | https://github.com/GyanD/codexffmpeg/releases/download/9.1/ffmpeg-9.1-essentials_build.zip | `b9bbbb3acece000cbeec994f856649354e52c773807841e78908374b24d658fd` |

Python hash: [official release page](https://www.python.org/downloads/release/python-31411/).
FFmpeg hash: release-asset `digest` in the
[provider's pinned GitHub release metadata](https://api.github.com/repos/GyanD/codexffmpeg/releases/tags/9.1).
Both actual downloaded archive hashes matched. Downloads use normal HTTPS/TLS;
no verification failures were bypassed. An initially investigated older FFmpeg URL
returned 404 and was not selected; the working pinned 9.1 release was verified.

Python `python.exe` Authenticode status was **Valid**, signer **Python Software
Foundation**. This authenticates that executable, not every archive member.
The [Python Sigstore bundle](https://www.python.org/ftp/python/3.14.11/python-3.14.11-embed-amd64.zip.sigstore)
is available but was not independently verified. No independent FFmpeg archive
signature was verified. The script enforces pinned checksums, not Authenticode or
Sigstore; publisher HTTPS metadata and its archive are not independent trust roots.
Generated inventory hashes detect changed files but are not code signing.

Actual Python: 3.14.11, AMD64, MSC v.1944. The embedded `._pth` remains unchanged;
`-I -B` isolates imports and suppresses bytecode. No pip/site-packages or ML runtime.
The selected Python distribution retains its stdlib extension modules, DLLs,
license, catalog and stdlib ZIP; `pythonw.exe` is omitted. FFplay, presets and
FFmpeg HTML documentation are omitted; FFmpeg/FFprobe, LICENSE and README remain.

## FFmpeg configuration and license record

Actual version: `9.1-essentials_build-www.gyan.dev`, GCC 16.2.0 (MSYS2 Rev6).
Its complete supplier build record is retained in `runtime/media/README.txt`.
The executable reports:

```text
--enable-gpl --enable-version3 --enable-static --disable-w32threads --disable-autodetect --enable-cairo --enable-fontconfig --enable-iconv --enable-gnutls --enable-libxml2 --enable-gmp --enable-bzlib --enable-lzma --enable-zlib --enable-libcurl --enable-libsrt --enable-libssh --enable-libzmq --enable-avisynth --enable-sdl2 --enable-vapoursynth --enable-libwebp --enable-libx264 --enable-libx265 --enable-libxvid --enable-libaom --enable-libopenjpeg --enable-libvpx --enable-mediafoundation --enable-libass --enable-libfreetype --enable-libfribidi --enable-libharfbuzz --enable-libvidstab --enable-libvmaf --enable-libzimg --enable-amf --enable-cuda-llvm --enable-cuvid --enable-dxva2 --enable-d3d11va --enable-d3d12va --enable-ffnvcodec --enable-libvpl --enable-nvdec --enable-nvenc --enable-vaapi --enable-openal --enable-libgme --enable-libopenmpt --enable-libopencore-amrwb --enable-libmp3lame --enable-libtheora --enable-libvo-amrwbenc --enable-libgsm --enable-libopencore-amrnb --enable-libopus --enable-libspeex --enable-libvorbis --enable-librubberband
```

Python: PSF license plus included third-party notices in `python/LICENSE.txt`.
FFmpeg: GPL v3 or later, retained `media/LICENSE`. Supplier README identifies
[FFmpeg commit 74e4393595](https://github.com/FFmpeg/FFmpeg/commit/74e4393595).
Other source locations: [FFmpeg n9.1](https://github.com/FFmpeg/FFmpeg/tree/n9.1),
[Python 3.14.11 source](https://www.python.org/ftp/python/3.14.11/Python-3.14.11.tar.xz),
[x264 source](https://code.videolan.org/videolan/x264), and
[provider library list](https://www.gyan.dev/ffmpeg/builds/#libraries).
These locations do NOT establish complete corresponding source for every linked
library, exact dependency revisions, patches or build scripts. Third-party notice
completeness and source delivery obligations remain unresolved. Do not publish this
package. See [FFmpeg licensing guidance](https://ffmpeg.org/legal.html).
Existing libx264, CRF 18, preset fast and AAC settings are unchanged.

## Reproducible preparation and release build

Run in the repository root on Windows with the existing build environment:

```powershell
python desktop/tools/prepare_runtime.py
python -m unittest discover -s desktop/tools -p 'test_*.py'
npm --prefix desktop run tauri -- build --no-bundle --config src-tauri/tauri.local-runtime.conf.json
python desktop/tools/prepare_runtime.py --stage-executable desktop/src-tauri/target/release/content-pipeline-desktop.exe --application-directory "$env:LOCALAPPDATA/Content Pipeline Local Test/application"
```

The application directory must be **new**, outside the checkout for isolation.
Select a separate writable output folder outside the application directory.
The script never installs software or modifies global PATH. `--cache` and
`--destination` support alternate paths; the checked-in Tauri overlay expects the
default `desktop/build/private-resources/runtime/`, so keep that default for builds.
Do not point preparation at user media or an existing installation.

Downloads are cached and rehashed on reuse. Invalid existing archives fail rather
than being replaced. Downloads use unique `.part` files and exclusive publication;
extraction uses a sibling temporary tree, validates archive members, rejects links,
traversal/duplicate names and requires components before publication. Existing
resource trees are compared byte-for-byte and retained unchanged if identical;
conflicts fail. Windows directory rename publishes only a new destination. A
concurrent destination causes failure. No concurrent-writer coordination is claimed.
Stage only the release executable built from the same checkout; the existing native
resolver rejects stale worker/pipeline bytes. Preparation does not run the binaries.

`desktop/build/` and Cargo `target/` are already Git-ignored. No new ignore rules
or dependencies were needed. Do not force-add generated artifacts.

```text
application/content-pipeline-desktop.exe
application/worker/{worker.py,processing.py}
application/pipeline/<22 unchanged source modules>
application/runtime/inventory.json
application/runtime/provenance.json
application/runtime/LOCAL_TESTING_ONLY.txt
application/runtime/python/<embedded runtime and notices>
application/runtime/media/{ffmpeg.exe,ffprobe.exe,LICENSE,README.txt}
```

Sizes measured in bytes: Python ZIP 12,663,205; FFmpeg ZIP 119,467,219;
prepared Python 24,441,042; media 221,044,037; worker 14,644; pipeline 198,513;
release EXE 10,676,736; complete staged application 256,380,764 (~244.5 MiB).

## Verification on this development computer

- Frontend: **76 passed**, no failures/skips.
- Desktop worker: **28 passed**, no failures/skips.
- Preparation: **15 passed**, no failures/skips; inert ZIP/download fixtures only.
- Rust: **53 passed**, no failures/ignored; includes real process timeout,
  descendant cleanup and cancellation tests, plus inert runtime integrity fixtures.
- TypeScript, production frontend build, locked Cargo check and native release
  build passed. No installer generated. Git whitespace check passed.
- Actual release launched outside the repository with child PATH limited to
  `C:\Windows\System32`, no Python/CONTENT_PIPELINE overrides or VIRTUAL_ENV.
  The native UI reported **Python worker available**. This is not clean-machine
  testing; existing Windows/WebView2 prerequisites remain present.
- The native UI reported **Python worker unavailable** for a deliberately corrupted
  private FFprobe and, separately, a missing private Python executable. Only the
  disposable copy was changed; it was restored and every runtime hash rechecked.
- The actual isolated private worker was exercised directly through its existing
  JSON protocol, with `-I -B`, private media cwd/PATH and private pipeline root.
  Health returned Python 3.14.11, Windows, AMD64, protocol 1. A copied 80-second
  synthetic portrait video completed both-mode processing in **7.45 seconds**.
  Five 15-second Shorts and one 80-second long-form output were generated.
  Private FFprobe confirmed H.264 video, AAC audio and 180x320 dimensions for all
  six. Existing exporters' cache-only verification also ran inside the worker.
- No models/inference, production videos, previous caches or exports were modified.
  No production Python files changed, so the full production suite was not rerun.

Isolated root used for this run:
`C:\Users\warpe\AppData\Local\Temp\Content Pipeline 09B 空 w7l5gd7v`.
Private executable paths, relative to that root:
`application/runtime/python/python.exe`, `application/runtime/media/ffmpeg.exe`,
`application/runtime/media/ffprobe.exe`. No tool search fallback is used; the existing
subprocess facade supplies absolute media paths. Worker logs, source/output probes
and smoke results are stored beside the application, not inside its resources.

### Native interaction limitation and manual acceptance

Computer-use captured the actual native window and status but returned a 13x13
input bound for the full-size window; accessibility clicks/keyboard focus did not
reliably reach controls. Therefore the completed export smoke is a **real direct
private-worker test**, not a claimed native UI processing pass.

Still manually verify in this isolated release: source picker/metadata UI, live
processing and cancellation/process-tree cleanup, Review playback/seeking/audio
and portrait proportions, Export Library metadata and Open/Reveal. Existing Rust
and frontend tests cover these paths but do not replace packaged UI acceptance.
No native UI regression is asserted from an automation failure.

Launch the retained local package for manual testing:

```powershell
& "$env:TEMP/Content Pipeline 09B 空 w7l5gd7v/application/content-pipeline-desktop.exe"
```

Use the copied `portrait 空 tone.mp4` beside `application`, choose sibling `outputs`,
and process Both. Each job creates a new workspace. Do not select application
resources as the output folder. Do not distribute the directory.

## Mandatory release roadmap gate

**Public publication/distribution must remain blocked** until exact corresponding
source/build material, all linked-library licenses/notices, required source delivery,
Python/runtime notices and applicable redistribution obligations have been reviewed
and resolved. This is a documented mandatory release gate, not an automated legal
compliance check. Local build commands do not establish clearance.

09C additionally requires signing/installer trust, resource ACLs, WebView2 handling,
install/uninstall/update behavior and safe failure recovery. 09D requires clean
Windows standard-user/offline validation and completed native acceptance. Mutable
inventories and same-user post-validation replacement remain 09A limitations.
No installer, automatic updates, GPU work, or final deployment claim is included.
