import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from types import SimpleNamespace
from unittest.mock import patch

from folderproof.core import _digest, compare, create_manifest, duplicates, load_manifest, scan, ScanError


class FolderProofTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.base = Path(self.tmp.name)
        self.root = self.base / "source"
        self.root.mkdir()
        self.manifest = self.base / "manifest.json"

    def put(self, name, content):
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(content)
        return path

    def test_scan_nested_unicode_empty_and_binary(self):
        self.put("nested/作业.txt", "你好".encode("utf-8"))
        self.put("empty.bin", b"")
        self.put("bytes.bin", bytes(range(256)))
        data = scan(self.root)
        self.assertEqual(list(data["files"]), ["bytes.bin", "empty.bin", "nested/作业.txt"])
        self.assertEqual(data["files"]["empty.bin"], {"size": 0, "sha256": hashlib.sha256(b"").hexdigest()})
        self.assertEqual(data["files"]["bytes.bin"]["sha256"], hashlib.sha256(bytes(range(256))).hexdigest())

    def test_large_hash_stream(self):
        content = b"a" * (1024 * 1024 + 137)
        self.put("big", content)
        self.assertEqual(scan(self.root)["files"]["big"]["sha256"], hashlib.sha256(content).hexdigest())

    def test_windows_path_and_handle_metadata_can_differ(self):
        path = self.put("data", b"contents")
        real = path.lstat()
        alternate = SimpleNamespace(
            st_mode=real.st_mode, st_dev=real.st_dev + 1, st_ino=real.st_ino,
            st_size=real.st_size, st_mtime_ns=real.st_mtime_ns,
            st_ctime_ns=real.st_ctime_ns + 1,
        )
        with patch("folderproof.core.os.name", "nt"), patch.object(type(path), "lstat", return_value=alternate):
            self.assertEqual(_digest(path, alternate)["sha256"], hashlib.sha256(b"contents").hexdigest())

    def test_windows_detects_path_metadata_change(self):
        path = self.put("data", b"contents")
        initial = path.lstat()
        latest = SimpleNamespace(
            st_mode=initial.st_mode, st_dev=initial.st_dev, st_ino=initial.st_ino,
            st_size=initial.st_size, st_mtime_ns=initial.st_mtime_ns + 1,
            st_ctime_ns=initial.st_ctime_ns,
        )
        with patch("folderproof.core.os.name", "nt"), patch.object(type(path), "lstat", return_value=latest):
            with self.assertRaises(ScanError):
                _digest(path, initial)

    def test_empty_root(self):
        self.assertEqual(scan(self.root)["files"], {})

    def test_deterministic_manifest(self):
        self.put("a", b"one")
        create_manifest(self.root, self.manifest)
        second = self.base / "second.json"
        create_manifest(self.root, second)
        self.assertEqual(self.manifest.read_bytes(), second.read_bytes())
        self.assertEqual(load_manifest(self.manifest), scan(self.root))

    def test_changed_same_size_and_missing_added(self):
        a = self.put("a", b"abc")
        b = self.put("b", b"keep")
        expected = scan(self.root)
        a.write_bytes(b"xyz")
        b.unlink()
        self.put("c", b"new")
        result = compare(expected, scan(self.root))
        self.assertFalse(result["match"])
        self.assertEqual(result["changed"], ["a"])
        self.assertEqual(result["missing"], ["b"])
        self.assertEqual(result["added"], ["c"])

    def test_transplant_snapshot(self):
        self.put("a", b"test")
        another = self.base / "other"
        another.mkdir()
        (another / "a").write_bytes(b"test")
        self.assertTrue(compare(scan(self.root), scan(another))["match"])

    def test_duplicates_read_only(self):
        self.put("a", b"repeat")
        self.put("nested/b", b"repeat")
        self.put("c", b"unique")
        self.put("one-empty", b"")
        self.put("two-empty", b"")
        first = scan(self.root)
        groups = duplicates(first)
        self.assertEqual([g["paths"] for g in groups], [["a", "nested/b"], ["one-empty", "two-empty"]])
        self.assertEqual(first, scan(self.root))

    def test_no_overwrite(self):
        self.manifest.write_bytes(b"existing")
        with self.assertRaises(FileExistsError):
            create_manifest(self.root, self.manifest)
        self.assertEqual(self.manifest.read_bytes(), b"existing")

    def test_manifest_inside_root_rejected(self):
        dest = self.root / "manifest.json"
        with self.assertRaises(ScanError):
            create_manifest(self.root, dest)
        self.assertFalse(dest.exists())

    def test_root_must_be_directory(self):
        file = self.put("notdir", b"x")
        with self.assertRaises(ScanError):
            scan(file)

    def test_invalid_manifest_records(self):
        self.put("valid", b"data")
        valid = scan(self.root)
        for key, bad in [
            ("../escape", {"size": 1, "sha256": "a" * 64}),
            ("/absolute", {"size": 1, "sha256": "a" * 64}),
            ("ok", {"size": -1, "sha256": "a" * 64}),
            ("ok", {"size": True, "sha256": "a" * 64}),
            ("ok", {"size": 1, "sha256": "invalid"}),
        ]:
            with self.subTest(key=key, bad=bad):
                self.manifest.write_text(json.dumps(dict(valid, files={key: bad})), encoding="utf-8")
                with self.assertRaises(ScanError):
                    load_manifest(self.manifest)

    def test_duplicate_json_key_rejected(self):
        self.manifest.write_text('{"format":"folderproof-1","files":{},"files":{},"skipped":{}}', encoding="utf-8")
        with self.assertRaises(ScanError):
            load_manifest(self.manifest)

    def test_skip_changes_detected(self):
        snapshot = {"format": "folderproof-1", "files": {}, "skipped": {}}
        changed = dict(snapshot, skipped={"link": "link-or-reparse-point"})
        report = compare(snapshot, changed)
        self.assertFalse(report["match"])
        self.assertEqual(report["skipped_changed"], ["link"])

    def test_symlinks_not_followed(self):
        outside = self.base / "outside"
        outside.mkdir()
        (outside / "secret").write_bytes(b"not scanned")
        try:
            (self.root / "dirlink").symlink_to(outside, target_is_directory=True)
            (self.root / "filelink").symlink_to(outside / "secret")
        except (OSError, NotImplementedError):
            self.skipTest("symlink creation unavailable on this system")
        data = scan(self.root)
        self.assertEqual(data["files"], {})
        self.assertEqual(set(data["skipped"]), {"dirlink", "filelink"})

    @unittest.skipUnless(hasattr(os, "mkfifo"), "requires Unix FIFO")
    def test_special_file_skipped(self):
        os.mkfifo(self.root / "pipe")
        self.assertEqual(scan(self.root)["skipped"], {"pipe": "non-regular-file"})

    def run_cli(self, *args):
        return subprocess.run([sys.executable, "-m", "folderproof", *map(str, args)],
                              capture_output=True, text=True, check=False)

    def test_cli_full_workflow(self):
        self.put("a", b"same")
        self.put("b", b"same")
        made = self.run_cli("snapshot", self.root, self.manifest)
        self.assertEqual(made.returncode, 0, made.stderr)
        self.assertEqual(json.loads(made.stdout)["files"], 2)
        same = self.run_cli("verify", self.root, self.manifest)
        self.assertEqual(same.returncode, 0, same.stderr)
        self.assertTrue(json.loads(same.stdout)["match"])
        dup = self.run_cli("duplicates", self.root)
        self.assertEqual(dup.returncode, 0, dup.stderr)
        self.assertEqual(json.loads(dup.stdout)["groups"][0]["paths"], ["a", "b"])
        self.put("a", b"different")
        changed = self.run_cli("verify", self.root, self.manifest)
        self.assertEqual(changed.returncode, 1, changed.stderr)
        self.assertEqual(json.loads(changed.stdout)["changed"], ["a"])

    def test_cli_error(self):
        result = self.run_cli("verify", self.root, self.manifest)
        self.assertEqual(result.returncode, 2)
        self.assertIn("folderproof:", result.stderr)


if __name__ == "__main__":
    unittest.main()
