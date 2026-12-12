"""Prepare a pinned, LOCAL-TESTING-ONLY Windows runtime; no installers or PATH changes."""
import argparse
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import shutil
import stat
import tempfile
import urllib.request
import zipfile

DESKTOP = Path(__file__).resolve().parents[1]
PINS = {
    "python": {
        "version": "3.14.11",
        "url": "https://www.python.org/ftp/python/3.14.11/python-3.14.11-embed-amd64.zip",
        "sha256": "52b9775fe08eb7344068fb2ea161482cd78fdccbbe921603271cd60aaaec5964",
        "evidence": "https://www.python.org/downloads/release/python-31411/",
        "signature": "https://www.python.org/ftp/python/3.14.11/python-3.14.11-embed-amd64.zip.sigstore",
        "source": "https://www.python.org/ftp/python/3.14.11/Python-3.14.11.tar.xz",
    },
    "ffmpeg": {
        "version": "9.1-essentials_build",
        "url": "https://github.com/GyanD/codexffmpeg/releases/download/9.1/ffmpeg-9.1-essentials_build.zip",
        "sha256": "b9bbbb3acece000cbeec994f856649354e52c773807841e78908374b24d658fd",
        "evidence": "https://api.github.com/repos/GyanD/codexffmpeg/releases/tags/9.1",
        "source": "https://github.com/FFmpeg/FFmpeg/tree/n9.1",
    },
}
NOTICE = """LOCAL DEVELOPMENT AND TESTING ONLY. DO NOT DISTRIBUTE.
Python: PSF License and included third-party notices (python/LICENSE.txt).
FFmpeg: GPL version 3 or later; see media/LICENSE and media/README.txt.
FFmpeg remains a separate executable; no direct library linking is introduced.
Archive checksums are pinned from publisher HTTPS metadata, not independent signatures.
Python Sigstore is available but not verified by this stdlib-only script.
No independent FFmpeg archive signature has been verified.
Release blocker: audit exact corresponding sources, build scripts, linked-library
versions/notices, source delivery obligations and applicable redistribution terms.
The upstream FFmpeg tag alone is NOT a complete corresponding-source package.
Inventory hashes are integrity records, not publisher authentication or signing.
"""


def digest(path):
    with Path(path).open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def write_json(path, value):
    path.write_text(json.dumps(value, indent=2, sort_keys=True, ensure_ascii=True) + "\n", encoding="utf-8")


def safe_path(path):
    path = Path(path).absolute()
    for part in (path, *path.parents):
        if part.is_symlink() or (hasattr(part, "is_junction") and part.is_junction()):
            raise ValueError("Symlink/junction paths are not supported")
    return path


def download(pin, cache):
    """Never replace an invalid cached archive; interrupted files stay unpublished."""
    cache = safe_path(cache)
    cache.mkdir(parents=True, exist_ok=True)
    target = cache / pin["url"].rsplit("/", 1)[1]
    safe_path(target)
    if target.exists():
        if not target.is_file() or digest(target) != pin["sha256"]:
            raise ValueError(f"Cached archive checksum mismatch: {target}")
        return target
    fd, name = tempfile.mkstemp(prefix="download-", suffix=".part", dir=cache)
    temporary = Path(name)
    try:
        with os.fdopen(fd, "wb") as out, urllib.request.urlopen(pin["url"], timeout=60) as response:
            if not response.url.startswith("https://"):
                raise ValueError("Refusing non-HTTPS redirect")
            shutil.copyfileobj(response, out)
        if digest(temporary) != pin["sha256"]:
            raise ValueError("Downloaded archive checksum mismatch")
        # Exclusive publication, including races with another preparation process.
        try:
            os.link(temporary, target)
        except FileExistsError:
            if digest(target) != pin["sha256"]:
                raise ValueError("Conflicting cached download")
        return target
    finally:
        temporary.unlink(missing_ok=True)


