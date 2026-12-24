"""The repository snapshots: gh clones what its login may read, and a
public repository is read without gh too, or with gh signed out."""
import json
import os
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

from inbox_support import HomeCase, inbox, write_program

FAKE_GH = r'''
"""A gh that is installed but signed out, as `gh repo clone` then fails."""
import json
import os
import sys

with open(os.environ["FAKE_GH_LOG"], "a", encoding="utf-8") as f:
    f.write(json.dumps(sys.argv[1:]) + "\n")
print("To get started with GitHub CLI, please run:  gh auth login", file=sys.stderr)
sys.exit(4)
'''


class Snapshots(HomeCase):
    def setUp(self):
        super().setUp()
        self.sha = self.local_github("octo-org/api")
        self.gh_log = self.tmp / "gh.jsonl"
        os.environ["FAKE_GH_LOG"] = str(self.gh_log)

    def signed_out_gh(self):
        script = self.tmp / "fake_gh.py"
        script.write_text(FAKE_GH.lstrip(), encoding="utf-8")
        return write_program(self.tmp / "gh-bin", "gh", script)

    def snapshot(self, gh, name="octo-org/api"):
        os.environ["UNIO_INBOX_GH"] = str(gh)
        cfg = inbox.Config(dict(os.environ), "org_test")
        state = inbox.State(cfg)
        state.ensure()
        record = {}
        return inbox.Snapshots(cfg, state).ensure(name, record), record, state

    def logged(self, state):
        return [json.loads(line) for line in state.log_file.read_text(encoding="utf-8").splitlines()] \
            if state.log_file.exists() else []

    def test_a_public_repository_without_gh(self):
        snap, record, state = self.snapshot(self.tmp / "no-gh")
        self.assertIsNotNone(snap, self.logged(state))
        self.assertEqual((snap["repo"], snap["branch"], snap["commit"]), ("octo-org/api", "main", self.sha))
        self.assertEqual(record["sha"], self.sha)
        self.assertTrue((Path(snap["path"]) / "README.md").is_file())
        self.assertEqual(self.logged(state), [])

    def test_a_public_repository_with_gh_signed_out(self):
        gh = self.signed_out_gh()
        snap, _, state = self.snapshot(gh)
        self.assertIsNotNone(snap, self.logged(state))
        self.assertEqual(snap["commit"], self.sha)
        calls = [json.loads(line) for line in self.gh_log.read_text(encoding="utf-8").splitlines()]
        self.assertEqual(calls[0][:3], ["repo", "clone", "octo-org/api"])

    def test_neither_way_says_both(self):
        snap, record, state = self.snapshot(self.signed_out_gh(), "octo-org/missing")
        self.assertIsNone(snap)
        unavailable = [e for e in self.logged(state) if e["event"] == "repo_unavailable"]
        self.assertEqual(len(unavailable), 1)
        self.assertIn("gh repo clone: exit 4", unavailable[0]["error"])
        self.assertIn("git clone: exit", unavailable[0]["error"])
        self.assertIn("lastError", record)
        self.assertEqual([p.name for p in state.repos_dir.iterdir()], [])

    def test_the_credential_helper_is_gh_only_when_gh_is_there(self):
        cfg = inbox.Config(dict(os.environ, UNIO_INBOX_GH=str(self.tmp / "no-gh")), "org_test")
        self.assertEqual(inbox.Snapshots(cfg, inbox.State(cfg))._network(),
                         ["-c", "credential.https://github.com.helper="])
        cfg = inbox.Config(dict(os.environ, UNIO_INBOX_GH=str(self.signed_out_gh())), "org_test")
        network = inbox.Snapshots(cfg, inbox.State(cfg))._network()
        self.assertEqual(network[:2], ["-c", "credential.https://github.com.helper="])
        self.assertTrue(network[3].endswith(" auth git-credential"))

    def snapshots(self):
        """(a Snapshots, its copy of octo-org/api already cloned)."""
        os.environ["UNIO_INBOX_GH"] = str(self.tmp / "no-gh")
        cfg = inbox.Config(dict(os.environ), "org_test")
        state = inbox.State(cfg)
        state.ensure()
        snapshots = inbox.Snapshots(cfg, state)
        return snapshots, Path(snapshots.ensure("octo-org/api", {})["path"])

    @staticmethod
    def age(path, minutes=11):
        """The copy as if last refreshed that long ago."""
        old = time.time() - minutes * 60
        os.utime(path / ".git" / "unio-inbox-refreshed", (old, old))

    def refresh(self, snapshots, h=None, limit=30, **kwargs):
        return snapshots.refresh(["octo-org/api"], {} if h is None else h, limit, 60, **kwargs)

    def test_a_due_copy_moves_to_the_new_commit(self):
        snapshots, path = self.snapshots()
        new = self.push("octo-org/api", "notes.md", "second\n")
        snap, = self.refresh(snapshots)
        self.assertEqual(snap["commit"], self.sha, "a fresh copy is not asked again")
        self.age(path)
        h = {}
        snap, = self.refresh(snapshots, h)
        self.assertEqual((snap["commit"], snap.get("stale")), (new, None))
        self.assertEqual((path / "notes.md").read_text(encoding="utf-8"), "second\n")
        self.assertEqual(h["repos"]["octo-org/api"]["sha"], new)

    def test_a_refresh_past_its_limit_leaves_the_copy_as_it_was(self):
        snapshots, path = self.snapshots()
        self.push("octo-org/api", "notes.md", "second\n")
        self.age(path)
        snapshots.cfg.git = str(self.slow_git())
        began, h = time.monotonic(), {}
        snap, = self.refresh(snapshots, h, limit=1)
        # The fake fetch sleeps a minute: it was stopped, and has ended.
        self.assertLess(time.monotonic() - began, 30)
        self.assertEqual((snap["commit"], snap["stale"]), (self.sha, True))
        self.assertIsNotNone(snap["refreshedAt"])
        self.assertFalse((path / "notes.md").exists())
        self.assertIn("the time for it was up", h["repos"]["octo-org/api"]["lastError"])
        self.assertEqual(snapshots.unfinished, [])

    def test_a_cancelled_refresh_ends_at_once(self):
        snapshots, path = self.snapshots()
        self.age(path)
        snapshots.cfg.git = str(self.slow_git())
        cancel, began = threading.Event(), time.monotonic()
        snap, = self.refresh(snapshots, limit=50, cancel=cancel, on_wait=cancel.set)
        self.assertLess(time.monotonic() - began, 30)
        self.assertTrue(snap["stale"])

    def test_a_first_clone_past_its_limit_is_unfinished(self):
        os.environ["UNIO_INBOX_GH"] = str(self.tmp / "no-gh")
        cfg = inbox.Config(dict(os.environ), "org_test")
        cfg.git = str(self.slow_git())
        state = inbox.State(cfg)
        state.ensure()
        snapshots = inbox.Snapshots(cfg, state)
        self.assertEqual(snapshots.refresh(["octo-org/api"], {}, 1, 1), [])
        self.assertEqual(snapshots.unfinished, ["octo-org/api"])
        self.assertEqual([p.name for p in state.repos_dir.iterdir()], [])

    def test_a_checkout_that_broke_off_never_reaches_a_session(self):
        snapshots, path = self.snapshots()
        self.push("octo-org/api", "README.md", "second\n")
        self.age(path)
        real = snapshots._git

        def breaks(copy, *args, **kwargs):
            if "checkout" in args and "origin/HEAD" in args:
                (copy / "README.md").write_text("half\n", encoding="utf-8")
                raise inbox.SnapshotError("git checkout: exit 1")
            return real(copy, *args, **kwargs)

        with mock.patch.object(snapshots, "_git", breaks):
            snap, = self.refresh(snapshots)
        self.assertEqual((snap["commit"], snap["stale"]), (self.sha, True))
        self.assertEqual((path / "README.md").read_text(encoding="utf-8"), "api\n")

    def killed_in_checkout(self):
        """(a Snapshots, its copy as a runner killed during a checkout leaves
        it: files of two commits, under a stamp still fresh)."""
        snapshots, path = self.snapshots()
        (path / "README.md").write_text("half\n", encoding="utf-8")
        (path / "only-in-the-new-one.md").write_text("new\n", encoding="utf-8")
        (path / ".git" / "unio-inbox-checkout").touch()
        self.age(path, 8)
        return snapshots, path

    def test_a_fresh_copy_a_kill_left_half_way_is_refreshed_first(self):
        snapshots, path = self.killed_in_checkout()
        new = self.push("octo-org/api", "notes.md", "second\n")
        snap, = self.refresh(snapshots)
        self.assertEqual((snap["commit"], snap.get("stale")), (new, None))
        self.assertEqual((path / "README.md").read_text(encoding="utf-8"), "api\n")
        self.assertFalse((path / ".git" / "unio-inbox-checkout").exists())

    def test_a_fresh_copy_a_kill_left_half_way_is_restored_without_the_network(self):
        snapshots, path = self.killed_in_checkout()
        snapshots.cfg.git = str(self.slow_git())
        snap, = self.refresh(snapshots, limit=1)
        self.assertEqual((snap["commit"], snap["stale"]), (self.sha, True))
        self.assertIsNotNone(snap["refreshedAt"])
        self.assertEqual((path / "README.md").read_text(encoding="utf-8"), "api\n")
        self.assertFalse((path / "only-in-the-new-one.md").exists())

    def test_a_copy_a_kill_left_half_way_is_overdue(self):
        self.profile(repos={"ABC": ["octo-org/api"]})
        snapshots, path = self.killed_in_checkout()
        self.age(path, 0)
        self.assertEqual(snapshots.overdue(), ["octo-org/api"])

    def test_what_a_stopped_git_left_goes_with_the_next_refresh(self):
        snapshots, path = self.snapshots()
        new = self.push("octo-org/api", "notes.md", "second\n")
        self.age(path)
        lock, pack = path / ".git" / "index.lock", path / ".git" / "objects" / "pack" / "tmp_pack_a1b2c3"
        old = time.time() - 2 * inbox.STALE_LEFTOVER
        for left in (lock, pack):
            left.touch()
            os.utime(left, (old, old))
        pack.chmod(0o444)
        snap, = self.refresh(snapshots)
        self.assertEqual((snap["commit"], snap.get("stale")), (new, None))
        self.assertFalse(pack.exists())

    def test_the_most_overdue_copies_come_first(self):
        snapshots, path = self.snapshots()
        self.profile(repos={"ABC": ["octo-org/api", "octo-org/web", "octo-org/new"]})
        web = snapshots.path("octo-org/web")
        (web / ".git").mkdir(parents=True)
        (web / ".git" / "unio-inbox-refreshed").touch()
        self.assertEqual(snapshots.overdue(), [])
        self.age(path, 8)
        self.age(web, 20)
        # octo-org/new has no copy yet: only an answer clones.
        self.assertEqual(snapshots.overdue(), ["octo-org/web", "octo-org/api"])
        snapshots.tried["octo-org/web"] = time.time()
        self.assertEqual(snapshots.overdue(), ["octo-org/api"])


if __name__ == "__main__":
    unittest.main()
