"""How soon an answer starts: the claim before the copies' refresh, a refresh
that never holds it long, and the work nobody waits for giving way to it."""
import json
import os
import time
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

from inbox_support import FakeUnio, HomeCase, inbox, write_fake_claude, write_program
from test_inbox_e2e import mention

TASK = "0b6c2f4e-8d1a-4c3b-9e7f-1a2b3c4d5e6f"
PROJECT = "7c1d3e5f-2a4b-4c6d-8e9f-0a1b2c3d4e5f"

# Reviews and needs checks, which answer nobody; anything else is the ordinary fake claude.
IDLE_CLAUDE = r'''
"""FAKE_IDLE_MODE: "" reads and then works for a minute, "write" posts the
project's update first and ends a moment later, "quick" ends at once."""
import json
import os
import runpy
import sys
import time

args = sys.argv[1:]
protocol = args[args.index("--append-system-prompt-file") + 1] if "--append-system-prompt-file" in args else ""
if os.path.basename(protocol) not in ("reviewer.md", "needs.md"):
    runpy.run_path(os.path.join(os.path.dirname(os.path.abspath(__file__)), "fake_claude.py"), run_name="__main__")
    sys.exit(0)
sys.stdin.read()
review = os.path.basename(protocol) == "reviewer.md"
tools = args[args.index("--allowedTools") + 1].split(",")


def emit(event):
    print(json.dumps(event), flush=True)


def use(n, name):
    emit({"type": "assistant", "message": {"content": [{"type": "tool_use", "id": n, "name": name, "input": {}}]}})


def answered(n):
    emit({"type": "user", "message": {"content": [{"type": "tool_result", "tool_use_id": n, "content": "{}"}]}})


emit({"type": "system", "subtype": "init", "tools": tools, "mcp_servers": [{"name": "unio", "status": "connected"}]})
mode = os.environ.get("FAKE_IDLE_MODE") or ""
if mode == "write":
    use("w1", "mcp__unio__post_project_update")
with open(os.environ["FAKE_IDLE_LOG"], "a", encoding="utf-8") as f:
    f.write("started\n")
if mode == "write":
    time.sleep(2)
    answered("w1")
elif mode != "quick":
    time.sleep(60)
last = {"outcome": "posted" if mode == "write" else "silent", "reason": "x"} if review else {"outcome": "checked", "done": []}
emit({"type": "result", "subtype": "success", "is_error": False, "num_turns": 2, "total_cost_usd": 0.01,
      "result": json.dumps(last)})
'''


class WaitingUnio(FakeUnio):
    """FakeUnio where a request arrives once `arrives()` says so, with one task
    waiting on a person and the project reviews' route."""

    def __init__(self):
        super().__init__()
        self.arrives = lambda path: False
        self.arrived = False

    def route(self, request):
        path = request["path"]
        if not self.arrived and self.arrives(path):
            self.arrived = True
            self.items = [mention()]
        if request["method"] == "GET":
            if path == "/v1/users/members":
                return 200, {"data": [{"id": "p1", "name": "Ana Test", "kind": "human"}]}
            if path == "/v1/agents/tasks/search":
                return 200, {"data": [{"id": TASK, "updatedAt": "2026-11-20T10:00:00.000Z"}]}
            if path == f"/v1/tasks/{TASK}":
                return 200, {"data": {
                    "id": TASK, "name": "Export", "updatedAt": "2026-11-20T10:00:00.000Z", "taskNumber": 7,
                    "description": "## Needs Ana\n\n- [ ] Decide the file name. Done when: it is in a comment.\n",
                    "status": "In progress", "statusCategory": "started", "team": {"identifier": "ABC"},
                    "labels": [{"id": "l1", "name": "Needs action"}]}}
            if path == f"/v1/tasks/{TASK}/comments":
                return 200, {"data": []}
            if path == "/v1/agents/projects/review":
                return 200, {"data": [], "enabled": True}
        return super().route(request)


