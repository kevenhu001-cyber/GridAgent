"""Offline tests for the AtomGit release mirror (no credentials or network)."""
import hashlib
import importlib.util
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

SPEC = importlib.util.spec_from_file_location(
    "atomgit_sync", Path(__file__).resolve().parents[1] / "scripts/sync-atomgit-release.py")
sync = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(sync)


class MirrorTests(unittest.TestCase):
    def test_draft_is_rejected(self):
        with patch.object(sync, "output", return_value='{"isDraft":true}'):
            with self.assertRaises(sync.SyncError):
                sync.get_release("v1.0.0")

    def test_no_published_release_is_valid(self):
        with patch.object(sync, "output", return_value='[{"tagName":"v1","isDraft":true}]'):
            self.assertIsNone(sync.get_release(""))

    def test_attachment_inventory_excludes_source_archives(self):
        release = {"assets": [{"name": "source.zip", "type": "source"},
                              {"name": "setup.exe", "type": "attach", "id": 1},
                              {"name": "SHA256SUMS.txt", "type": "ATTACH_FILE"}]}
        self.assertEqual(sync.attachments(release), {"setup.exe", "SHA256SUMS.txt"})

    def test_manifest_rejects_changed_bytes(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            asset = root / "setup.exe"
            asset.write_bytes(b"installer")
            checksum = hashlib.sha256(b"installer").hexdigest()
            (root / "SHA256SUMS.txt").write_text(f"{checksum}  setup.exe\n")
            names = {"setup.exe", "SHA256SUMS.txt"}
            sync.check_manifest(root, names)
            asset.write_bytes(b"modified")
            with self.assertRaises(sync.SyncError):
                sync.check_manifest(root, names)

    def test_manifest_rejects_path_traversal(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "SHA256SUMS.txt").write_text("0" * 64 + "  ../other.exe\n")
            with self.assertRaises(sync.SyncError):
                sync.check_manifest(root, {"setup.exe", "SHA256SUMS.txt"})


if __name__ == "__main__":
    unittest.main()
