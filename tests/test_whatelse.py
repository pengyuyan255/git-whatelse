"""Run with python -m unittest discover -s tests -v."""
import json
import os
from pathlib import Path
import shutil
import stat
import subprocess
import tempfile
import unittest

import whatelse as w


def opts(*args):
    return w.options(list(args))


class ModelTests(unittest.TestCase):
    def test_one_hit_does_not_trigger(self):
        index = w.Index()
        index.learn(w.Change("c", ("a", "b")))
        self.assertFalse(index.predict({"a"}, opts()))

    def test_lopsided_pairs_are_directional(self):
        index = w.Index()
        for i in range(20):
            index.learn(w.Change(str(i), ("a", "b") if i < 3 else ("a",)))
        self.assertFalse(index.predict({"a"}, opts()))
        self.assertEqual(index.predict({"b"}, opts())[0]["share"], 1)

    def test_only_strongest_source_survives(self):
        index = w.Index()
        for i in range(5):
            paths = ("a", "b", "c") if i < 4 else ("a",)
            index.learn(w.Change(str(i), paths))
        picks = index.predict({"a", "b"}, opts())
        self.assertEqual([r["source"] for r in picks], ["b"])
        self.assertEqual(picks[0]["evidence"], ["3", "2", "1"])

    def test_large_edits_and_stale_paths(self):
        index = w.Index()
        for i in range(4):
            index.learn(w.Change(str(i), ("a", "b")))
        index.learn(w.Change("wide", ("a", "b") + tuple(map(str, range(25))), deleted=("b",)))
        self.assertEqual(index.used, 4)
        self.assertFalse(index.predict({"a"}, opts()))
        self.assertFalse(index.predict({"a"}, opts(), {"a"}))
        self.assertEqual(index.predict({"a"}, opts(), {"a", "b"})[0]["together"], 4)

    def test_parser_preserves_delimiters_and_empty_commits(self):
        raw = b"\0one\0\nM\0\nfile\t\0D\0abc\xff\0\0two\0\0three\0\nA\0last\0"
        rows = list(w.parse_log(raw))
        self.assertEqual(rows[0].modified, ("\nfile\t",))
        self.assertEqual(rows[0].deleted, ("abc\udcff",))
        self.assertEqual(rows[1].paths, ())
        self.assertEqual(rows[2].paths, ("last",))

    def test_path_controls_do_not_escape_terminal_or_markdown(self):
        value = "x\n\033[31m" + chr(96) * 3 + "y"
        self.assertNotIn("\033", w.printable(value))
        self.assertNotIn("\n", w.quote(value, True))
        self.assertTrue(w.quote(value, True).startswith(chr(96) * 4 + " "))

    def test_backtest_respects_time_and_counts_silence(self):
        data = [w.Change(str(i), ("a", "b"), ("a", "b")) for i in range(4)]
        args = opts("--backtest", "2", "--format", "json", "--examples")
        r = w.backtest(data, args)
        self.assertEqual((r["cases"], r["answered"], r["hits"]), (4, 2, 2))
        self.assertEqual([e["rank"] for e in r["examples"]], [None, None, 1, 1])
        self.assertEqual(r["examples"][2]["suggestions"][0]["evidence"], ["2", "1", "0"])

    def test_no_cases_is_explicit(self):
        rows = [w.Change("a", ("file",))] * 2
        r = w.backtest(rows, opts("--backtest", "1"))
        self.assertEqual(r["cases"], 0)
        self.assertIn("n/a", w.render(r, "text"))
        with self.assertRaises(w.UsageError):
            w.backtest(rows, opts("--backtest", "2"))

    def test_demo_does_not_require_a_checkout(self):
        result = w.check(opts("--demo", "-C", "does-not-exist"))
        self.assertEqual(json.loads(w.render(result, "json"))["suggestions"][0]["together"], 7)
        self.assertIn("- [ ] Review", w.render(result, "markdown"))