def extract(archive, destination, kind):
    """No extractall: validate every member, then copy only selected components."""
    selected = set()
    with zipfile.ZipFile(archive) as zipped:
        seen = set()
        for info in zipped.infolist():
            name = info.filename
            parts = PurePosixPath(name).parts
            if (not parts or name.startswith("/") or "\\" in name or ":" in name
                    or any(p in (".", "..") for p in name.rstrip("/").split("/"))
                    or stat.S_ISLNK(info.external_attr >> 16)):
                raise ValueError(f"Unsafe archive member: {name}")
            key = name.rstrip("/").casefold()
            if key in seen:
                raise ValueError("Duplicate archive member")
            seen.add(key)
            if info.is_dir():
                continue
            if kind == "python":
                if len(parts) != 1:
                    raise ValueError("Unexpected embedded Python layout")
                keep = (name in {"python.exe", "python314.zip", "python314._pth", "LICENSE.txt", "python.cat"}
                        or name.endswith((".dll", ".pyd")))
                relative = name
            else:
                if parts[0] != "ffmpeg-9.1-essentials_build":
                    raise ValueError("Unexpected FFmpeg archive root")
                keep = parts[1:] in (("bin", "ffmpeg.exe"), ("bin", "ffprobe.exe"), ("LICENSE",), ("README.txt",))
                relative = parts[-1]
            if not keep:
                continue
            if not 0 < info.file_size <= 300_000_000:
                raise ValueError("Invalid runtime component size")
            destination.mkdir(parents=True, exist_ok=True)
            with zipped.open(info) as source, (destination / relative).open("xb") as out:
                shutil.copyfileobj(source, out)
            selected.add(relative)
    required = ({"python.exe", "python314.dll", "python314.zip", "python314._pth", "LICENSE.txt", "vcruntime140.dll"}
                if kind == "python" else {"ffmpeg.exe", "ffprobe.exe", "LICENSE", "README.txt"})
    if not required <= selected:
        raise ValueError(f"Missing runtime components: {sorted(required - selected)}")


def tree_hashes(root):
    result = {}
    for path in sorted(root.rglob("*")):
        safe_path(path)
        if path.is_file():
            result[path.relative_to(root).as_posix()] = digest(path)
    return result


def copy_application_sources(destination):
    config_path = DESKTOP / "src-tauri/tauri.conf.json"
    mappings = json.loads(config_path.read_text(encoding="utf-8"))["bundle"]["resources"]
    for source, target in mappings.items():
        if not target.startswith(("worker/", "pipeline/")):
            raise ValueError("Unexpected source resource mapping")
        source = (config_path.parent / source).resolve(strict=True)
        output = destination / target
        output.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(source, output)


def prepare(destination, cache):
    destination = safe_path(destination)
    destination.parent.mkdir(parents=True, exist_ok=True)
    # Build in a sibling, so failure cannot publish a partial resource tree.
    with tempfile.TemporaryDirectory(prefix="prepare-runtime-", dir=destination.parent) as scratch:
        stage = Path(scratch) / "resources"
        stage.mkdir()
        for kind, pin in PINS.items():
            archive = download(pin, cache)
            extract(archive, stage / "runtime" / ("python" if kind == "python" else "media"), kind)
        (stage / "runtime/LOCAL_TESTING_ONLY.txt").write_text(NOTICE, encoding="utf-8")
        write_json(stage / "runtime/provenance.json", PINS)
        write_json(stage / "runtime/inventory.json", {"schema_version": 1, "files": tree_hashes(stage / "runtime")})
        copy_application_sources(stage)
        if destination.exists():
            if not destination.is_dir() or tree_hashes(stage) != tree_hashes(destination):
                raise ValueError("Destination differs; choose a new destination (no automatic overwrite)")
            return destination
        # Windows rename fails if destination appeared meanwhile. Windows-only tooling.
        stage.rename(destination)
    return destination


def stage_application(resources, executable, destination):
    resources, executable, destination = map(safe_path, (resources, executable, destination))
    if destination.exists() or not executable.is_file():
        raise ValueError("Require a new destination and an existing release executable")
    inventory = json.loads((resources / "runtime/inventory.json").read_text(encoding="utf-8"))
    actual = tree_hashes(resources / "runtime")
    actual.pop("inventory.json", None)
    if inventory != {"schema_version": 1, "files": actual}:
        raise ValueError("Runtime inventory mismatch")
    destination.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="stage-local-", dir=destination.parent) as scratch:
        stage = Path(scratch) / "application"
        shutil.copytree(resources, stage)
        shutil.copyfile(executable, stage / "content-pipeline-desktop.exe")
        stage.rename(destination)
    return destination


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--destination", type=Path, default=DESKTOP / "build/private-resources")
    parser.add_argument("--cache", type=Path, default=DESKTOP / "build/runtime-downloads")
    parser.add_argument("--stage-executable", type=Path)
    parser.add_argument("--application-directory", type=Path)
    args = parser.parse_args(argv)
    if bool(args.stage_executable) != bool(args.application_directory):
        parser.error("--stage-executable and --application-directory must be supplied together")
    if os.name != "nt":
        parser.error("This preparation workflow targets Windows x64")
    try:
        root = prepare(args.destination, args.cache)
        if args.stage_executable:
            root = stage_application(root, args.stage_executable, args.application_directory)
        print(f"LOCAL TESTING ONLY: {root}")
        print("Public redistribution remains BLOCKED; see standalone-runtime-v09b.md.")
        return 0
    except (OSError, ValueError, zipfile.BadZipFile) as exc:
        print(f"Runtime preparation failed: {exc}")
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
