import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "py"))
import wardrobe


class BackupFolderSizeTests(unittest.TestCase):
    def test_sums_files_recursively(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "first.bin").write_bytes(b"abc")
            nested = root / "nested"
            nested.mkdir()
            (nested / "second.bin").write_bytes(b"12345")

            self.assertEqual(wardrobe.backup_folder_size(root), 8)

    def test_missing_folder_has_zero_size(self):
        with tempfile.TemporaryDirectory() as tmp:
            self.assertEqual(wardrobe.backup_folder_size(Path(tmp) / "missing"), 0)

    def test_non_directory_path_raises(self):
        with tempfile.TemporaryDirectory() as tmp:
            file_path = Path(tmp) / "backup"
            file_path.write_text("not a folder", encoding="utf-8")

            with self.assertRaises(NotADirectoryError):
                wardrobe.backup_folder_size(file_path)


if __name__ == "__main__":
    unittest.main()
