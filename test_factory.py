"""Run with python -B -m unittest -v after installing Chromium."""

from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import tempfile
from threading import Thread
import unittest
from unittest.mock import patch

from agents import Local, Router
from compiler import compile_all, compile_feature
from factory import build, git, guard, intake, ticket


class Unit(unittest.TestCase):
    def test_intake(self):
        self.assertEqual(intake("Please add dark mode and search."), ["theme", "search"])
        self.assertEqual(intake("Search"), ["search"])
        for invalid in ("", "add login", "search and search", "search and billing"):
            with self.assertRaises(ValueError):
                intake(invalid)

    def test_scope(self):
        for obj in ({"fields": ["title"], "event": "click", "fold_case": True},
                    {"fields": ["title", "title"], "event": "input", "fold_case": False},
                    {"fields": ["id"], "event": "input", "fold_case": True},
                    {"fields": ["title"], "event": "input", "fold_case": 1},
                    {"file": "policy.json"}):
            with self.assertRaises(ValueError):
                compile_feature("search", obj)
        with self.assertRaises(ValueError):
            compile_feature("theme", {"initial": "unset", "remember": True})

    def test_resolution_rejects_missing_extra_or_reordered(self):
        for order in (["theme"], ["search", "theme", "auth"], ["theme", "search"]):
            with self.assertRaises(ValueError):
                compile_all({"theme": {}, "search": {}}, order)

    def test_guard_refuses_untracked_files(self):
        with tempfile.TemporaryDirectory() as tmp:
            wd = Path(tmp)
            base = seed(wd)
            js = wd / "features.js"
            js.write_bytes(b"let x = 2")
            git(wd, "add", "features.js")
            guard(wd, base, "let x = 2", staged=True)
            (wd / "extra").touch()
            with self.assertRaises(RuntimeError):
                guard(wd, base, "let x = 2", staged=True)

    def test_review_cannot_overrule_failure(self):
        class RubberStamp(Local):
            def ask(self, role, stage, context):
                if stage == "review":
                    return {"approve": True}
                return super().ask(role, stage, context)

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            wd = root / "ticket"
            wd.mkdir()
            base = seed(wd)
            with patch("factory.inspect", return_value={"failures": ["missing behavior"]}) as check:
                with self.assertRaisesRegex(RuntimeError, "two review rounds"):
                    ticket(wd, base, "theme", RubberStamp(), root)
                self.assertEqual(check.call_count, 2)
            record = json.loads((root / "theme.json").read_text())
            self.assertFalse(any(a["approved"] for a in record["attempts"]))

    def test_no_overwrite(self):
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaises(FileExistsError):
                build("add search", Path(tmp), Local())

    def test_router_limits(self):
        with patch.dict("os.environ", HARNESSROUTER_BASE_URL="http://example.org"):
            with self.assertRaises(ValueError):
                Router()
        with patch.dict("os.environ", HARNESSROUTER_BASE_URL="http://localhost",
                        HARNESSROUTER_API_KEY="fixture", A_HARNESS_ID="same",
                        B_HARNESS_ID="same", A_MODEL="a", B_MODEL="b"):
            with self.assertRaises(ValueError):
                Router()


def seed(wd):
    git(wd, "init", "-b", "main")
    (wd / "features.js").write_bytes(b"// empty")
    git(wd, "add", "features.js")
    git(wd, "commit", "-m", "seed")
    return git(wd, "rev-parse", "HEAD")


class Integration(unittest.TestCase):
    def test_offline_conflict_rework_and_parents(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "run"
            result = build("Add search and dark mode", out, Local(rework=True))
            a, b = result["tickets"]
            first, last = result["queue"]
            self.assertEqual(a["base"], b["base"])
            self.assertEqual([x["approved"] for x in a["attempts"]], [False, True])
            self.assertIn("1280px byline", a["attempts"][0]["failures"])
            self.assertNotEqual(a["builder"], a["reviewer"])
            self.assertEqual(first["parents"][1], a["attempts"][1]["revision"])
            self.assertEqual(last["parents"], [first["revision"], b["attempts"][0]["revision"]])
            self.assertEqual(last["resolved"], "features.js")
            self.assertFalse(last["failures"])
            self.assertTrue((out / "queue-theme/390-dark.png").is_file())
            self.assertIn("localStorage", (out / "after/features.js").read_text())

    def test_router_end_to_end_reverse_queue(self):
        calls = []

        class Fixture(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def do_POST(self):
                body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                prompt, context = body["input"].split("\nContext\n")
                from agents import RULES
                stage = next(s for s, rule in RULES.items() if rule in prompt)
                ctx = json.loads(context)
                calls.append((self.path, self.headers["Authorization"], stage, ctx.get("ticket"),
                              body["metadata"]["harness_id"], body["model"],
                              self.headers["Idempotency-Key"], body["stream"]))
                reply = Local().ask("fixture", stage, ctx)
                content = [{"type": "output_text", "text": json.dumps(reply)}]
                data = json.dumps({"status": "completed", "output": [
                    {"type": "message", "role": "assistant", "content": content}]}).encode()
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.end_headers()
                self.wfile.write(data)

        with ThreadingHTTPServer(("127.0.0.1", 0), Fixture) as server:
            Thread(target=server.serve_forever, daemon=True).start()
            try:
                with patch.dict("os.environ",
                                HARNESSROUTER_BASE_URL=f"http://127.0.0.1:{server.server_port}",
                                HARNESSROUTER_API_KEY="fixture", A_HARNESS_ID="alpha",
                                B_HARNESS_ID="beta", A_MODEL="one", B_MODEL="two"):
                    with tempfile.TemporaryDirectory() as tmp:
                        result = build("Dark mode and search", Path(tmp) / "run", Router())
            finally:
                server.shutdown()
        self.assertEqual(result["queue"][1]["resolved"], "features.js")
        self.assertEqual(len(calls), 7)
        self.assertEqual(len({c[6] for c in calls}), 7)
        for path, auth, stage, name, harness, model, key, stream in calls:
            self.assertEqual((path, auth, stream), ("/v1/responses", "Bearer fixture", False))
            self.assertTrue(key)
            use_b = (stage == "build" and name == "search") or (
                stage in ("plan", "review") and name == "theme")
            self.assertEqual((harness, model), ("beta", "two") if use_b else ("alpha", "one"))
