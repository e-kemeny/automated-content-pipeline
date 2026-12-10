//! Current-job-only media transport. No filesystem paths are accepted from IPC/URLs.
use crate::{
    jobs::{Phase, Snapshot, Supervisor},
    processing::Artifact,
    worker::{error, WorkerError},
};
use serde::Serialize;
use sha2::{Digest, Sha256};
use std::{
    collections::HashMap,
    fs::{File, OpenOptions},
    io::{Read, Seek, SeekFrom},
    path::{Component, Path, PathBuf},
    sync::Arc,
};
use tauri::{
    http::{Request, Response, StatusCode},
    Manager, State,
};
const CHUNK: u64 = 1024 * 1024;

#[derive(Clone, Serialize)]
#[serde(rename_all = "camelCase")]
pub struct MediaReference {
    pub job_id: String,
    pub artifact_index: usize,
    pub url: String,
    pub mime_type: &'static str,
}
struct Grant {
    job: String,
    revision: u64,
    index: usize,
    path: PathBuf,
    file: File,
    size: u64,
}
#[derive(Default)]
pub struct Access {
    next: u64,
    grants: HashMap<String, Grant>,
}
impl Access {
    // Counter deliberately survives revocation: references are never reused within this process.
    pub fn clear(&mut self) {
        self.grants.clear();
    }
    fn insert(
        &mut self,
        s: &Snapshot,
        index: usize,
        path: PathBuf,
        file: File,
        size: u64,
    ) -> MediaReference {
        self.next += 1;
        let token = format!("{}-{}", s.job_id.as_deref().unwrap(), self.next);
        let reference = MediaReference {
            job_id: s.job_id.clone().unwrap(),
            artifact_index: index,
            url: format!("http://review-media.localhost/{token}"),
            mime_type: "video/mp4",
        };
        // One pinned handle per artifact, not per request.
        self.grants.retain(|_, g| g.index != index);
        self.grants.insert(
            token,
            Grant {
                job: reference.job_id.clone(),
                revision: s.revision,
                index,
                path,
                file,
                size,
            },
        );
        reference
    }
}
fn denied(message: &str) -> WorkerError {
    error("media_unavailable", message)
}
fn artifact<'a>(s: &'a Snapshot, job: &str, index: usize) -> Result<&'a Artifact, WorkerError> {
    if s.state != Phase::Completed
        || s.job_id.as_deref() != Some(job)
        || s.error.is_some()
        || s.finished_at.is_none()
    {
        return Err(denied(
            "Media requires the current completed processing job",
        ));
    }
    let p = s
        .processing
        .as_ref()
        .ok_or_else(|| denied("Diagnostic jobs have no review media"))?;
    // Reuse the complete-set validator, including its path and kind checks.
    crate::processing::validate_artifacts(
        &p.artifacts,
        &crate::media::Config {
            video: String::new(),
            workspace: p.workspace.clone(),
            mode: p.mode.clone(),
            size_bytes: 0,
            modified_ms: 0,
        },
    )?;
    let a = p
        .artifacts
        .get(index)
        .ok_or_else(|| denied("Unknown artifact index"))?;
    if !["shorts", "longform"].contains(&a.kind.as_str()) {
        return Err(denied("Not a video artifact"));
    }
    Ok(a)
}
fn canonical(s: &Snapshot, a: &Artifact) -> Result<PathBuf, WorkerError> {
    let path = Path::new(&a.path);
    if path.components().any(|c| matches!(c, Component::ParentDir)) {
        return Err(denied("Traversal rejected"));
    }
    crate::media::safe_path(path, false)?;
    let workspace = Path::new(&s.processing.as_ref().unwrap().workspace);
    crate::media::safe_path(workspace, true)?;
    let root = workspace
        .canonicalize()
        .map_err(|e| error("media_unavailable", e))?;
    let path = path
        .canonicalize()
        .map_err(|e| error("media_unavailable", e))?;
    if !path.starts_with(root) {
        return Err(denied("Artifact is outside its workspace"));
    }
    Ok(path)
}
#[cfg(windows)]
fn handle_path(file: &File) -> Result<PathBuf, WorkerError> {
    use std::os::windows::{ffi::OsStringExt, io::AsRawHandle};
    use windows_sys::Win32::Storage::FileSystem::GetFinalPathNameByHandleW;
    let mut buffer = vec![0u16; 32768];
    let n = unsafe {
        GetFinalPathNameByHandleW(
            file.as_raw_handle(),
            buffer.as_mut_ptr(),
            buffer.len() as u32,
            0,
        )
    };
    if n == 0 || n as usize >= buffer.len() {
        return Err(denied("Cannot resolve opened file identity"));
    }
    Ok(PathBuf::from(std::ffi::OsString::from_wide(
        &buffer[..n as usize],
    )))
}
#[cfg(not(windows))]
fn handle_path(_: &File) -> Result<PathBuf, WorkerError> {
    Err(denied(
        "Secure review media currently supports Windows only",
    ))
}
fn open_verified(s: &Snapshot, a: &Artifact) -> Result<(PathBuf, File), WorkerError> {
    let path = canonical(s, a)?;
    let mut options = OpenOptions::new();
    options.read(true);
    #[cfg(windows)]
    {
        use std::os::windows::fs::OpenOptionsExt;
        options.share_mode(1);
    } // FILE_SHARE_READ: deny writes/deletion, including other handles.
    let mut file = options
        .open(&path)
        .map_err(|e| error("media_unavailable", e))?;
    if handle_path(&file)? != path || canonical(s, a)? != path {
        return Err(denied("Opened path changed"));
    }
    if !file
        .metadata()
        .map_err(|e| error("media_unavailable", e))?
        .is_file()
    {
        return Err(denied("Not a regular file"));
    }
    let mut hash = Sha256::new();
    let mut buffer = [0u8; 65536];
    let mut size = 0;
    loop {
        let n = file
            .read(&mut buffer)
            .map_err(|e| error("media_unavailable", e))?;
        if n == 0 {
            break;
        }
        size += n as u64;
        hash.update(&buffer[..n]);
    }
    if size != a.size_bytes
        || hash
            .finalize()
            .iter()
            .map(|b| format!("{b:02x}"))
            .collect::<String>()
            != a.sha256.to_ascii_lowercase()
    {
        return Err(denied("Artifact content changed"));
    }
    Ok((path, file))
}
fn trusted(label: &str, url: &str) -> bool {
    label == "main"
        && (url == "http://tauri.localhost"
            || url == "tauri://localhost"
            || (cfg!(debug_assertions) && url == "http://127.0.0.1:1420"))
}
pub fn context_allowed(app: &tauri::AppHandle, label: &str) -> bool {
    app.get_webview_window(label)
        .and_then(|w| w.url().ok())
        .is_some_and(|u| trusted(label, &u.origin().ascii_serialization()))
}
#[tauri::command]
pub async fn authorize_review_media(
    window: tauri::WebviewWindow,
    supervisor: State<'_, Arc<Supervisor>>,
    job_id: String,
    artifact_index: usize,
) -> Result<MediaReference, WorkerError> {
    if !context_allowed(window.app_handle(), window.label()) {
        return Err(denied(
            "Review media is restricted to the local main window",
        ));
    }
    let supervisor = supervisor.inner().clone();
    tauri::async_runtime::spawn_blocking(move || authorize(&supervisor, &job_id, artifact_index))
        .await
        .map_err(|e| error("media_unavailable", e))?
}
pub(crate) fn authorize(
    supervisor: &Supervisor,
    job: &str,
    index: usize,
) -> Result<MediaReference, WorkerError> {
    let snapshot = supervisor.snapshot();
    let a = artifact(&snapshot, job, index)?;
    // Hash only on authorization, off the UI thread. Each range uses the pinned read-only handle.
    let (path, file) = open_verified(&snapshot, a)?;
    supervisor.with_snapshot(|current| {
        artifact(current, job, index)?;
        if current.revision != snapshot.revision {
            return Err(denied("Job changed during authorization"));
        }
        Ok(supervisor
            .media_access
            .lock()
            .unwrap()
            .insert(current, index, path, file, a.size_bytes))
    })
}
// Reuse review authorization without issuing or replacing a streaming grant.
// Keep the file pinned and the job lock held through the OS dispatch.
pub(crate) fn with_verified_artifact<T>(
    supervisor: &Supervisor, job: &str, index: usize,
    action: impl FnOnce(&Path) -> Result<T, WorkerError>,
) -> Result<T, WorkerError> {
    let snapshot = supervisor.snapshot();
    let a = artifact(&snapshot, job, index)?;
    let (path, file) = open_verified(&snapshot, a)?;
    supervisor.with_snapshot(|current| {
        artifact(current, job, index)?;
        if current.revision != snapshot.revision || canonical(current, a)? != path || handle_path(&file)? != path {
            return Err(denied("Job or artifact changed before file action"));
        }
        action(&path)
    })
}
// Single byte ranges only. Malformed/multiple ranges are rejected, never interpreted as paths.
fn range(value: Option<&str>, size: u64) -> Result<(u64, u64, bool), StatusCode> {
    if size == 0 {
        return Err(StatusCode::RANGE_NOT_SATISFIABLE);
    }
    let Some(value) = value else {
        return Ok((0, (size - 1).min(CHUNK - 1), size > CHUNK));
    };
    let text = value
        .strip_prefix("bytes=")
        .ok_or(StatusCode::BAD_REQUEST)?;
    let (start, end) = text.split_once('-').ok_or(StatusCode::BAD_REQUEST)?;
    let number = |s: &str| {
        if s.is_empty() || !s.bytes().all(|b| b.is_ascii_digit()) {
            return Err(StatusCode::BAD_REQUEST);
        }
        s.parse::<u64>().map_err(|_| StatusCode::BAD_REQUEST)
    };
    let (start, end) = if start.is_empty() {
        let n = number(end)?;
        if n == 0 {
            return Err(StatusCode::RANGE_NOT_SATISFIABLE);
        }
        (size.saturating_sub(n), size - 1)
    } else {
        let first = number(start)?;
        let last = if end.is_empty() {
            size - 1
        } else {
            number(end)?
        };
        if first >= size || last < first {
            return Err(StatusCode::RANGE_NOT_SATISFIABLE);
        }
        (first, last.min(size - 1))
    };
    Ok((start, end.min(start.saturating_add(CHUNK - 1)), true))
}
fn response(status: StatusCode) -> Response<Vec<u8>> {
    Response::builder()
        .status(status)
        .header("Cache-Control", "no-store")
        .body(vec![])
        .unwrap()
}
fn serve(access: &mut Access, s: &Snapshot, request: &Request<Vec<u8>>) -> Response<Vec<u8>> {
    let token = request.uri().path().strip_prefix('/').unwrap_or("");
    if token.is_empty()
        || !token
            .bytes()
            .all(|b| b.is_ascii_alphanumeric() || b == b'-')
        || request.uri().query().is_some()
    {
        return response(StatusCode::FORBIDDEN);
    }
    let Some(g) = access.grants.get_mut(token) else {
        return response(StatusCode::FORBIDDEN);
    };
    let Ok(a) = artifact(s, &g.job, g.index) else {
        return response(StatusCode::FORBIDDEN);
    };
    if s.revision != g.revision
        || canonical(s, a).ok().as_ref() != Some(&g.path)
        || handle_path(&g.file).ok().as_ref() != Some(&g.path)
    {
        return response(StatusCode::FORBIDDEN);
    }
    if request.method() != "GET" && request.method() != "HEAD" {
        return response(StatusCode::METHOD_NOT_ALLOWED);
    }
    if request.headers().get_all("Range").iter().count() > 1 {
        return response(StatusCode::BAD_REQUEST);
    }
    let header = match request.headers().get("Range") {
        Some(v) => match v.to_str() {
            Ok(s) => Some(s),
            Err(_) => return response(StatusCode::BAD_REQUEST),
        },
        None => None,
    };
    let (start, end, partial) = match range(header, g.size) {
        Ok(r) => r,
        Err(code) => {
            let mut r = response(code);
            if code == StatusCode::RANGE_NOT_SATISFIABLE {
                r.headers_mut().insert(
                    "Content-Range",
                    format!("bytes */{}", g.size).parse().unwrap(),
                );
            }
            return r;
        }
    };
    // HEAD without a Range describes the entire representation without allocating it.
    let (start, end, partial) = if request.method() == "HEAD" && header.is_none() {
        (0, g.size - 1, false)
    } else {
        (start, end, partial)
    };
    let length = end - start + 1;
    let mut bytes = vec![];
    if request.method() == "GET" {
        bytes.resize(length as usize, 0);
        if g.file
            .seek(SeekFrom::Start(start))
            .and_then(|_| g.file.read_exact(&mut bytes))
            .is_err()
        {
            return response(StatusCode::GONE);
        }
    }
    let mut b = Response::builder()
        .status(if partial {
            StatusCode::PARTIAL_CONTENT
        } else {
            StatusCode::OK
        })
        .header("Content-Type", "video/mp4")
        .header("Accept-Ranges", "bytes")
        .header("Content-Length", length.to_string())
        .header("Cache-Control", "no-store")
        .header("X-Content-Type-Options", "nosniff");
    if partial {
        b = b.header("Content-Range", format!("bytes {start}-{end}/{}", g.size));
    }
    b.body(bytes).unwrap()
}
pub fn handle(
    app: tauri::AppHandle,
    label: String,
    request: Request<Vec<u8>>,
    responder: tauri::UriSchemeResponder,
) {
    if !context_allowed(&app, &label) {
        responder.respond(response(StatusCode::FORBIDDEN));
        return;
    }
    if let Some(origin) = request.headers().get("Origin") {
        if !origin.to_str().is_ok_and(|o| trusted(&label, o)) {
            responder.respond(response(StatusCode::FORBIDDEN));
            return;
        }
    }
    let supervisor = app.state::<Arc<Supervisor>>();
    // Reserve/replacement uses the same lock: no obsolete response is authorized after replacement.
    // Previously buffered bytes cannot be recalled from WebView2.
    supervisor.with_snapshot(|s| {
        responder.respond(serve(
            &mut supervisor.media_access.lock().unwrap(),
            s,
            &request,
        ))
    });
}
#[cfg(test)]
#[path = "review_media_tests.rs"]
pub(crate) mod tests;
