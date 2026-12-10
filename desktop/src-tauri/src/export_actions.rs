//! Only current, verified generated MP4s may be dispatched to Windows.
use crate::{jobs::Supervisor, review_media, worker::{error, WorkerError}};
use serde::Deserialize;
use std::{path::Path, sync::Arc};
use tauri::{Manager, State};

#[derive(Clone, Copy, Deserialize)]
#[serde(rename_all="lowercase")]
pub enum FileAction { Open, Reveal }

#[tauri::command]
pub async fn export_file_action(window: tauri::WebviewWindow, supervisor: State<'_, Arc<Supervisor>>,
    job_id: String, artifact_index: usize, action: FileAction) -> Result<(), WorkerError> {
    if !review_media::context_allowed(window.app_handle(), window.label()) {
        return Err(error("export_unavailable", "File actions require the local main window"));
    }
    let supervisor=supervisor.inner().clone();
    tauri::async_runtime::spawn_blocking(move || {
        review_media::with_verified_artifact(&supervisor, &job_id, artifact_index, |path| dispatch(path, action))
    }).await.map_err(|e|error("export_unavailable", e))?
}

#[cfg(windows)]
fn dispatch(path: &Path, action: FileAction) -> Result<(), WorkerError> {
    use std::{os::windows::ffi::OsStrExt, ptr::{null, null_mut}};
    use windows_sys::Win32::{System::Com::{CoInitializeEx, CoUninitialize, COINIT_APARTMENTTHREADED},
        UI::Shell::{ILCreateFromPathW, ILFree, SHOpenFolderAndSelectItems, ShellExecuteW}};
    // Shell APIs expect a conventional local DOS path, not the extended prefix.
    let text=path.to_str().ok_or_else(||error("export_unavailable", "Invalid Windows path"))?;
    let text=text.strip_prefix(r"\\?\").unwrap_or(text);
    if text.as_bytes().get(1)!=Some(&b':') || text.contains('\0') {
        return Err(error("export_unavailable", "Only local generated files are supported"));
    }
    let wide:Vec<u16>=std::ffi::OsStr::new(text).encode_wide().chain(Some(0)).collect();
    unsafe {
        let hr=CoInitializeEx(null(), COINIT_APARTMENTTHREADED as u32);
        if hr<0 { return Err(error("export_unavailable", format!("Windows COM initialization failed: {hr:#x}"))); }
        let result=match action {
            FileAction::Open => {
                let verb:Vec<u16>="open".encode_utf16().chain(Some(0)).collect();
                let result=ShellExecuteW(null_mut(), verb.as_ptr(), wide.as_ptr(), null(), null(), 1) as isize;
                if result>32 {Ok(())} else {Err(error("export_unavailable", format!("Windows could not open the video (code {result}); check its default MP4 application")))}
            },
            FileAction::Reveal => {
                let pidl=ILCreateFromPathW(wide.as_ptr());
                if pidl.is_null() {Err(error("export_unavailable", "Windows could not locate the video"))}
                else {
                    let result=SHOpenFolderAndSelectItems(pidl, 0, null(), 0);
                    ILFree(pidl);
                    if result>=0 {Ok(())} else {Err(error("export_unavailable", format!("Explorer could not reveal the video: {result:#x}")))}
                }
            }
        };
        CoUninitialize();
        result
    }
}
#[cfg(not(windows))]
fn dispatch(_: &Path, _: FileAction)->Result<(), WorkerError> {
    Err(error("export_unavailable", "File actions currently support Windows only"))
}