class Waiting(HomeCase):
    def setUp(self):
        super().setUp()
        self.fake = WaitingUnio().__enter__()
        self.addCleanup(self.fake.__exit__)
        self.addCleanup(inbox.stopping.clear)
        bin_dir = self.tmp / "bin"
        write_fake_claude(bin_dir)
        (bin_dir / "idle_claude.py").write_text(IDLE_CLAUDE.lstrip(), encoding="utf-8")
        write_program(bin_dir, "claude", bin_dir / "idle_claude.py")
        self.idle_log = self.tmp / "idle.txt"
        self.claude_log = self.tmp / "claude.jsonl"
        os.environ.update(UNIO_API_URL=self.fake.url, FAKE_CLAUDE_LOG=str(self.claude_log),
                          FAKE_IDLE_LOG=str(self.idle_log), UNIO_INBOX_GH=str(self.tmp / "no-gh"),
                          PATH=str(bin_dir) + os.pathsep + os.environ.get("PATH", ""))
        os.environ.pop("UNIO_INBOX_CLAUDE", None)
        self.profile("org_test", FakeUnio.RUNNER, {"ABC": []})
        self.state = Path(inbox.profile_dirs("org_test")[1])
        for patcher in (mock.patch.object(inbox, "desk_memory", return_value=None),
                        mock.patch.object(inbox, "in_window", return_value=True),
                        mock.patch.object(inbox, "WAITING_CHECK", 0)):
            patcher.start()
            self.addCleanup(patcher.stop)

    def runner(self, **env):
        os.environ.update(env)
        runner = inbox.Runner(inbox.Config(os.environ, "org_test"))
        # Its thread would go on beating for the rest of the suite.
        self.addCleanup(runner.presence.close, False)
        return runner

    def log(self, event):
        lines = (self.state / "log.jsonl").read_text(encoding="utf-8").splitlines()
        return [e for e in map(json.loads, lines) if e["event"] == event]

    def idle_sessions(self):
        return self.idle_log.read_text(encoding="utf-8").count("started") if self.idle_log.exists() else 0

    def sessions(self):
        return [json.loads(line) for line in self.claude_log.read_text(encoding="utf-8").splitlines()] \
            if self.claude_log.exists() else []


