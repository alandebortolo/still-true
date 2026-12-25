import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from stilltrue import check, install_hook, promote, recall, remember, sweep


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
        self.memories, self.promoted, self.calls = [], [], []

    def __call__(self, name, **a):
        self.calls.append(name)
        if name == "memory_add":
            meta = __import__("json").loads(a["metadata"]) if a.get("metadata") else {}
            self.memories.append({"id": str(len(self.memories)), "memory": a["text"], "metadata": meta,
                                  "agent_id": a["agent_id"]})
            return {"results": [{"id": self.memories[-1]["id"], "event": "ADD"}]}
        live = [m for m in self.memories if m not in self.promoted]
        if name == "memory_search":
            return {"results": [dict(m) for m in live]}
        elif name == "memory_get_all":  # the list has the text under "data" and no metadata
            if a.get("promoted"):
                return {"promoted_memories": [{"id": m["id"], "data": m["memory"]} for m in self.promoted],
                        "total_pages": 1}
            return {"memories": [{"id": m["id"], "data": m["memory"]} for m in live], "total_pages": 1}
        elif name == "memory_get_by_id":
            m = self.memories[int(a["memory_id"])]
            return dict(m) if m in live else {"error": "not_found"}
        elif name == "memory_update":
            if self.memories[int(a["memory_id"])] in self.promoted:
                return {"error": "memory_is_promoted"}  # what Meko Cloud answered on 25 Dec 2026
            self.memories[int(a["memory_id"])]["memory"] = a["text"]
        elif name == "memory_promote":  # leaves the private store and loses its metadata
            self.promoted += [self.memories[int(i)] for i in a["memory_ids"]]
            return {"inserted_ids": a["memory_ids"], "updated_ids": [], "not_found_ids": []}
        elif name == "knowledgebase_search":
            return {"results": [{"chunk_text": m["memory"],
                                 "metadata_filters": {"memory_id": m["id"], "agent_id": m["agent_id"]}}
                                for m in self.promoted]}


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

    def test_refusal_says_when_the_file_is_there_but_git_does_not_track_it(self):
        # Codex hit this in the demo: it wrote smoke.sh, probed it before `git add`, and got a bare "false"
        (self.repo / "smoke.sh").write_text("curl localhost:3000/health\n")
        with self.assertRaisesRegex(ValueError, "git does not track smoke.sh"):
            remember("smoke.sh calls port 3000", "contains smoke.sh localhost:3000", self.repo, **self.as_claude)
        with self.assertRaisesRegex(ValueError, r"^((?!does not track).)*$"):
            remember("Dev server port is 4000", "contains config.env PORT=4000", self.repo, **self.as_claude)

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
        self.assertEqual((again["status"], self.meko.calls), ("retired", ["memory_search", "knowledgebase_search"]))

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

    def test_fact_of_another_repository_is_marked_elsewhere_and_never_retired_there(self):
        remember("Dev server port is 3000", "contains config.env PORT=3000", self.repo, **self.as_claude)
        other = Path(self.tmp.name) / "other"
        other.mkdir()
        git(other, "init", "-q")
        (other / "config.env").write_text("PORT=4000\n")
        git(other, "add", "-A")
        git(other, "-c", "user.email=t@example.com", "-c", "user.name=t", "commit", "-qm", "init")
        (got,) = recall("port", other, **self.as_codex)  # the probe would fail here: it must not run
        self.assertEqual((got["status"], got["text"]), ("elsewhere", "Dev server port is 3000"))
        self.assertEqual(self.meko.memories[0]["memory"], "Dev server port is 3000")
        # a teammate's clone is the same repository
        clone = Path(self.tmp.name) / "clone"
        git(self.tmp.name, "clone", "-q", str(self.repo), str(clone))
        (got,) = recall("port", clone, **self.as_codex)
        self.assertEqual(got["status"], "true")

    def test_sweep_retires_the_stale_facts_of_this_repository_and_nothing_else(self):
        remember("Dev server port is 3000", "contains config.env PORT=3000", self.repo, **self.as_claude)
        remember("There is a config.env", "exists config.env", self.repo, **self.as_claude)
        self.meko("memory_add", text="We prefer tabs", agent_id="codex:t")
        self.meko("memory_add", text="Other repo fact", agent_id="codex:t",
                  metadata='{"still_true": "exists nope", "repo": "another-root-commit"}')
        self.assertEqual(sweep(self.repo, **self.as_codex), [])  # nothing changed yet
        (self.repo / "config.env").write_text("PORT=4000\n")
        git(self.repo, "commit", "-qam", "move port")
        (gone,) = sweep(self.repo, **self.as_codex)
        self.assertIn("Dev server port is 3000", gone["text"])
        texts = [m["memory"] for m in self.meko.memories]
        self.assertTrue(texts[0].startswith("RETIRED at "))
        self.assertEqual(texts[1:], ["There is a config.env", "We prefer tabs", "Other repo fact"])
        self.assertEqual(sweep(self.repo, **self.as_codex), [])  # a tombstone is not swept again

    def test_tombstone_quotes_only_the_hunk_that_removed_the_probed_text(self):
        (self.repo / "config.env").write_text("TOKEN_TTL=60\n" + "x\n" * 9 + "PORT=3000\n")
        git(self.repo, "commit", "-qam", "more settings")
        remember("Dev server port is 3000", "contains config.env PORT=3000", self.repo, **self.as_claude)
        (self.repo / "config.env").write_text("TOKEN_TTL=5\n" + "x\n" * 9 + "PORT=4000\n")
        git(self.repo, "commit", "-qam", "update dev settings")
        (got,) = recall("port", self.repo, **self.as_codex)
        for part in ("update dev settings", "-PORT=3000", "+PORT=4000"):
            self.assertIn(part, got["text"])
        self.assertNotIn("TOKEN_TTL", got["text"])  # another hunk of the same commit stays in the repository

    def test_tombstone_of_a_probe_without_text_names_the_commit_and_quotes_nothing(self):
        remember("Settings live in config.env", "exists config.env", self.repo, **self.as_claude)
        git(self.repo, "mv", "config.env", "settings.env")
        git(self.repo, "commit", "-qm", "rename the settings file")
        (got,) = recall("settings", self.repo, **self.as_codex)
        self.assertIn("rename the settings file", got["text"])
        self.assertNotIn("PORT", got["text"])


