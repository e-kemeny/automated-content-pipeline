# 09C Windows x64 installer for private testing

**Public redistribution remains blocked.** This unsigned build is for private local
development and testing only. See [09B](standalone-runtime-v09b.md) for exact
archive pins, build flags, notices and source locations. Before public distribution,
resolve complete corresponding source and build scripts for the GPLv3 FFmpeg
distribution and its linked libraries, source delivery, third-party notices and
Python/runtime redistribution obligations. No upload, signing or installer updater.

## Build from the repository root in PowerShell

Use the existing Windows x64 development environment with Cargo, npm dependencies
and Python 3.14 available. Tauri downloads and checks its NSIS tools on first use.
Run both commands in order. Stop on any failure.

~~~powershell
python desktop/tools/prepare_runtime.py
if ($LASTEXITCODE) { throw 'Preparation failed' }
npm --prefix desktop run tauri -- build --config src-tauri/tauri.local-runtime.conf.json --config src-tauri/tauri.local-installer.conf.json --bundles nsis
~~~

The two overlays merge with the existing worker and pipeline mappings. The first
adds the verified private runtime. The second opts into per-user NSIS and a
preinstall hook rejecting nonempty destinations. Default bundling stays disabled.
Use a fresh directory and uninstall before reinstalling. Avoid existing installations
and shortcut name collisions. The hook does not coordinate concurrent writers.
Generated resources, downloads and target directories remain Git-ignored.
No new application dependencies. Python 3.14.11 and FFmpeg/FFprobe 9.1 use the
09A resolver and inventory. Separate processes preserve libx264 CRF 18 preset fast.

## Install, launch and remove

Check for an existing Content Pipeline installation first. Do not replace one.
Run the following from the checkout root and choose the fresh directory shown
below in the wizard. The installer normally needs no administrator privileges.
Windows may warn about an unsigned publisher. Respect SmartScreen and local policy.
Tauri uses downloadBootstrapper when WebView2 is missing, requiring internet access.
The test machine already had WebView2.

~~~powershell
$setup = '.\desktop\src-tauri\target\release\bundle\nsis\Content Pipeline_0.1.0_x64-setup.exe'
Get-FileHash -Algorithm SHA256 -LiteralPath $setup
& $setup
~~~

After installation, launch from Start or run the following for the tested location.

~~~powershell
& "$env:LOCALAPPDATA\CP 09C 空 local\application\content-pipeline-desktop.exe"
~~~

Import the sibling portrait fixture, choose the sibling outputs folder, select Both,
cancel once and restart. Check all six exports, playback, seek, Open and Reveal.
Close and reopen. In Windows Settings under Apps > Installed apps, choose Content
Pipeline > Uninstall. Verify the sibling source and outputs remain. The automated
test installation has already been removed.

## Development-machine evidence

Started at d255d9b with only the unusual preexisting root file untracked.
The build produced the following file (rebuild hashes may vary).

~~~text
C:\Users\warpe\OneDrive\Desktop\Projects4NVIDIA\automated-content-pipeline-git\desktop\src-tauri\target\release\bundle\nsis\Content Pipeline_0.1.0_x64-setup.exe
72,140,560 bytes
SHA-256 90AC743FA6F8E003F4DB91F227F22178D1552A42988F20414A011A2FF0902842
~~~

- Frontend 76, Rust 53, worker 28 and preparation 15 passed. TypeScript,
  Vite production build, locked Cargo check, optimized x64 build and NSIS passed.
- Silent per-user installation (/S with /D as the last argument) exited 0 at
  C:\Users\warpe\AppData\Local\CP 09C 空 local\application. Start shortcut
  and HKCU uninstall entry confirmed. All 43 runtime, 22 pipeline and two worker
  files matched prepared SHA-256 values, including license files and inventory.
- Launch and relaunch succeeded from outside the checkout with System32-only
  child PATH and development overrides removed. Worker health passed. Three
  installed runtime process paths were observed under application during processing
  (runtime/python/python.exe and runtime/media/{ffmpeg,ffprobe}.exe).
- Native import showed 180 × 320, 80 seconds, 3.64 MiB. Cancel produced an
  incomplete workspace. Restart generated five 15-second Shorts and one 80-second
  long-form video. Installed FFprobe confirmed H.264/AAC, 180 × 320 throughout.
  No installed processing children remained before uninstall. Exact cancellation
  cleanup latency was not measured.
- Export metadata matched. Open launched Media Player and Reveal opened the
  shorts folder. Review playback advanced and paused seeking moved 12.65 to
  7.51 seconds. Manually assess sound, visual proportions and Explorer selection.
- Silent uninstall exited 0. Application directory, shortcut and registry entry
  disappeared. SHA-256 matched for source and all 19 files across both workspaces.
- Changes are the two installer configuration/hook files, this document and
  desktop README. No changes to production code or existing exports.

09D must verify clean standard-user Windows installation, absent WebView2 and
offline behavior, interactive wizard, reinstall and recovery, missing/corrupt
resource rejection on installed copies, and playback on another machine.
09B verified corruption rejection separately. Inventory hashes still require a
trusted installation boundary. Signing and redistribution clearance remain open.
