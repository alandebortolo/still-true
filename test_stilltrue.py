import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from stilltrue import check


def git(repo, *args):
    subprocess.run(["git", "-C", str(repo), *args], check=True, capture_output=True)


class ProbeTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.repo = Path(self.tmp.name) / "repo"
        self.repo.mkdir()
        git(self.repo, "init", "-q")
        git(self.repo, "config", "user.email", "t@example.com")
        git(self.repo, "config", "user.name", "t")
        (self.repo / "config.env").write_text("PORT=3000\n")
        (self.repo / ".stilltrue.json").write_text(
            '{"commands": {"ok": ["%s", "-c", "raise SystemExit(0)"],'
            ' "no": ["%s", "-c", "raise SystemExit(1)"],'
            ' "odd": ["%s", "-c", "raise SystemExit(3)"],'
            ' "gone": ["no-such-binary-xyz"]}}' % ((sys.executable,) * 3)
        )
        git(self.repo, "add", "-A")
        git(self.repo, "commit", "-qm", "init")

    def tearDown(self):
        self.tmp.cleanup()

    def v(self, probe):
        return check(probe, self.repo)

    def test_true_fact_is_used(self):
        r = self.v("contains config.env PORT=3000")
        self.assertEqual((r.verdict, r.retire), ("true", False))

    def test_stale_fact_is_retired_once_the_change_is_committed(self):
        (self.repo / "config.env").write_text("PORT=4000\n")
        r = self.v("contains config.env PORT=3000")
        # false here, but an uncommitted edit must not retire the fact for the whole team
        self.assertEqual((r.verdict, r.retire), ("false", False))
        git(self.repo, "commit", "-qam", "move port")
        r = self.v("contains config.env PORT=3000")
        self.assertEqual((r.verdict, r.retire), ("false", True))
        self.assertEqual(len(r.head), 40)

    def test_lacks_exists_missing(self):
        self.assertEqual(self.v("lacks config.env PORT=9").verdict, "true")
        self.assertEqual(self.v("lacks config.env PORT=3000").verdict, "false")
        self.assertEqual(self.v("exists config.env").verdict, "true")
        self.assertEqual(self.v("missing config.env").verdict, "false")
        self.assertEqual(self.v("exists nope.txt").verdict, "false")
        self.assertEqual(self.v("missing nope.txt").verdict, "true")

    def test_untracked_file_is_invisible(self):
        # a secret that git does not track must not be readable through a shared probe
        (self.repo / ".env").write_text("KEY=abc\n")
        self.assertEqual(self.v("exists .env").verdict, "false")
        self.assertEqual(self.v("contains .env KEY=abc").verdict, "false")
        self.assertEqual(self.v("lacks .env KEY=abc").verdict, "true")

    def test_path_cannot_leave_the_repo(self):
        outside = Path(self.tmp.name) / "secret"
        outside.write_text("KEY=abc\n")
        for probe in ("contains ../secret KEY", f"contains {outside} KEY", "exists ../secret"):
            r = self.v(probe)
            self.assertEqual((r.verdict, r.retire), ("unknown", False), probe)
        os.symlink(outside, self.repo / "link")
        git(self.repo, "add", "link")
        git(self.repo, "commit", "-qm", "link")
        self.assertEqual(self.v("contains link KEY").verdict, "unknown")

    def test_tracked_symlink_cannot_reach_an_untracked_file(self):
        (self.repo / ".env").write_text("KEY=abc\n")
        os.symlink(".env", self.repo / "inside")
        git(self.repo, "add", "inside")
        git(self.repo, "commit", "-qm", "link")
        self.assertEqual(self.v("contains inside KEY=abc").verdict, "unknown")

    def test_memory_cannot_carry_a_command(self):
        for probe in ("run rm -rf /", "sh -c id", "contains", "", 'contains "unclosed'):
            r = self.v(probe)
            self.assertEqual((r.verdict, r.retire), ("unknown", False), probe)

    def test_run_uses_only_names_the_repo_allows(self):
        self.assertEqual(self.v("run ok").verdict, "true")
        r = self.v("run no")
        self.assertEqual((r.verdict, r.retire), ("false", True))
        self.assertEqual(self.v("run odd").verdict, "unknown")
        self.assertEqual(self.v("run gone").verdict, "unknown")
        self.assertEqual(self.v("run absent").verdict, "unknown")

    def test_allow_list_edited_locally_is_not_trusted(self):
        (self.repo / ".stilltrue.json").write_text('{"commands": {"ok": ["false"]}}')
        self.assertEqual(self.v("run ok").verdict, "unknown")


if __name__ == "__main__":
    unittest.main()