class PromoteTest(RepoCase):
    """Meko Cloud, 25 Dec 2026: a promoted memory loses its metadata and cannot be updated or deleted over MCP."""

    def setUp(self):
        super().setUp()
        self.meko = FakeMeko()
        self.as_claude = dict(call=self.meko, conversation_id="c", agent_id="claude_code:t")
        self.as_codex = dict(call=self.meko, conversation_id="c", agent_id="codex:t")

    def move_port(self):
        (self.repo / "config.env").write_text("PORT=4000\n")
        git(self.repo, "commit", "-qam", "move port")

    def test_fact_whose_probe_fails_now_is_not_promoted(self):
        remember("Dev server port is 3000", "contains config.env PORT=3000", self.repo, **self.as_claude)
        self.move_port()
        with self.assertRaises(ValueError) as e:
            promote("0", self.repo, **self.as_claude)
        self.assertIn("not promoted", str(e.exception))
        self.assertNotIn("memory_promote", self.meko.calls)

    def test_memory_without_a_probe_is_not_promoted(self):
        self.meko("memory_add", text="We prefer tabs", agent_id="codex:t")
        with self.assertRaises(ValueError):
            promote("0", self.repo, **self.as_claude)
        self.assertEqual(self.meko.promoted, [])

    def test_promoted_fact_carries_the_probe_in_its_text_and_recall_still_checks_it(self):
        remember("Dev server port is 3000", "contains config.env PORT=3000", self.repo, **self.as_claude)
        promote("0", self.repo, **self.as_claude)
        self.assertRegex(self.meko.promoted[0]["memory"],
                         r"^Dev server port is 3000 \[still-true: contains config\.env PORT=3000 \| repo \w{12}\]$")
        (got,) = recall("port", self.repo, **self.as_codex)
        self.assertEqual((got["status"], got["probe"]), ("true", "contains config.env PORT=3000"))
        (self.repo / "config.env").write_text("PORT=4000\n")  # not committed: false here, nothing written
        (got,) = recall("port", self.repo, **self.as_codex)
        self.assertEqual((got["status"], len(self.meko.memories)), ("false", 1))

    def test_stale_promoted_fact_gets_one_promoted_tombstone(self):
        remember("Dev server port is 3000", "contains config.env PORT=3000", self.repo, **self.as_claude)
        promote("0", self.repo, **self.as_claude)
        self.assertEqual(sweep(self.repo, **self.as_codex), [])
        self.move_port()
        (gone,) = sweep(self.repo, **self.as_codex)
        old, stone = (m["memory"] for m in self.meko.promoted)  # the outdated one cannot be changed, so two rows
        self.assertTrue(old.startswith("Dev server port is 3000"))
        self.assertEqual(stone, gone["text"])
        for part in ("RETIRED at ", "Dev server port is 3000", "-PORT=3000", "+PORT=4000"):
            self.assertIn(part, stone)
        self.assertEqual(sweep(self.repo, **self.as_codex), [])  # corrected once
        got = recall("port", self.repo, **self.as_claude)  # both rows match the search: one answer, the tombstone
        self.assertEqual([(g["status"], g["text"]) for g in got], [("retired", stone)])
        self.assertEqual(len(self.meko.promoted), 2)

    def test_recall_writes_the_tombstone_when_no_sweep_ran(self):
        remember("Dev server port is 3000", "contains config.env PORT=3000", self.repo, **self.as_claude)
        promote("0", self.repo, **self.as_claude)
        self.move_port()
        (got,) = recall("port", self.repo, **self.as_codex)
        self.assertEqual(got["status"], "retired")
        self.assertEqual([m["memory"] for m in self.meko.promoted][1], got["text"])

    def test_another_repository_gets_the_tombstone_in_place_of_the_stale_promoted_fact(self):
        # demo run of 25 Dec 2026: storefront got the outdated promoted row as "elsewhere" next to its tombstone
        remember("Dev server port is 3000", "contains config.env PORT=3000", self.repo, **self.as_claude)
        promote("0", self.repo, **self.as_claude)
        other = Path(self.tmp.name) / "other"
        other.mkdir()
        git(other, "init", "-q")
        git(other, "-c", "user.email=t@example.com", "-c", "user.name=t", "commit", "-qm", "init", "--allow-empty")
        (got,) = recall("port", other, **self.as_codex)
        self.assertEqual(got["status"], "elsewhere")  # still true where it belongs
        self.move_port()
        (gone,) = sweep(self.repo, **self.as_claude)
        (got,) = recall("port", other, **self.as_codex)
        self.assertEqual((got["status"], got["text"]), ("retired", gone["text"]))
        self.assertEqual(len(self.meko.promoted), 2)  # the reader in the other repository wrote nothing

    def test_promoted_fact_of_another_repository_is_left_alone(self):

        self.meko("memory_add", text="Billing port is 8081 [still-true: exists nope | repo 0123456789ab]", agent_id="x")
        self.meko("memory_promote", memory_ids=["0"])
        self.assertEqual(sweep(self.repo, **self.as_codex), [])
        (got,) = recall("port", self.repo, **self.as_codex)
        self.assertEqual((got["status"], len(self.meko.promoted)), ("elsewhere", 1))


