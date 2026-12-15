from __future__ import annotations

import io
import tarfile
import tempfile
import unittest
from pathlib import Path

from scripts.create_timescale_backup import add_media_entry
from scripts.restore_media_archive import restore_media_archive


class MediaArchiveRestoreTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="witness-world-restore-media-")
        self.root = Path(self.temp.name)
        self.archive = self.root / "media.tar.gz"
        self.target = self.root / "restored" / "media"

    def tearDown(self):
        self.temp.cleanup()

    def write_archive(self, entries):
        with tarfile.open(self.archive, "w:gz") as archive:
            root = tarfile.TarInfo("data/media/")
            root.type = tarfile.DIRTYPE
            archive.addfile(root)
            for name, body, kind in entries:
                member = tarfile.TarInfo(name)
                if kind == "file":
                    member.size = len(body)
                    archive.addfile(member, io.BytesIO(body))
                elif kind == "symlink":
                    member.type = tarfile.SYMTYPE
                    member.linkname = body.decode("utf-8")
                    archive.addfile(member)

    def test_restores_only_valid_media_and_reports_bytes(self):
        key = "media-" + "a" * 32 + ".png"
        body = b"\x89PNG\r\n\x1a\nverified"
        self.write_archive([(f"data/media/{key}", body, "file")])

        count, total_bytes = restore_media_archive(self.archive, self.target)

        self.assertEqual((count, total_bytes), (1, len(body)))
        self.assertEqual((self.target / key).read_bytes(), body)

    def test_backup_archive_entry_round_trips_through_safe_restore(self):
        key = "media-" + "c" * 32 + ".png"
        body = b"\x89PNG\r\n\x1a\nbackup-roundtrip"
        source = self.root / key
        source.write_bytes(body)
        with tarfile.open(self.archive, "w:gz") as archive:
            root = tarfile.TarInfo("data/media/")
            root.type = tarfile.DIRTYPE
            archive.addfile(root)
            add_media_entry(archive, source, key, len(body))

        count, total_bytes = restore_media_archive(self.archive, self.target)

        self.assertEqual((count, total_bytes), (1, len(body)))
        self.assertEqual((self.target / key).read_bytes(), body)

    def test_rejects_path_traversal_and_removes_partial_restore(self):
        key = "media-" + "b" * 32 + ".png"
        body = b"\x89PNG\r\n\x1a\nverified"
        self.write_archive([
            (f"data/media/{key}", body, "file"),
            ("data/media/../../escape.txt", b"escape", "file"),
        ])

        with self.assertRaises(ValueError):
            restore_media_archive(self.archive, self.target)

        self.assertFalse(self.target.exists())
        self.assertFalse((self.root / "escape.txt").exists())

    def test_rejects_symlinks(self):
        self.write_archive([("data/media/link", b"outside", "symlink")])

        with self.assertRaises(ValueError):
            restore_media_archive(self.archive, self.target)

        self.assertFalse(self.target.exists())

    def test_does_not_overwrite_existing_restore_directory(self):
        self.target.mkdir(parents=True)
        marker = self.target / "keep.txt"
        marker.write_text("preserve", encoding="utf-8")
        self.write_archive([])

        with self.assertRaises(FileExistsError):
            restore_media_archive(self.archive, self.target)

        self.assertEqual(marker.read_text(encoding="utf-8"), "preserve")


if __name__ == "__main__":
    unittest.main()
