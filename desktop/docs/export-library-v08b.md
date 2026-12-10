# Milestone 08B - Functional Export Library

Starting HEAD: `9bea889`. Working tree clean except the preexisting unusual
untracked root file, which is untouched.

## Architecture

Exports derives its videos from the existing shared application job controller and
`getPlayableArtifacts`. There is no second subscription, history database or scan
of output directories. Only the current completed processing job appears. Filters
show All, Shorts and Long-form counts; each row shows the actual filename,
duration, byte size (MiB) and filename container extension (MP4, not a codec claim).
Review actions use the original native artifact index, select through the shared
controller, then navigate. A job/revision key clears filters and pending UI feedback
on replacement; unmounted commands cannot publish feedback into the new library.

## Native security

`export_file_action` accepts only job ID, artifact index and an `open|reveal` enum.
The local main-window origin check and existing complete-set/media validation are
reused. Canonical containment, reparse rejection, existence, size and SHA-256 are
checked before dispatch. A read-only pinned Windows handle prevents file writes
and deletion during validation/dispatch. Current job/revision is rechecked under
the supervisor lock; no streaming grant is issued or replaced by file actions.
Missing any artifact in the completed set fails conservatively.

Windows ShellExecuteW uses a fixed `open` verb, a verified local MP4 path, and no
arguments or executable supplied by React. Reveal uses SHOpenFolderAndSelectItems
with the verified item PIDL, not an Explorer command-line string. COM is initialized
and cleaned up on the blocking worker thread. Only the new application command is
added to main-window capabilities; no shell/filesystem plugin scopes are granted.
Existing windows-sys 0.61.2 enables Shell/Common/COM bindings: no new package or
version change. OS errors are returned; success means Windows accepted a request,
not proof the external player played the video.

The external application and the user's file association are trusted OS behavior.
The pinned handle lasts through dispatch, not the lifetime of an external player;
files could change afterward. Existing same-user/ancestor-race limitations of the
media validator remain. The OS call holds the supervisor lock while dispatching;
slow shell extensions can delay job-state operations. No global file manager,
remote paths, deletion, uploads, arbitrary command execution or persistent history
is exposed. Windows only.

API references: [ShellExecuteW](https://learn.microsoft.com/en-us/windows/win32/api/shellapi/nf-shellapi-shellexecutew)
and [SHOpenFolderAndSelectItems](https://learn.microsoft.com/en-us/windows/win32/api/shlobj_core/nf-shlobj_core-shopenfolderandselectitems).

## Verification

- 76 frontend tests passed (69 previous + 7 library/bridge regression tests).
- 46 Rust tests passed (42 previous + 4 file-action validation tests).
- Frontend TypeScript and production build passed.
- File-action tests mock OS dispatch but exercise real existing artifact validation
  against temporary files. Existing Review and keyboard tests remain included.
- Production Python is unchanged; its full suite was not rerun.

- Locked Cargo check and native debug executable build passed.
- Git whitespace validation passed.

### Actual native Windows smoke

The newly built executable processed the existing controlled 180x320, 80-second
`portrait 空 tone.mp4` fixture in Both mode into a new isolated workspace under
`output/desktop_smoke_v08a4/`. Existing exports were not overwritten.
The library remained empty during processing, then displayed six videos:
five 15-second Shorts and one 80-second long-form video. All/Shorts/Long-form
filters showed 6/5/1 counts and actual filenames, sizes and MP4 extensions.
Open launched Windows Media Player with `longform_v1`; this verifies OS handoff,
not an external-player playback/audio-quality assessment. Reveal opened Explorer
at the generated long-form folder with one 3.96 MB MP4 selected (accessibility
inspection confirmed the folder and file). Review selected the correct long-form
artifact. The portrait test pattern rendered centered without stretching and
playback advanced from 0.1 to 4.9 seconds. No playback code changes were needed.
Navigation back to Exports worked. Restored and maximized library layouts were
visually inspected with all actions accessible. Exact minimum-size, keyboard-only,
replacement-job UI, external-player audio and target-machine acceptance remain
manual checks; corresponding state/security behavior has automated coverage.

No production Python suite was run, and no production pipeline code was changed.

## Manual acceptance

Run `npm --prefix desktop run tauri -- dev` from the repository. Complete a Both
job, verify counts/filters and metadata, open/reveal a video, and use Review to
select it. Replace the job and confirm obsolete exports disappear. Check keyboard
navigation and restored/minimum/maximized layout. Verify default-player behavior
on the target machine. Portrait playback user acceptance is separately pending;
synthetic native observations do not substitute for the user's manual sign-off.