class HookTest(RepoCase):

    def test_hook_is_executable_runs_sweep_and_installing_twice_adds_one_line(self):
        hook = Path(install_hook(self.repo))
        install_hook(self.repo)
        self.assertEqual(hook, (self.repo / ".git/hooks/post-commit").resolve())
        self.assertTrue(os.access(hook, os.X_OK))
        lines = hook.read_text().splitlines()
        self.assertEqual(lines[0], "#!/bin/sh")
        self.assertEqual(len(lines), 2)
        self.assertTrue(lines[1].endswith("stilltrue.py sweep"))

    def test_hook_that_was_already_there_is_kept(self):
        hook = self.repo / ".git/hooks/post-commit"
        hook.write_text("#!/bin/sh\necho mine\n")
        install_hook(self.repo)
        self.assertEqual(hook.read_text().splitlines()[:2], ["#!/bin/sh", "echo mine"])
        self.assertIn("stilltrue.py sweep", hook.read_text())

    def test_commit_goes_through_when_the_hook_cannot_reach_memory(self):
        install_hook(self.repo)
        (self.repo / "config.env").write_text("PORT=4000\n")
        env = {k: v for k, v in os.environ.items() if k != "MEKO_API_KEY"}
        done = subprocess.run(["git", "-C", str(self.repo), "commit", "-qam", "move"], env=env, capture_output=True, text=True)
        self.assertEqual(done.returncode, 0)
        self.assertIn("MEKO_API_KEY", done.stderr)  # the hook ran and said why it did nothing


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


class MekoCallTest(unittest.TestCase):
    """meko.call against the two ways Meko Cloud said no on 25 Dec 2026: neither may pass for an answer."""

    def reply(self, text, is_error=False):
        import io
        import json
        from unittest import mock

        import meko
        body = json.dumps({"result": {"content": [{"text": text}], "isError": is_error}})
        patches = (mock.patch.dict(os.environ, MEKO_API_KEY="k"),
                   mock.patch("urllib.request.urlopen", return_value=io.BytesIO(f"data: {body}\n".encode())))
        with patches[0], patches[1]:
            return meko.call("datapack_list")

    def test_answer_comes_back_parsed(self):
        self.assertEqual(self.reply('[{"datapack_id": "d"}]'), [{"datapack_id": "d"}])

    def test_validation_error_as_plain_text_raises(self):
        with self.assertRaisesRegex(RuntimeError, "datapack_list: 1 validation error"):
            self.reply("1 validation error for call[datapack_list]", is_error=True)

    def test_error_object_without_the_error_flag_raises(self):
        with self.assertRaisesRegex(RuntimeError, "conversation_id_required"):
            self.reply('{"error": "conversation_id_required", "detail": "Pass conversation_id"}')


if __name__ == "__main__":
    unittest.main()

