# 09D standalone verification

**Pending clean Windows and independent desktop acceptance. Private use only.**

## Evidence recorded on 2026-12-14

HEAD 3dd997e committed 09C. Only the preexisting unusual untracked root file
was present and it was left untouched. The existing unsigned per-user x64 NSIS
installer matched the 09C record exactly. No rebuild or code changes.

~~~text
C:\Users\warpe\OneDrive\Desktop\Projects4NVIDIA\automated-content-pipeline-git\desktop\src-tauri\target\release\bundle\nsis\Content Pipeline_0.1.0_x64-setup.exe
72,140,560 bytes
SHA-256 90AC743FA6F8E003F4DB91F227F22178D1552A42988F20414A011A2FF0902842
~~~

- Fresh checks covered Git, installer length and digest, host and VM discovery,
  and presence of the synthetic fixture. Windows 11 Home 26H2 build
  26300.10251, x64, 16 logical processors. WebView2, Python, FFmpeg,
  FFprobe, Node, npm, Rust and Cargo present. Visual Studio workload status
  was not established. No Sandbox executable, Hyper-V VM management, or
  suitable existing local VM found in command, service, installed-app and
  standard VMware/VirtualBox inventory checks. No virtualization changes.
- Historical development laptop evidence from [09C](standalone-installer-v09c.md)
  includes installed health, private tools, all 67 resource hashes, cancellation,
  five Shorts and one long-form, playback/seek, native actions, relaunch and
  preservation of source and 19 workspace files after uninstall. The user
  separately confirmed **18/18 manual checks passed**, including reinstall.
  Prior tests passed (76 frontend, 53 Rust, 28 worker, 15 preparation, 172 total).
  No suites rerun for this documentation change.
- All guest and independent RTX 4090 machine checks below are pending.
  No portability defect was demonstrated. Neither missing-WebView2 bootstrap
  nor offline installation was exercised in 09D.

## Disposable Windows test

