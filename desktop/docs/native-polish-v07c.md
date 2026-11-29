# Milestone 07C — native window and UI polish

Base: ff7f7bb, Integrate native video processing and stabilize Studio UI.
Tracked tree was clean; the preexisting unusual untracked filename was left alone.

## Confirmed defects and changes

- Runtime separators were literal mojibake in runtime.ts (three strings), not
  malformed runtime values. Unicode escape separators now render middle dots.
  The source scan found no other instances of the searched corruption patterns.
  Actual Unicode values are never sanitized or rewritten.
- The tooltip duplicated Health check only. It now says once that worker
  availability does not guarantee video processing dependencies are installed.
- Orange highlighting is the existing ::selection color for ordinary browser text
  selection. user-select:none now applies only to buttons/selects, processing control
  labels, navigation, brand and status badge. Paths, filenames, metadata, errors,
  output details and the tooltip retain selection; no global selection restriction.
- Processing folders inherited the diagnostic job ID prefix. A shared path helper
  now builds content-pipeline-processing-<session>-<generation> for new processing
  workspaces. Protocol job IDs, diagnostic naming, unique IDs, exclusive creation,
  source validation and cancellation are unchanged. Existing folders are untouched.

## Window investigation — not claimed fixed

Tauri configuration uses standard decorations, opaque dark background, no enabled
transparency, no custom frame or manual WebView bounds. Root/body sizing and the
03B/07B changes were inspected: body margin is zero, root height is 100%, shell
height is 100dvh, main is a shrinking independently scrolling grid cell. No new
sizing, overflow, transparency or DPI workaround was applied.

Opt-in debug-only logging in main.rs reports actual Tauri outer/client size,
WebView bounds and scale on focus/resize/DPI events. It never changes bounds.
From desktop/ after the native debug build:

```powershell
$env:CONTENT_PIPELINE_WINDOW_DIAGNOSTICS = '1'
.\src-tauri\target\debug\content-pipeline-desktop.exe
```

Local standalone measurements at scale 2.0 (200%, physical pixels):

| State | Outer window | Client | WebView | Logical client |
| --- | --- | --- | --- | --- |
| Initial restored | 2906 x 1830 | 2880 x 1759 | 2880 x 1759 | 1440 x 879.5 |
| Maximized | 2906 x 1730 | 2880 x 1659 | 2880 x 1659 | 1440 x 829.5 |
| Minimum | 1626 x 1271 | 1600 x 1200 | 1600 x 1200 | 800 x 600 |

WebView origin was (0,0) throughout. Repeated maximize/restore after minimum sizing
returned the same measurements. Outer/client differences include native non-client
frame/title-bar regions and are not evidence of a WebView gap. No wallpaper inside
the client area was reproduced. The capture/UI showed dark content at both edges.
This does not establish the cause of the user's screenshot: Windows composition,
other DPI/monitor conditions or a different running build remain possibilities,
not confirmed diagnoses. DOM bounding rectangles were not instrumented; frontend
layout was inspected statically and visually. Only the existing 200% configuration
was exercised; OS DPI settings were not changed. Do not mark the original defect
resolved without reproducing it or obtaining the user's acceptance.

## Verification

87 tests passed: Python 22, frontend 35, Rust 30; zero final failures/skips.
New tests cover exact tooltip text/Unicode preservation, selective CSS restrictions,
and unique processing-folder naming. Existing real subprocess lifecycle tests and
mocked bridge tests passed. TypeScript, Vite production build, locked Cargo check,
native executable build and git diff --check passed. An initial diagnostic accessor
compile error was corrected to the supported WebviewWindow API before rerunning.

Actual native verification: clean tooltip rendered with Python/OS/architecture/
protocol and the single dependency warning; restored, maximized, minimum and
repeated resize transitions measured above. New folder naming was unit-tested;
no extra media processing run was needed for the pure naming change. No production
suite, inference or encoding ran. Broader DPI and clipboard acceptance remain manual.
No dependencies, production algorithms, artifacts or existing workspaces changed.

Files: src/runtime.ts, src/styles.css, src-tauri/src/main.rs, jobs.rs, media.rs,
tests/worker.test.mjs, tests/ui-stabilization.test.mjs, and this document.
Nothing staged, committed or pushed.