def unlock_and_retry(func, path, error):
    # Windows may mark loose Git objects read-only.
    os.chmod(path, stat.S_IWRITE)
    func(path)


class RepositoryTests(unittest.TestCase):
    def git(self, *args):
        return subprocess.check_output(["git", "-C", str(self.root), *args],
                                       stderr=subprocess.STDOUT).strip()

    def setUp(self):
        self.root = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.root, onerror=unlock_and_retry)
        self.git("init", "--quiet", "-b", "main")
        self.git("config", "user.name", "Test")
        self.git("config", "user.email", "test@example.invalid")
        self.git("config", "commit.gpgSign", "false")
        self.git("config", "core.hooksPath", ".no-hooks")
        self.git("config", "core.autocrlf", "false")
        self.a = "src/a file.py"
        self.b = "tests/文件.py"
        for name in (self.a, self.b):
            (self.root / name).parent.mkdir(exist_ok=True)
        for i in range(4):
            for name in (self.a, self.b):
                self.write(name, str(i))
            self.git("add", "-A")
            self.git("commit", "-qm", "example")

    def write(self, path, text="new"):
        (self.root / path).write_text(text, encoding="utf8")

    def check(self, *args):
        return w.check(opts("-C", str(self.root), *args))

    def test_root_excluded_no_worktree_writes(self):
        self.assertEqual(self.check()["changed"], [])
        self.write(self.a)
        prior = self.git("status", "--porcelain")
        r = self.check()
        self.assertEqual(r["used"], 3)
        self.assertEqual(r["suggestions"][0]["path"], self.b)
        self.assertEqual(prior, self.git("status", "--porcelain"))

    def test_subdirectory_uses_root_paths(self):
        self.write(self.a)
        r = w.check(opts("-C", str(self.root / "tests")))
        self.assertEqual(r["changed"], [self.a])
        self.assertEqual(r["suggestions"][0]["path"], self.b)

    def test_staged_marks_unstaged_partner_and_excludes_staged_partner(self):
        self.write(self.a)
        self.git("add", "--", self.a)
        self.write(self.b)
        self.assertTrue(self.check("--staged")["suggestions"][0]["unstaged"])
        self.assertEqual(self.check()["suggestions"], [])
        self.git("add", "-A")
        self.assertFalse(self.check("--staged")["suggestions"])

    def test_branch_training_ends_at_merge_base(self):
        base = self.git("rev-parse", "HEAD").decode()
        self.git("checkout", "-qb", "feature")
        self.write(self.a)
        self.git("commit", "-qam", "change one")
        self.write(self.b)
        r = self.check("--base", "main")
        self.assertEqual(r["tip"], base)
        self.assertEqual(r["changed"], [self.a])
        self.assertEqual(r["suggestions"][0]["source_changes"], 3)

    def test_explicit_files_and_deleted_targets(self):
        self.assertTrue(self.check("--files", self.a)["suggestions"])
        self.git("rm", "--", self.b)
        self.git("commit", "-qm", "delete")
        self.assertFalse(self.check("--files", self.a)["suggestions"])

    def test_empty_commit_does_not_desync_history(self):
        self.git("commit", "--allow-empty", "-qm", "empty")
        r = self.check("--files", self.a)
        self.assertEqual((r["skipped"], r["used"]), (1, 3))

    def test_merge_counted_once(self):
        self.git("checkout", "-qb", "feature")
        self.write(self.a)
        self.git("commit", "-qam", "branch")
        self.git("checkout", "-q", "main")
        self.git("merge", "--no-ff", "-qm", "merge", "feature")
        rows = w.history(str(self.root), "HEAD", 10)
        self.assertEqual(len(rows), 4)
        self.assertEqual(rows[-1].modified, (self.a,))

    def test_git_option_not_accepted_as_revision(self):
        with self.assertRaises(w.UsageError):
            self.check("--base=--help")


if __name__ == "__main__":
    unittest.main()
