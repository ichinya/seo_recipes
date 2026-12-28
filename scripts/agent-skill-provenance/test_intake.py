import os
import tempfile
import unittest
from unittest.mock import patch
from pathlib import Path
from intake import inventory, assess

class Intake(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root=Path(self.tmp.name)
        (self.root/"SKILL.md").write_text("---\nname: synthetic\ndescription: harmless fixture\n---\nRead a local note only.")
        self.release=dict(revision="a"*40,files=inventory(self.root),signer_trusted=True,publisher_verified=True,
                          dependencies_resolved=True,remote_instructions=False,static_review="APPROVED",advisory_current=True)
    def test_eligible_not_safe_to_execute(self):
        self.assertEqual(assess(self.root,self.release),"ELIGIBLE_FOR_SEPARATE_RUNTIME_REVIEW")
    def test_mutation(self):
        (self.root/"SKILL.md").write_text("different harmless bytes")
        self.assertEqual(assess(self.root,self.release),"QUARANTINE")
    def test_extra_file(self):
        (self.root/"note.txt").write_text("unreviewed")
        self.assertEqual(assess(self.root,self.release),"QUARANTINE")

    def test_incomplete_directory_scan_is_quarantined(self):
        private = self.root / "private"
        private.mkdir()
        (private / "note.txt").write_text("unreviewed")
        scan = os.scandir

        def guarded_scan(path):
            if Path(path) == private:
                raise PermissionError("directory unreadable")
            return scan(path)

        with patch("os.scandir", side_effect=guarded_scan):
            self.assertEqual(assess(self.root, self.release), "QUARANTINE")

    def test_nested_inventory_is_complete(self):
        notes = self.root / "notes"
        notes.mkdir()
        (notes / "note.txt").write_text("reviewed")
        self.release["files"] = inventory(self.root)
        self.assertIn("notes/note.txt", self.release["files"])
        self.assertEqual(assess(self.root, self.release), "ELIGIBLE_FOR_SEPARATE_RUNTIME_REVIEW")

    def test_symlink(self):
        (self.root/"link").symlink_to(self.root/"SKILL.md")
        self.assertEqual(assess(self.root,self.release),"QUARANTINE")
    def test_review_gaps(self):
        for delta in (dict(revision="main"),dict(signer_trusted=False),dict(publisher_verified=None),
                      dict(dependencies_resolved=False),dict(remote_instructions=True),dict(static_review="UNKNOWN"),
                      dict(advisory_current=False)):
            self.assertEqual(assess(self.root,self.release|delta),"REVIEW_REQUIRED")
    def test_missing_manifest(self):
        (self.root/"SKILL.md").unlink()
        self.assertEqual(assess(self.root,self.release),"QUARANTINE")
    def test_bound(self):
        (self.root/"big.txt").write_bytes(b"x"*2000001)
        self.assertEqual(assess(self.root,self.release),"QUARANTINE")

    def test_hardlink(self):
        os.link(self.root/"SKILL.md",self.root/"duplicate.md")
        self.assertEqual(assess(self.root,self.release),"QUARANTINE")
