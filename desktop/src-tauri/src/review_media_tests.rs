use super::*;
use crate::{jobs::Progress, processing::Processing};
use std::time::{SystemTime, UNIX_EPOCH};
pub(crate) struct Fixture {
    root: PathBuf,
    pub(crate) snapshot: Snapshot,
}
impl Fixture {
    pub(crate) fn new() -> Self {
        let root = std::env::temp_dir().join(format!(
            "review media 空 {}",
            SystemTime::now()
                .duration_since(UNIX_EPOCH)
                .unwrap()
                .as_nanos()
        ));
        std::fs::create_dir(&root).unwrap();
        let kinds = [
            "shorts", "shorts", "shorts", "shorts", "shorts", "longform", "review", "analysis",
        ];
        let artifacts = kinds
            .iter()
            .enumerate()
            .map(|(i, kind)| {
                let path = root.join(format!(
                    "clip 空 {i}.{}",
                    if i < 6 { "mp4" } else { "json" }
                ));
                // Byte fixtures exercise transport, not MP4 decoding.
                let bytes = vec![i as u8; 2048];
                std::fs::write(&path, &bytes).unwrap();
                Artifact {
                    path: path.to_str().unwrap().into(),
                    kind: kind.to_string(),
                    size_bytes: bytes.len() as u64,
                    sha256: Sha256::digest(&bytes)
                        .iter()
                        .map(|b| format!("{b:02x}"))
                        .collect(),
                    duration_seconds: if i < 6 { Some(15.0) } else { None },
                }
            })
            .collect();
        let snapshot = Snapshot {
            job_id: Some("job-1".into()),
            revision: 4,
            state: Phase::Completed,
            stage: "Completed".into(),
            started_at: Some(1),
            finished_at: Some(2),
            progress: Progress {
                completed: 0,
                total: 0,
            },
            error: None,
            processing: Some(Processing {
                workspace: root.to_str().unwrap().into(),
                mode: "both".into(),
                artifacts,
            }),
        };
        Self { root, snapshot }
    }
    fn access(&self, index: usize) -> (Access, String) {
        let a = artifact(&self.snapshot, "job-1", index).unwrap();
        let (p, f) = open_verified(&self.snapshot, a).unwrap();
        let mut access = Access::default();
        let r = access.insert(&self.snapshot, index, p, f, a.size_bytes);
        (access, r.url)
    }
}
impl Drop for Fixture {
    fn drop(&mut self) {
        std::fs::remove_dir_all(&self.root).unwrap();
    }
}
fn req(url: &str, range: Option<&str>) -> Request<Vec<u8>> {
    let b = Request::builder().uri(url);
    let b = if let Some(r) = range {
        b.header("Range", r)
    } else {
        b
    };
    b.body(vec![]).unwrap()
}
#[test]
fn completed_shorts_longform_and_unicode_paths() {
    let f = Fixture::new();
    for index in [0, 5] {
        let (mut a, url) = f.access(index);
        let r = serve(&mut a, &f.snapshot, &req(&url, Some("bytes=2-9")));
        assert_eq!(r.status(), 206);
        assert_eq!(r.body(), &vec![index as u8; 8]);
        assert_eq!(r.headers()["Content-Range"], "bytes 2-9/2048");
        assert_eq!(r.headers()["Cache-Control"], "no-store");
    }
}
#[test]
fn job_types_and_incomplete_outputs_rejected() {
    let f = Fixture::new();
    for state in [
        Phase::Idle,
        Phase::Starting,
        Phase::Running,
        Phase::Cancelling,
        Phase::Failed,
        Phase::Cancelled,
    ] {
        let mut s = f.snapshot.clone();
        s.state = state;
        assert!(artifact(&s, "job-1", 0).is_err());
    }
    let mut s = f.snapshot.clone();
    s.processing = None;
    assert!(artifact(&s, "job-1", 0).is_err());
    let mut s = f.snapshot.clone();
    s.processing.as_mut().unwrap().artifacts.pop();
    assert!(artifact(&s, "job-1", 0).is_err());
    for i in [6, 7, 99] {
        assert!(artifact(&f.snapshot, "job-1", i).is_err());
    }
    assert!(artifact(&f.snapshot, "other", 0).is_err());
}
#[test]
fn arbitrary_paths_tokens_and_traversal_rejected() {
    let f = Fixture::new();
    let (mut access, _) = f.access(0);
    for u in [
        "http://review-media.localhost/C:/secret.mp4",
        "http://review-media.localhost/../1",
        "http://review-media.localhost/%31",
        "http://review-media.localhost/99",
        "http://review-media.localhost/1?q=a",
    ] {
        assert_eq!(serve(&mut access, &f.snapshot, &req(u, None)).status(), 403);
    }
    let mut s = f.snapshot.clone();
    s.processing.as_mut().unwrap().artifacts[0].path =
        f.root.join("../secret.mp4").to_string_lossy().into();
    assert!(artifact(&s, "job-1", 0).is_err());
    s.processing.as_mut().unwrap().workspace = f.root.join("different").to_string_lossy().into();
    assert!(artifact(&s, "job-1", 0).is_err());
}
#[test]
fn missing_and_same_size_replaced_content_rejected() {
    let f = Fixture::new();
    let a = &f.snapshot.processing.as_ref().unwrap().artifacts[0];
    std::fs::write(&a.path, vec![42u8; 2048]).unwrap();
    assert!(open_verified(&f.snapshot, a).is_err());
    std::fs::remove_file(&a.path).unwrap();
    assert!(artifact(&f.snapshot, "job-1", 0).is_err());
}
#[test]
fn pinned_handle_denies_write_and_delete() {
    let f = Fixture::new();
    let (_access, _) = f.access(0);
    let path = &f.snapshot.processing.as_ref().unwrap().artifacts[0].path;
    assert!(OpenOptions::new().write(true).open(path).is_err());
    assert!(std::fs::remove_file(path).is_err());
}
#[test]
fn old_references_fail_after_replacement_or_revocation() {
    let f = Fixture::new();
    let (mut a, url) = f.access(0);
    let mut s = f.snapshot.clone();
    s.job_id = Some("next-job".into());
    assert_eq!(serve(&mut a, &s, &req(&url, None)).status(), 403);
    s = f.snapshot.clone();
    s.revision += 1;
    assert_eq!(serve(&mut a, &s, &req(&url, None)).status(), 403);
    a.clear();
    assert_eq!(serve(&mut a, &f.snapshot, &req(&url, None)).status(), 403);
    assert_eq!(a.next, 1);
}
#[test]
fn byte_range_semantics_and_memory_bound() {
    assert_eq!(range(Some("bytes=0-9"), 100).unwrap(), (0, 9, true));
    assert_eq!(range(Some("bytes=90-"), 100).unwrap(), (90, 99, true));
    assert_eq!(range(Some("bytes=-10"), 100).unwrap(), (90, 99, true));
    assert_eq!(range(Some("bytes=90-999"), 100).unwrap(), (90, 99, true));
    assert_eq!(range(None, CHUNK * 10).unwrap(), (0, CHUNK - 1, true));
    assert_eq!(
        range(Some("bytes=0-"), CHUNK * 10).unwrap(),
        (0, CHUNK - 1, true)
    );
    for r in [
        "bytes=",
        "bytes=abc-4",
        "bytes=0-1,5-8",
        "items=0-1",
        "bytes=+1-3",
    ] {
        assert_eq!(range(Some(r), 100), Err(StatusCode::BAD_REQUEST));
    }
    for r in ["bytes=100-", "bytes=9-8", "bytes=-0"] {
        assert_eq!(range(Some(r), 100), Err(StatusCode::RANGE_NOT_SATISFIABLE));
    }
}
#[test]
fn head_and_unsatisfiable_responses() {
    let f = Fixture::new();
    let (mut a, url) = f.access(0);
    let r = serve(
        &mut a,
        &f.snapshot,
        &Request::builder()
            .method("HEAD")
            .uri(&url)
            .body(vec![])
            .unwrap(),
    );
    assert_eq!(r.status(), 200);
    assert!(r.body().is_empty());
    assert_eq!(r.headers()["Content-Length"], "2048");
    let r = serve(&mut a, &f.snapshot, &req(&url, Some("bytes=9999-")));
    assert_eq!(r.status(), 416);
    assert_eq!(r.headers()["Content-Range"], "bytes */2048");
    assert_eq!(
        serve(
            &mut a,
            &f.snapshot,
            &Request::builder()
                .method("POST")
                .uri(&url)
                .body(vec![])
                .unwrap()
        )
        .status(),
        405
    );
}
#[test]
fn context_is_local_main_only() {
    assert!(trusted("main", "http://tauri.localhost"));
    assert!(!trusted("secondary", "http://tauri.localhost"));
    assert!(!trusted("main", "https://evil.example"));
    assert!(!trusted("main", "http://tauri.localhost.evil"));
}

