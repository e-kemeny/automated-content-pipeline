"""Small fixtures only: no runtime downloads or executable launches."""
import io
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import zipfile
import prepare_runtime as runtime


class PreparationTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="runtime test 空 ")
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)

    def archive(self, names):
        path = self.root / "fixture.zip"
        with zipfile.ZipFile(path, "w") as z:
            for name in names:
                z.writestr(name, b"fixture")
        return path

    def fake_extract(self, archive, destination, kind):
        destination.mkdir(parents=True)
        (destination / "tool").write_bytes(b"fixture")

    def fake_sources(self, destination):
        (destination / "worker").mkdir()
        (destination / "worker/worker.py").write_bytes(b"source")

    def prepared(self):
        with patch.object(runtime, "download"), patch.object(runtime, "extract", side_effect=self.fake_extract), patch.object(runtime, "copy_application_sources", side_effect=self.fake_sources):
            return runtime.prepare(self.root / "resources 空", self.root / "cache")

    def test_cached_archive_is_verified_without_network(self):
        archive = self.root / "archive.zip"
        archive.write_bytes(b"verified")
        pin = {"url": "https://example.invalid/archive.zip", "sha256": runtime.digest(archive)}
        with patch.object(runtime.urllib.request, "urlopen") as network:
            self.assertEqual(runtime.download(pin, self.root), archive)
            network.assert_not_called()

    def test_invalid_cached_archive_rejected_without_replacement(self):
        (self.root / "a.zip").write_bytes(b"bad")
        with patch.object(runtime.urllib.request, "urlopen") as network:
            with self.assertRaisesRegex(ValueError, "checksum"):
                runtime.download({"url": "https://example.invalid/a.zip", "sha256": "0" * 64}, self.root)
            network.assert_not_called()
        self.assertEqual((self.root / "a.zip").read_bytes(), b"bad")

    def test_failed_download_is_not_published(self):
        response = io.BytesIO(b"wrong")
        response.url = "https://example.invalid/a.zip"
        with patch.object(runtime.urllib.request, "urlopen", return_value=response):
            with self.assertRaisesRegex(ValueError, "checksum"):
                runtime.download({"url": response.url, "sha256": "0" * 64}, self.root)
        self.assertEqual(list(self.root.iterdir()), [])

    def test_interrupted_download_cleans_temporary_file(self):
        with patch.object(runtime.urllib.request, "urlopen", side_effect=TimeoutError("interrupted")):
            with self.assertRaises(TimeoutError):
                runtime.download({"url": "https://example.invalid/a.zip", "sha256": "0" * 64}, self.root)
        self.assertEqual(list(self.root.iterdir()), [])

    def test_traversal_absolute_and_ads_members_rejected(self):
        for member in ("../escape", "/escape", "C:/escape", "file:stream", "dir//file"):
            with self.subTest(member=member), self.assertRaises(ValueError):
                runtime.extract(self.archive([member]), self.root / "out", "python")
        self.assertFalse((self.root / "out").exists())

    def test_missing_components_fail(self):
        with self.assertRaisesRegex(ValueError, "Missing runtime"):
            runtime.extract(self.archive(["LICENSE.txt"]), self.root / "out", "python")

    def test_selective_extraction_excludes_ffplay(self):
        prefix = "ffmpeg-9.1-essentials_build/"
        names = [prefix + n for n in ("bin/ffmpeg.exe", "bin/ffprobe.exe", "bin/ffplay.exe", "LICENSE", "README.txt")]
        runtime.extract(self.archive(names), self.root / "out", "ffmpeg")
        self.assertEqual({p.name for p in (self.root / "out").iterdir()}, {"ffmpeg.exe", "ffprobe.exe", "LICENSE", "README.txt"})

    def test_inventory_covers_files_and_reuse_preserves_mtimes(self):
        root = self.prepared()
        before = {p: p.stat().st_mtime_ns for p in root.rglob("*") if p.is_file()}
        self.assertEqual(self.prepared(), root)
        self.assertEqual(before, {p: p.stat().st_mtime_ns for p in before})
        inventory = json.loads((root / "runtime/inventory.json").read_text())
        actual = runtime.tree_hashes(root / "runtime")
        actual.pop("inventory.json")
        self.assertEqual(inventory, {"schema_version": 1, "files": actual})

    def test_existing_conflicting_destination_not_overwritten(self):
        root = self.prepared()
        (root / "worker/worker.py").write_bytes(b"user change")
        with self.assertRaisesRegex(ValueError, "Destination differs"):
            self.prepared()
        self.assertEqual((root / "worker/worker.py").read_bytes(), b"user change")

    def test_extraction_failure_never_publishes_destination(self):
        with patch.object(runtime, "download"), patch.object(runtime, "extract", side_effect=ValueError("broken")):
            with self.assertRaises(ValueError):
                runtime.prepare(self.root / "new", self.root / "cache")
        self.assertFalse((self.root / "new").exists())
        self.assertEqual(list(self.root.iterdir()), [])

    def test_staging_rejects_corruption_and_existing_destination(self):
        root = self.prepared()
        exe = self.root / "app.exe"
        exe.write_bytes(b"inert executable")
        target = self.root / "local app 空"
        runtime.stage_application(root, exe, target)
        self.assertEqual((target / "content-pipeline-desktop.exe").read_bytes(), exe.read_bytes())
        with self.assertRaises(ValueError):
            runtime.stage_application(root, exe, target)
        (root / "runtime/python/tool").write_bytes(b"corrupt")
        with self.assertRaisesRegex(ValueError, "inventory"):
            runtime.stage_application(root, exe, self.root / "other")
        self.assertFalse((self.root / "other").exists())

    def test_duplicate_casefold_members_rejected(self):
        with self.assertRaisesRegex(ValueError, "Duplicate"):
            runtime.extract(self.archive(["LICENSE.txt", "license.TXT"]), self.root / "out", "python")

    def test_publication_race_preserves_new_destination(self):
        original = Path.rename
        target = self.root / "resources 空"
        def race(source, destination):
            if Path(destination) == target:
                target.mkdir()
                (target / "user.txt").write_bytes(b"preserve")
                raise FileExistsError("concurrent destination")
            return original(source, destination)
        with patch.object(Path, "rename", race), self.assertRaises(FileExistsError):
            self.prepared()
        self.assertEqual((target / "user.txt").read_bytes(), b"preserve")
        self.assertEqual(list(target.iterdir()), [target / "user.txt"])

    def test_download_race_rejects_conflicting_publication(self):
        import hashlib
        response = io.BytesIO(b"verified")
        response.url = "https://example.invalid/a.zip"
        def race(source, target):
            Path(target).write_bytes(b"conflict")
            raise FileExistsError("concurrent download")
        with patch.object(runtime.urllib.request, "urlopen", return_value=response), patch.object(runtime.os, "link", side_effect=race):
            with self.assertRaisesRegex(ValueError, "Conflicting"):
                runtime.download({"url": response.url, "sha256": hashlib.sha256(b"verified").hexdigest()}, self.root)
        self.assertEqual((self.root / "a.zip").read_bytes(), b"conflict")
        self.assertEqual(len(list(self.root.iterdir())), 1)

    def test_actual_source_mapping_matches_native_closure(self):
        import re
        root = self.root / "sources"
        runtime.copy_application_sources(root)
        native = (runtime.DESKTOP / "src-tauri/src/runtime_resources.rs").read_text()
        names = set(re.findall(r'include_bytes!\("../../../([^"/]+.py)"\)', native))
        self.assertEqual(names, {p.name for p in (root / "pipeline").iterdir()})
        self.assertEqual(len(names), 22)
        self.assertTrue((root / "worker/processing.py").is_file())


if __name__ == "__main__":
    unittest.main()
