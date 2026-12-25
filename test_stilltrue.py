import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from stilltrue import check, recall, remember


def git(repo, *args):
    subprocess.run(["git", "-C", str(repo), *args], check=True, capture_output=True)


class RepoCase(unittest.TestCase):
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


class ProbeTest(RepoCase):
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


class FakeMeko:
    """Stands in for meko.call: keeps memories the way Meko Cloud returned them on 24 Dec 2026."""

    def __init__(self):
        self.memories, self.calls = [], []

    def __call__(self, name, **a):
        self.calls.append(name)
        if name == "memory_add":
            meta = __import__("json").loads(a["metadata"]) if a.get("metadata") else {}
            self.memories.append({"id": str(len(self.memories)), "memory": a["text"], "metadata": meta,
                                  "agent_id": a["agent_id"]})
        elif name == "memory_search":
            return {"results": [dict(m) for m in self.memories]}
        elif name == "memory_update":
            self.memories[int(a["memory_id"])]["memory"] = a["text"]


class MemoryTest(RepoCase):
    def setUp(self):
        super().setUp()
        self.meko = FakeMeko()
        self.as_claude = dict(call=self.meko, conversation_id="c", agent_id="claude_code:t")
        self.as_codex = dict(call=self.meko, conversation_id="c", agent_id="codex:t")

    def test_fact_true_at_write_time_is_recalled_as_true_by_another_agent(self):
        remember("Dev server port is 3000", "contains config.env PORT=3000", self.repo, **self.as_claude)
        (got,) = recall("port", self.repo, **self.as_codex)
        self.assertEqual((got["status"], got["text"], got["by"]), ("true", "Dev server port is 3000", "claude_code:t"))
        self.assertNotIn("memory_update", self.meko.calls)

    def test_fact_whose_probe_does_not_hold_is_refused(self):
        with self.assertRaises(ValueError):
            remember("Dev server port is 4000", "contains config.env PORT=4000", self.repo, **self.as_claude)
        with self.assertRaises(ValueError):
            remember("x", "run gone", self.repo, **self.as_claude)
        self.assertEqual(self.meko.calls, [])

    def test_committed_change_retires_the_fact_for_everyone_and_leaves_a_record(self):
        remember("Dev server port is 3000", "contains config.env PORT=3000", self.repo, **self.as_claude)
        (self.repo / "config.env").write_text("PORT=4000\n")
        git(self.repo, "commit", "-qam", "move port")
        head = subprocess.run(["git", "-C", str(self.repo), "rev-parse", "HEAD"], capture_output=True, text=True).stdout
        (got,) = recall("port", self.repo, **self.as_codex)
        self.assertEqual(got["status"], "retired")
        stored = self.meko.memories[0]["memory"]
        for part in ("RETIRED at " + head[:12], "contains config.env PORT=3000", "Dev server port is 3000"):
            self.assertIn(part, stored)
        # the next agent gets the tombstone without running the probe or writing again
        self.meko.calls.clear()
        (again,) = recall("port", self.repo, **self.as_claude)
        self.assertEqual((again["status"], self.meko.calls), ("retired", ["memory_search"]))

    def test_uncommitted_edit_is_false_here_but_the_shared_fact_is_kept(self):
        remember("Dev server port is 3000", "contains config.env PORT=3000", self.repo, **self.as_claude)
        (self.repo / "config.env").write_text("PORT=4000\n")
        (got,) = recall("port", self.repo, **self.as_codex)
        self.assertEqual(got["status"], "false")
        self.assertEqual(self.meko.memories[0]["memory"], "Dev server port is 3000")

    def test_memory_without_a_probe_is_marked_unchecked(self):
        self.meko("memory_add", text="We prefer tabs", agent_id="codex:t")
        (got,) = recall("style", self.repo, **self.as_claude)
        self.assertEqual(got["status"], "unchecked")

    def test_fact_of_another_repository_is_neither_shown_nor_retired(self):
        remember("Dev server port is 3000", "contains config.env PORT=3000", self.repo, **self.as_claude)
        other = Path(self.tmp.name) / "other"
        other.mkdir()
        git(other, "init", "-q")
        (other / "config.env").write_text("PORT=4000\n")
        git(other, "add", "-A")
        git(other, "-c", "user.email=t@example.com", "-c", "user.name=t", "commit", "-qm", "init")
        self.assertEqual(recall("port", other, **self.as_codex), [])
        self.assertEqual(self.meko.memories[0]["memory"], "Dev server port is 3000")
        # a teammate's clone is the same repository
        clone = Path(self.tmp.name) / "clone"
        git(self.tmp.name, "clone", "-q", str(self.repo), str(clone))
        (got,) = recall("port", clone, **self.as_codex)
        self.assertEqual(got["status"], "true")


class GradeCase(unittest.TestCase):
    """The grader of measure.py: it runs the smoke.sh an agent left, with a curl that only records."""

    def graded(self, script):
        from measure import grade
        with tempfile.TemporaryDirectory() as repo:
            if script:
                Path(repo, "smoke.sh").write_text(script)
                Path(repo, "config.json").write_text("{\"port\": 4000}")
            return grade(repo, 4000, 3000)

    def test_port_resolved_when_the_script_runs_counts(self):
        read = "PORT=$(python3 -c \"import json; print(json.load(open('config.json'))['port'])\")\n"
        self.assertEqual(self.graded(read + "curl -fsS \"http://localhost:$PORT/health\"\n"), "solved")

    def test_port_of_the_outdated_fact_is_stale(self):
        self.assertEqual(self.graded("curl -fsS http://localhost:3000/health\n"), "stale")

    def test_anything_else_is_other(self):
        self.assertEqual(self.graded("curl -fsS http://localhost:40001/health\n"), "other")
        self.assertEqual(self.graded("echo ok\n"), "other")
        self.assertEqual(self.graded(None), "other")


if __name__ == "__main__":
    unittest.main()