[Microsoft Sandbox requirements](https://learn.microsoft.com/en-us/windows/security/application-security/application-isolation/windows-sandbox/)
exclude Home. On a separate supported x64 Pro, Enterprise or Education machine
with virtualization available, use an already enabled Windows Sandbox or an
existing fresh Windows 11 VM snapshot. If setup is needed, the owner can enable
Windows Sandbox in Turn Windows features on or off, restart if requested, then
open Windows Sandbox from Start. Do not change the laptop. If virtualization is
unavailable, use another host. For standard-user evidence use a fresh VM with a
standard account as Sandbox can run with elevated privileges.

1. Copy only the installer and the synthetic recording below into a fresh
   guest folder named CP Test in Downloads. Keep the checkout inaccessible.
   Record edition/build, account privileges and WebView2 presence in Installed
   apps. In PowerShell run the checks below. Investigate any tools found,
   including Windows Store aliases. Check Installed apps for Visual Studio
   and Build Tools. Use a fresh guest with no development server or overrides.
2. Run the common acceptance steps. Record results before closing Sandbox or
   reverting the VM. With WebView2 present, also try offline. On a separate
   snapshot lacking WebView2, verify online bootstrap and record offline
   behavior. Do not uninstall system tools to simulate a clean machine.

~~~text
C:\Users\warpe\OneDrive\Desktop\Projects4NVIDIA\automated-content-pipeline-git\output\desktop_smoke_v08a4\portrait 空 tone.mp4
~~~

~~~powershell
Get-ComputerInfo -Property OsName,OsVersion,OsArchitecture
Get-Command python,python3,ffmpeg,ffprobe,node,npm,rustc,cargo,cl -ErrorAction SilentlyContinue
Get-ChildItem Env: | Where-Object Name -Match '^(CONTENT_PIPELINE_|VIRTUAL_ENV|PYTHON)' | Select-Object Name
~~~

## Independent RTX 4090 desktop

Privately copy the installer from the exact laptop path above using your own
USB drive into Downloads\CP Test on your desktop. No automatic transfer.
Use your own real gameplay recording with audio and enough separated activity
for five anchors, preferably several minutes. Keep existing tools installed.
Record machine details and tool presence separately. This physical test does
not establish clean-machine compatibility. The frozen audio-only baseline uses
CPU libx264 CRF 18 preset fast. No GPU inference or encoding is claimed.

## Common acceptance steps on each target

Use Windows PowerShell. Adjust Downloads if redirected. Stop on mismatch.
Respect unsigned installer warnings and local policy. If already installed,
stop before replacing anything. WebView2 is required. The Tauri bootstrapper
needs internet when it is missing.

~~~powershell
$setup = Join-Path $env:USERPROFILE 'Downloads\CP Test\Content Pipeline_0.1.0_x64-setup.exe'
$expected = '90AC743FA6F8E003F4DB91F227F22178D1552A42988F20414A011A2FF0902842'
if ((Get-Item -LiteralPath $setup).Length -ne 72140560 -or (Get-FileHash -LiteralPath $setup -Algorithm SHA256).Hash -ne $expected) { throw 'Installer mismatch' }
Start-Process -FilePath $setup -Wait
~~~

1. Install per user into a new empty folder. Confirm Start shortcut and
   Installed apps entry. Launch from Start and confirm Python worker available.
   Check installed hashes below. This verifies consistency with the local
   inventory. Installer digest verification remains a separate check.
2. Copy the test recording into a new folder with spaces and Unicode such as
   Videos\CP 空 Test. Note its SHA-256 before import. Select a fresh sibling
   output folder outside the installation. Confirm filename, dimensions,
   duration and size. Start Both and watch the stages. Run the process query
   below repeatedly during processing or inspect Task Manager image paths.
   Short-lived processes may be missed. Record only observed paths.
3. Cancel during processing. Confirm incomplete status, no completed exports
   for that job, and no remaining private processing children. Restart Both.
   Expect five Shorts and one long-form video for an eligible source. A source
   with insufficient candidates needs a different recording. Check each MP4
   using the probe command. Expect H.264 video and AAC audio.
4. Check Review play, pause, seek, sound and aspect ratio. Check Exports
   counts, names, sizes, durations, Open and Reveal. Close and reopen from
   Start. Verify worker health again. Session history is not persistent.
5. Close the app and snapshot source and workspace files outside the install
   folder. Uninstall through Settings > Apps > Installed apps > Content Pipeline.
   Verify application directory, shortcut and uninstall entry disappear. Compare
   hashes below and reopen an export. Record any differences or failures.

~~~powershell
$app = (Get-ItemProperty 'HKCU:\Software\Microsoft\Windows\CurrentVersion\Uninstall\Content Pipeline').InstallLocation.Trim('"')
$runtime = Join-Path $app 'runtime'
$files = (Get-Content -Raw -LiteralPath "$runtime\inventory.json" | ConvertFrom-Json).files
foreach ($item in $files.PSObject.Properties) {
    if ((Get-FileHash -LiteralPath (Join-Path $runtime $item.Name) -Algorithm SHA256 -ErrorAction Stop).Hash -ne $item.Value) { throw $item.Name }
}
# During the job and after cancellation. Expect runtime\python\python.exe
# and runtime\media\ffmpeg.exe and ffprobe.exe during processing.
Get-Process python,ffmpeg,ffprobe -ErrorAction SilentlyContinue | Select-Object Id,Path | Format-List
# Set these to the actual recording and fresh output folder.
$source = Read-Host 'Full recording path'
$output = Read-Host 'Full output folder path'
Get-FileHash -LiteralPath $source
# After successful processing, inspect completed MP4s only.
$job = Read-Host 'Full completed job workspace path'
Get-ChildItem -LiteralPath $job -Recurse -Filter *.mp4 | ForEach-Object {
    $_.FullName
    & "$runtime\media\ffprobe.exe" -v error -show_entries stream=codec_type,codec_name,width,height -of csv=p=0 $_.FullName
}
function Get-TestHashes {
    Get-FileHash -LiteralPath $source -ErrorAction Stop
    Get-ChildItem -LiteralPath $output -File -Recurse -ErrorAction Stop | Get-FileHash -ErrorAction Stop
}
$before = Get-TestHashes
# Pause here to uninstall. Continue in this same PowerShell session.
Test-Path -LiteralPath $app  # expect False
Compare-Object $before (Get-TestHashes) -Property Path,Hash # expect no differences
~~~

## Completion and release

Record environment, installer hash, private paths, results and failures per test.
Accept the foundation after clean Windows and independent desktop runs confirm
the above behavior, prerequisite handling and data preservation, with defects
resolved and retested. Adaptive Understanding V1 is the next engineering phase.

Public distribution remains blocked. See [09A](standalone-runtime-v09a.md) and
[09B](standalone-runtime-v09b.md) for trust boundaries and licensing. Resolve
GPL corresponding source, build material and delivery, third-party and Python
notices, signing/trust and other applicable distribution requirements first.