class Refresh(Waiting):
    def setUp(self):
        super().setUp()
        self.sha = self.local_github("octo-org/api")
        self.profile("org_test", repos={"ABC": ["octo-org/api"]})

    def cloned(self, runner, minutes=11):
        runner.state.ensure()
        path = Path(runner.snapshots.ensure("octo-org/api", {})["path"])
        old = time.time() - minutes * 60
        os.utime(path / ".git" / "unio-inbox-refreshed", (old, old))
        return path

    def test_the_request_is_taken_before_any_git_call(self):
        self.fake.items = [mention()]
        runner, seen = self.runner(), []
        real = inbox.Snapshots._run

        def watched(*args, **kwargs):
            seen.append((len(self.fake.seen("POST", "/v1/agents/inbox/claim")),
                         len(self.fake.seen("PUT", "/v1/agents/reactions")), runner.presence.want["state"]))
            return real(*args, **kwargs)

        with mock.patch.object(inbox.Snapshots, "_run", staticmethod(watched)):
            runner.locked_poll()
        self.assertTrue(seen)
        self.assertEqual(set(seen), {(1, 1, "working")})
        self.assertEqual(len(self.fake.seen("POST", "/v1/agents/inbox/complete")), 1)

    def test_a_slow_refresh_does_not_hold_the_session(self):
        runner = self.runner()
        self.cloned(runner)
        self.fake.items = [mention()]
        runner.cfg.git = str(self.slow_git())
        began = time.monotonic()
        with mock.patch.object(inbox, "REFRESH_LIMIT", 1):
            runner.locked_poll()
        self.assertLess(time.monotonic() - began, 45)
        session, = self.sessions()
        self.assertIn(f"- octo-org/api, main at {self.sha} (stale since ", session["prompt"])
        self.assertEqual(self.log("item")[0]["result"], "completed")

    def test_a_stop_during_the_refresh_gives_the_request_back(self):
        self.fake.items = [mention()]
        runner = self.runner()

        def stop(*args, **kwargs):
            inbox.stopping.set()
            return []

        with mock.patch.object(runner.snapshots, "refresh", stop):
            runner.locked_poll()
        release, = self.fake.seen("POST", "/v1/agents/inbox/release")
        self.assertEqual(release["body"]["claimId"], "claim-0001-fake")
        self.assertEqual(self.log("item")[0]["reason"], "interrupted")
        self.assertEqual(self.sessions(), [])

    def test_a_first_clone_too_long_for_the_claim_goes_on_without_it(self):
        self.fake.items = [mention()]
        runner = self.runner()
        real, limits = runner.snapshots.refresh, []

        def refresh(names, h, limit, clone_limit, **kwargs):
            limits.append(clone_limit)
            return real(names, h, limit, 0 if len(limits) == 1 else clone_limit, **kwargs)

        with mock.patch.object(runner.snapshots, "refresh", refresh):
            runner.locked_poll()
        self.assertEqual(self.fake.seen("POST", "/v1/agents/inbox/release")[0]["body"]["reason"], "repo_unavailable")
        self.assertEqual(self.sessions(), [])
        # What the claim leaves beside a session, then its full time once there is no claim.
        self.assertEqual(limits, [210, inbox.CLONE_LIMIT])
        runner.locked_poll()
        self.assertIn(f"- octo-org/api, main at {self.sha}: ", self.sessions()[0]["prompt"])

    def test_a_clone_that_never_ends_is_waited_for_once(self):
        self.fake.items = [mention()]
        runner = self.runner()
        real = runner.snapshots.refresh
        with mock.patch.object(runner.snapshots, "refresh",
                               lambda names, h, limit, clone_limit, **kwargs: real(names, h, limit, 0, **kwargs)):
            runner.locked_poll()
            self.assertEqual(self.sessions(), [])
            runner.locked_poll()
        self.assertIn("Repositories: none for this team", self.sessions()[0]["prompt"])
        self.assertEqual(self.log("item")[-1]["result"], "completed")
        # An hour later it gets its full time again.
        runner.snapshots.unfinished = ["octo-org/api"]
        self.assertEqual(runner.clones_left(), [])
        runner.unclonable["octo-org/api"] -= inbox.CLONE_RETRY
        self.assertEqual(runner.clones_left(), ["octo-org/api"])

    def test_a_clone_refused_after_the_claims_share_is_answered_without_it(self):
        self.fake.items = [mention()]
        runner = self.runner()
        script, calls = self.tmp / "failing_git.py", self.tmp / "git-calls.txt"
        script.write_text(f"import sys\nopen({str(calls)!r}, 'a').write(' '.join(sys.argv[1:]) + '\\n')\n"
                          "sys.exit('fatal: early EOF')\n", encoding="utf-8")
        real, limits = runner.snapshots.refresh, []

        def refresh(names, h, limit, clone_limit, **kwargs):
            limits.append(clone_limit)
            return real(names, h, limit, 0 if len(limits) == 1 else clone_limit, **kwargs)

        with mock.patch.object(runner.snapshots, "refresh", refresh):
            runner.cfg.git = str(write_program(self.tmp / "failing-bin", "git", script))
            runner.locked_poll()
            self.assertEqual(self.sessions(), [])
            self.assertIn("clone", calls.read_text(encoding="utf-8"))
            calls.unlink()
            runner.locked_poll()
        self.assertIn("Repositories: none for this team", self.sessions()[0]["prompt"])
        self.assertEqual(self.log("item")[-1]["result"], "completed")
        # Left out, it is not cloned again before each answer either.
        self.assertFalse(calls.exists())

    def test_a_clone_after_the_poll_still_reacts_to_new_requests(self):
        runner = self.runner()
        runner.state.ensure()
        runner.cfg.interval = 0
        runner.snapshots.unfinished = ["octo-org/api"]

        def refresh(names, h, limit, clone_limit, on_wait=None):
            self.fake.items = [mention()]
            on_wait()
            return []

        with mock.patch.object(runner.snapshots, "refresh", refresh):
            runner.finish_clones()
        self.assertEqual(len(self.fake.seen("PUT", "/v1/agents/reactions")), 1)

    def test_an_idle_runner_keeps_its_copies_fresh(self):
        runner = self.runner()
        path = self.cloned(runner, minutes=8)
        new = self.push("octo-org/api", "notes.md", "second\n")
        runner.locked_poll()
        self.assertTrue((path / "notes.md").exists())
        self.assertEqual(json.loads((self.state / "health.json").read_text(encoding="utf-8"))["repos"]
                         ["octo-org/api"]["sha"], new)

    def test_an_idle_refresh_has_the_time_a_large_fetch_needs(self):
        runner = self.runner()
        self.cloned(runner)
        real, limits = inbox.Snapshots._run, []

        def watched(argv, timeout, label, limit=None):
            if label == "git fetch":
                limits.append(min(timeout, limit.until - time.monotonic()))
            return real(argv, timeout, label, limit)

        with mock.patch.object(inbox.Snapshots, "_run", staticmethod(watched)):
            runner.locked_poll()
        given, = limits
        self.assertGreater(given, 240)

    def test_an_idle_refresh_gives_way(self):
        runner = self.runner()
        self.cloned(runner)
        runner.cfg.git = str(self.slow_git())
        polls = []
        # The first inbox read is the poll's own; the second is the refresh looking for a request.
        self.fake.arrives = lambda path: path == "/v1/agents/inbox" and (polls.append(1) or len(polls) == 2)
        began = time.monotonic()
        runner.locked_poll()
        self.assertLess(time.monotonic() - began, 45)
        self.assertEqual(runner.next_wait(), 0)
        self.assertEqual(runner.snapshots.tried, {})


