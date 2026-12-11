//! Private runtime resolution. Debug builds retain development lookup; release builds fail closed.
use crate::worker::{error, WorkerError};
use serde::Deserialize;
use sha2::{Digest, Sha256};
use std::{
    collections::BTreeMap,
    path::{Path, PathBuf},
    process::Command,
};
use tauri::Manager;

pub const PIPELINE: &[(&str, &[u8])] = &[
    (
        "candidate_evidence.py",
        include_bytes!("../../../candidate_evidence.py"),
    ),
    (
        "clip_boundary_experiment.py",
        include_bytes!("../../../clip_boundary_experiment.py"),
    ),
    (
        "dense_observations.py",
        include_bytes!("../../../dense_observations.py"),
    ),
    (
        "dense_to_shared.py",
        include_bytes!("../../../dense_to_shared.py"),
    ),
    ("dev_test.py", include_bytes!("../../../dev_test.py")),
    ("evaluation.py", include_bytes!("../../../evaluation.py")),
    (
        "export_longform.py",
        include_bytes!("../../../export_longform.py"),
    ),
    (
        "export_shorts.py",
        include_bytes!("../../../export_shorts.py"),
    ),
    (
        "highlight_evaluation.py",
        include_bytes!("../../../highlight_evaluation.py"),
    ),
    (
        "inspect_candidate_evidence.py",
        include_bytes!("../../../inspect_candidate_evidence.py"),
    ),
    ("main.py", include_bytes!("../../../main.py")),
    ("media_probe.py", include_bytes!("../../../media_probe.py")),
    ("motion.py", include_bytes!("../../../motion.py")),
    (
        "multimodal_timeline.py",
        include_bytes!("../../../multimodal_timeline.py"),
    ),
    (
        "observation_persistence.py",
        include_bytes!("../../../observation_persistence.py"),
    ),
    ("pipeline.py", include_bytes!("../../../pipeline.py")),
    (
        "semantic_events.py",
        include_bytes!("../../../semantic_events.py"),
    ),
    (
        "shared_analysis.py",
        include_bytes!("../../../shared_analysis.py"),
    ),
    (
        "source_identity.py",
        include_bytes!("../../../source_identity.py"),
    ),
    (
        "timeline_query.py",
        include_bytes!("../../../timeline_query.py"),
    ),
    (
        "transcription.py",
        include_bytes!("../../../transcription.py"),
    ),
    ("windows.py", include_bytes!("../../../windows.py")),
];
#[derive(Debug)]
pub struct Resources {
    pub worker: PathBuf,
    pub pipeline: PathBuf,
    pub python: PathBuf,
    pub ffprobe: PathBuf,
    private_root: Option<PathBuf>,
}
#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct Inventory {
    schema_version: u32,
    files: BTreeMap<String, String>,
}
fn invalid(message: impl ToString) -> WorkerError {
    error("runtime_invalid", message)
}
fn regular(root: &Path, relative: &str) -> Result<PathBuf, WorkerError> {
    let path = root.join(relative);
    crate::media::safe_path(&path, false).map_err(|e| invalid(e.message))?;
    let path = path.canonicalize().map_err(invalid)?;
    if !path.starts_with(root) {
        return Err(invalid("Runtime resource escapes its root"));
    }
    Ok(path)
}
fn same(root: &Path, name: &str, expected: &[u8]) -> Result<PathBuf, WorkerError> {
    let path = regular(root, name)?;
    if std::fs::read(&path).map_err(invalid)? != expected {
        return Err(invalid(format!("Resource differs from this build: {name}")));
    }
    Ok(path)
}
impl Resources {
    pub fn resolve(resource: &Path, development: bool) -> Result<Self, WorkerError> {
        if !resource.is_absolute() {
            return Err(invalid("Application resource root must be absolute"));
        }
        let resource = resource.canonicalize().map_err(invalid)?;
        if development {
            return Ok(Self {
                worker: resource.join("worker/worker.py"),
                pipeline: PathBuf::from(env!("CARGO_MANIFEST_DIR"))
                    .join("../..")
                    .canonicalize()
                    .map_err(invalid)?,
                python: crate::worker::interpreter(
                    std::env::var_os("CONTENT_PIPELINE_PYTHON"),
                    std::env::var_os("VIRTUAL_ENV"),
                )?,
                ffprobe: "ffprobe".into(),
                private_root: None,
            });
        }
        let private = resource.join("runtime");
        crate::media::safe_path(&private, true).map_err(|e| invalid(e.message))?;
        let private = private.canonicalize().map_err(invalid)?;
        let inventory: Inventory = serde_json::from_slice(
            &std::fs::read(regular(&private, "inventory.json")?).map_err(invalid)?,
        )
        .map_err(invalid)?;
        if inventory.schema_version != 1 {
            return Err(invalid("Unsupported runtime inventory version"));
        }
        for required in [
            "python/python.exe",
            "python/python314.dll",
            "python/python314.zip",
            "media/ffmpeg.exe",
            "media/ffprobe.exe",
        ] {
            if !inventory.files.contains_key(required) {
                return Err(invalid(format!(
                    "Missing private runtime inventory entry: {required}"
                )));
            }
        }
        for (name, hash) in &inventory.files {
            if name.contains('\\')
                || name
                    .split('/')
                    .any(|s| s.is_empty() || s == "." || s == ".." || s.contains(':'))
                || name == "inventory.json"
            {
                return Err(invalid("Unsafe runtime inventory path"));
            }
            let path = regular(&private, name)?;
            let bytes = std::fs::read(path).map_err(invalid)?;
            if bytes.is_empty()
                || Sha256::digest(&bytes)
                    .iter()
                    .map(|b| format!("{b:02x}"))
                    .collect::<String>()
                    != *hash
            {
                return Err(invalid(format!("Runtime digest mismatch: {name}")));
            }
        }
        // Prevent undeclared executable/importable content in the private runtime.
        fn check_tree(
            root: &Path,
            dir: &Path,
            files: &BTreeMap<String, String>,
        ) -> Result<(), WorkerError> {
            crate::media::safe_path(dir, true).map_err(|e| invalid(e.message))?;
            for entry in std::fs::read_dir(dir).map_err(invalid)? {
                let path = entry.map_err(invalid)?.path();
                if path.is_dir() {
                    check_tree(root, &path, files)?;
                } else {
                    let relative = path
                        .strip_prefix(root)
                        .map_err(invalid)?
                        .to_string_lossy()
                        .replace('\\', "/");
                    if relative != "inventory.json" && !files.contains_key(&relative) {
                        return Err(invalid("Unlisted runtime resource"));
                    }
                }
            }
            Ok(())
        }
        check_tree(&private, &private, &inventory.files)?;
        let worker = same(
            &resource,
            "worker/worker.py",
            include_bytes!("../../worker/worker.py"),
        )?;
        same(
            &resource,
            "worker/processing.py",
            include_bytes!("../../worker/processing.py"),
        )?;
        let pipeline = resource.join("pipeline");
        for (name, bytes) in PIPELINE {
            same(&pipeline, name, bytes)?;
        }
        for entry in std::fs::read_dir(&pipeline).map_err(invalid)? {
            let entry = entry.map_err(invalid)?;
            if !PIPELINE
                .iter()
                .any(|(name, _)| entry.file_name() == std::ffi::OsStr::new(name))
            {
                return Err(invalid("Unlisted pipeline resource"));
            }
        }
        Ok(Self {
            worker,
            pipeline,
            python: regular(&private, "python/python.exe")?,
            ffprobe: regular(&private, "media/ffprobe.exe")?,
            private_root: Some(private),
        })
    }
    pub fn worker_command(&self) -> Result<Command, WorkerError> {
        let mut command = crate::worker::command_with_python(&self.worker, &self.python)?;
        command.env("CONTENT_PIPELINE_ROOT", &self.pipeline);
        if let Some(root) = &self.private_root {
            // Existing pipeline uses bare ffmpeg/ffprobe. Private cwd + private-only
            // child PATH preserves those calls without global fallback or algorithm edits.
            command
                .current_dir(root.join("media"))
                .env("PATH", root.join("media"));
            command.env("CONTENT_PIPELINE_PACKAGED_ROOT", root.parent().unwrap());
        } else {
            command.env_remove("CONTENT_PIPELINE_PACKAGED_ROOT");
        }
        Ok(command)
    }
    pub fn allow_output(&self, path: &Path) -> Result<(), WorkerError> {
        if let Some(root) = &self.private_root {
            if path
                .canonicalize()
                .map_err(invalid)?
                .starts_with(root.parent().unwrap())
            {
                return Err(invalid(
                    "Processing outputs must be outside application resources",
                ));
            }
        }
        Ok(())
    }
}
pub fn for_app(app: &tauri::AppHandle) -> Result<Resources, WorkerError> {
    let root = app.path().resource_dir().map_err(invalid)?;
    Resources::resolve(&root, cfg!(debug_assertions))
}