#[test]
fn junction_ancestor_rejected() {
    let f = Fixture::new();
    let link = f.root.join("junction");
    let status = std::process::Command::new("cmd")
        .args(["/C", "mklink", "/J"])
        .arg(&link)
        .arg(&f.root)
        .output()
        .unwrap();
    assert!(
        status.status.success(),
        "Could not create test junction: {:?}",
        status
    );
    let result = crate::media::safe_path(&link.join("clip 空 0.mp4"), false);
    std::fs::remove_dir(&link).unwrap();
    assert!(result.is_err());
}

pub(crate) fn reference_status(supervisor: &Supervisor, url: &str) -> StatusCode {
    supervisor.with_snapshot(|s| {
        serve(
            &mut supervisor.media_access.lock().unwrap(),
            s,
            &req(url, None),
        )
        .status()
    })
}

#[test]
fn large_head_and_duplicate_range_headers() {
    let f = Fixture::new();
    let (mut access, url) = f.access(0);
    // HEAD describes full size without attempting a read/allocation.
    access.grants.values_mut().next().unwrap().size = CHUNK * 8;
    let r = serve(
        &mut access,
        &f.snapshot,
        &Request::builder()
            .method("HEAD")
            .uri(&url)
            .body(vec![])
            .unwrap(),
    );
    assert_eq!(r.status(), 200);
    assert_eq!(r.headers()["Content-Length"], (CHUNK * 8).to_string());
    assert!(r.body().is_empty());
    let r = serve(
        &mut access,
        &f.snapshot,
        &Request::builder()
            .uri(&url)
            .header("Range", "bytes=0-1")
            .header("Range", "bytes=3-4")
            .body(vec![])
            .unwrap(),
    );
    assert_eq!(r.status(), 400);
}