class GivesWay(Waiting):
    def answer_next(self, runner):
        """The next poll, asked for at once, answers the request."""
        self.assertEqual(runner.next_wait(), 0)
        runner.locked_poll()
        item, = self.log("item")
        self.assertEqual(item["result"], "completed")

    def while_idle(self, path):
        return path == "/v1/agents/inbox" and self.idle_sessions() > 0

    def test_a_needs_pass_stops_between_its_reads(self):
        runner = self.runner(UNIO_NEEDS="on")
        self.fake.arrives = lambda path: path == "/v1/agents/tasks/search"
        runner.locked_poll()
        self.assertEqual(self.idle_sessions(), 0)
        self.assertEqual(self.fake.seen("GET", f"/v1/tasks/{TASK}"), [])
        line, = self.log("needs")
        self.assertEqual((line["action"], line["cut"]), ("pass", True))
        self.answer_next(runner)
        # The rest of the pass is due at once, not an interval later.
        os.environ["FAKE_IDLE_MODE"] = "quick"
        runner.locked_poll()
        self.assertEqual(self.idle_sessions(), 1)

    def test_a_needs_check_gives_way_uncharged(self):
        runner = self.runner(UNIO_NEEDS="on")
        self.fake.arrives = self.while_idle
        runner.locked_poll()
        checked, = [e for e in self.log("needs") if e["action"] == "checked"]
        self.assertEqual((checked["outcome"], checked["reason"]), ("interrupted", "yielded"))
        entry = runner.state.needs()[0]["tasks"][TASK]
        self.assertEqual((entry["lastJudgedAt"], entry["fingerprint"]), (None, None))
        self.assertEqual(runner.state.needs()[0]["judgeRuns"], [])
        spent, = runner.state.health()["sessions"]
        self.assertLess(checked["costAssumedUsd"], runner.cfg.needs_max_budget_usd / 2)
        self.answer_next(runner)
        os.environ["FAKE_IDLE_MODE"] = "quick"
        runner.locked_poll()
        self.assertEqual([e["outcome"] for e in self.log("needs") if e["action"] == "checked"],
                         ["interrupted", "nothing_done"])
        self.assertEqual(runner.yields, {})
        # Its cost counts, but it takes none of the hour's sessions from the answers.
        self.assertGreater(spent["usd"], 0)
        runner.cfg.hourly_sessions, now = 1, datetime.now(timezone.utc)
        self.assertIsNone(runner.over_budget({"sessions": [spent]}, now))
        self.assertIsNotNone(runner.over_budget({"sessions": [{**spent, "cut": False}]}, now))

    def review(self, runner):
        """A runner about to review one project."""
        runner.state.ensure()
        runner.review_pass_at = datetime.now(timezone.utc)
        row = {"id": PROJECT, "slug": "proj-p1", "fingerprint": "f2", "tier": "soft", "health": "on_track"}
        runner.review_queue = [{"row": row, "backlog": False}]
        before = {PROJECT: {"slug": "proj-p1", "fingerprint": "f1", "outcome": "silent", "tries": 1}}
        runner.state.save_reviews({"version": 1, "projects": before})
        return before

    def test_a_review_gives_way_uncharged_and_keeps_its_place(self):
        runner = self.runner(UNIO_REVIEW="on")
        before = self.review(runner)
        self.fake.arrives = self.while_idle
        runner.locked_poll()
        line, = self.log("review")
        self.assertEqual((line["outcome"], line["reason"]), ("interrupted", "yielded"))
        self.assertEqual(runner.state.reviews()[0]["projects"], before)
        # The day's reviews are not one fewer for it, though its cost counts.
        runs, usd, _ = inbox.review_spend(runner.state.health(), inbox.utcnow())
        self.assertEqual(runs, 0)
        self.assertGreater(usd, 0)
        self.answer_next(runner)
        os.environ["FAKE_IDLE_MODE"] = "quick"
        runner.locked_poll()
        self.assertEqual([e["outcome"] for e in self.log("review")], ["interrupted", "silent"])

    def test_a_review_that_is_writing_ends_first(self):
        runner = self.runner(UNIO_REVIEW="on", FAKE_IDLE_MODE="write")
        self.review(runner)
        self.fake.arrives = self.while_idle
        runner.locked_poll()
        self.assertEqual([e["outcome"] for e in self.log("review")], ["posted"])
        self.answer_next(runner)

    def test_the_fourth_time_it_runs_to_its_end(self):
        runner, api = self.runner(), inbox.Api(self.fake.url, FakeUnio.RUNNER)
        self.fake.items = [mention()]
        for _ in range(inbox.YIELDS_MAX):
            self.assertTrue(runner.should_yield(api, "review:x"))
            runner.note_yield("review:x", True)
        self.assertFalse(runner.should_yield(api, "review:x"))
        self.assertTrue(runner.should_yield(api, "review:y"))
        runner.note_yield("review:x", False)
        self.assertTrue(runner.should_yield(api, "review:x"))

    def test_an_agents_comment_is_no_request(self):
        runner = self.runner()
        item = mention()
        item["comment"]["author"]["kind"] = "agent"
        self.fake.items = [item]
        self.assertFalse(runner.request_waiting(inbox.Api(self.fake.url, FakeUnio.RUNNER)))

    def test_idle_work_counts_toward_the_wait(self):
        runner = self.runner()
        self.assertEqual(runner.next_wait(), 30)
        runner.idle_since = time.monotonic() - 20
        self.assertAlmostEqual(runner.next_wait(), 10, delta=2)
        runner.idle_since -= 60
        self.assertEqual(runner.next_wait(), 0)

    def due_at_once(self):
        """A runner whose last empty poll is older than the interval, and which gave way since."""
        runner = self.runner()
        runner.locked_poll()
        runner.idle_since -= 60
        runner.gave_way = True
        self.assertEqual(runner.next_wait(), 0)
        return runner

    def test_a_poll_another_holds_back_waits_the_interval(self):
        runner = self.due_at_once()
        with inbox.file_lock(runner.state.lock_file) as held:
            self.assertTrue(held)
            self.assertIs(runner.locked_poll(), inbox.BUSY)
        self.assertEqual(runner.next_wait(), runner.cfg.interval)

    def test_a_poll_that_fails_early_waits_the_interval(self):
        for step in ("ensure", "sweep"):
            with self.subTest(step):
                runner = self.due_at_once()
                with mock.patch.object(runner.state, step, side_effect=OSError(28, "No space left on device")):
                    self.assertRaises(OSError, runner.locked_poll)
                self.assertEqual(runner.next_wait(), runner.cfg.interval)


class WaitMs(Waiting):
    def test_every_answer_says_how_long_it_was_waited_for(self):
        item = mention()
        asked = datetime.now(timezone.utc) - timedelta(seconds=90)
        item["createdAt"] = asked.isoformat(timespec="milliseconds").replace("+00:00", "Z")
        self.fake.items = [item]
        self.runner().locked_poll()
        waited = self.log("item")[0]["stages"]["waitMs"]
        self.assertGreaterEqual(waited, 90_000)
        self.assertLess(waited, 90_000 + 60_000)

    def test_a_clock_ahead_of_ours_reads_as_no_wait(self):
        self.assertEqual(inbox.wait_ms({"createdAt": "2026-10-23T12:00:05.000Z"}, 1792756800.0), 0)
        self.assertIsNone(inbox.wait_ms({"createdAt": "2026-10-23T12:00:05.000Z"}, None))
        self.assertIsNone(inbox.wait_ms({}, 1792756800.0))


if __name__ == "__main__":
    unittest.main()