#[cfg(test)]
mod tests {
    use super::*;
    struct Fixture(PathBuf);
    impl Fixture {
        fn new() -> Self {
            static ID: std::sync::atomic::AtomicU64 = std::sync::atomic::AtomicU64::new(0);
            let root = std::env::temp_dir().join(format!(
                "runtime space 空-{}-{}",
                std::process::id(),
                ID.fetch_add(1, std::sync::atomic::Ordering::Relaxed)
            ));
            std::fs::create_dir_all(&root).unwrap();
            let f = Self(root.canonicalize().unwrap());
            for (name, bytes) in PIPELINE {
                f.write(&format!("pipeline/{name}"), bytes);
            }
            f.write("worker/worker.py", include_bytes!("../../worker/worker.py"));
            f.write(
                "worker/processing.py",
                include_bytes!("../../worker/processing.py"),
            );
            let mut files = BTreeMap::new();
            for name in [
                "python/python.exe",
                "python/python314.dll",
                "python/python314.zip",
                "media/ffmpeg.exe",
                "media/ffprobe.exe",
            ] {
                // Deliberately inert fixture bytes; never execute these files.
                f.write(&format!("runtime/{name}"), b"inert test resource");
                files.insert(
                    name,
                    Sha256::digest(b"inert test resource")
                        .iter()
                        .map(|b| format!("{b:02x}"))
                        .collect::<String>(),
                );
            }
            f.write(
                "runtime/inventory.json",
                serde_json::json!({"schema_version":1,"files":files})
                    .to_string()
                    .as_bytes(),
            );
            f
        }
        fn write(&self, name: &str, bytes: &[u8]) {
            let p = self.0.join(name);
            std::fs::create_dir_all(p.parent().unwrap()).unwrap();
            std::fs::write(p, bytes).unwrap();
        }
    }
    impl Drop for Fixture {
        fn drop(&mut self) {
            let _ = std::fs::remove_dir_all(&self.0);
        }
    }
    #[test]
    fn development_preserves_checkout_and_worker() {
        let f = Fixture::new();
        let r = Resources::resolve(&f.0, true).unwrap();
        assert_eq!(r.ffprobe, PathBuf::from("ffprobe"));
        assert!(r.pipeline.join("dev_test.py").is_file());
        assert!(r.private_root.is_none());
        assert!(r.worker_command().is_ok());
    }
    #[test]
    fn private_commands_use_absolute_unicode_paths_without_global_fallback() {
        let f = Fixture::new();
        let r = Resources::resolve(&f.0, false).unwrap();
        let cmd = r.worker_command().unwrap();
        assert_eq!(
            cmd.get_program(),
            f.0.join("runtime/python/python.exe").as_os_str()
        );
        assert_eq!(
            cmd.get_current_dir(),
            Some(f.0.join("runtime/media").as_path())
        );
        let env: BTreeMap<_, _> = cmd.get_envs().collect();
        assert_eq!(
            env.get(std::ffi::OsStr::new("PATH")),
            Some(&Some(f.0.join("runtime/media").as_os_str()))
        );
        assert!(r.ffprobe.is_absolute());
        assert!(r.allow_output(&f.0).is_err());
        assert!(r.allow_output(&std::env::temp_dir()).is_ok());
    }
    #[test]
    fn missing_private_python_does_not_fall_back() {
        let f = Fixture::new();
        std::fs::remove_file(f.0.join("runtime/python/python.exe")).unwrap();
        assert!(Resources::resolve(&f.0, false).is_err());
    }
    #[test]
    fn changed_tool_and_unlisted_resource_rejected() {
        let f = Fixture::new();
        f.write("runtime/media/ffprobe.exe", b"changed");
        assert!(Resources::resolve(&f.0, false).is_err());
        let f = Fixture::new();
        f.write("runtime/python/extra.py", b"unlisted");
        assert!(Resources::resolve(&f.0, false).is_err());
    }
    #[test]
    fn invalid_inventory_and_version_rejected() {
        for bytes in [
            b"not json".as_slice(),
            br#"{"schema_version":2,"files":{}}"#,
            br#"{"schema_version":1,"files":{}}"#,
        ] {
            let f = Fixture::new();
            f.write("runtime/inventory.json", bytes);
            assert!(Resources::resolve(&f.0, false).is_err());
        }
    }
    #[test]
    fn changed_worker_or_pipeline_rejected() {
        for name in [
            "worker/worker.py",
            "worker/processing.py",
            "pipeline/main.py",
        ] {
            let f = Fixture::new();
            f.write(name, b"changed");
            assert!(Resources::resolve(&f.0, false).is_err());
        }
    }
    #[test]
    fn resource_resolution_does_not_use_current_directory() {
        let f = Fixture::new();
        let r = Resources::resolve(&f.0, false).unwrap();
        assert!(r.pipeline.starts_with(&f.0));
        assert!(r.worker.starts_with(&f.0));
        assert!(Resources::resolve(Path::new("."), false).is_err());
        assert!(Resources::resolve(
            &std::env::temp_dir().join("nonexistent-private-runtime-09a"),
            false
        )
        .is_err());
    }
}
