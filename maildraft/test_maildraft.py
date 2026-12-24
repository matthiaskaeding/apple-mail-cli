#!/usr/bin/env python3
"""Unit and AppleScript compilation tests for maildraft."""

from __future__ import annotations

import importlib.machinery
import importlib.util
import io
import json
import os
import re
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest import mock


SCRIPT_PATH = Path(__file__).resolve().parent / "maildraft"


def load_maildraft():
    loader = importlib.machinery.SourceFileLoader("maildraft_mod", str(SCRIPT_PATH))
    spec = importlib.util.spec_from_loader(loader.name, loader)
    assert spec is not None
    mod = importlib.util.module_from_spec(spec)
    sys.modules[loader.name] = mod
    loader.exec_module(mod)
    return mod


md = load_maildraft()


class TestAppleScriptCompilationAndSafety(unittest.TestCase):
    def test_all_applescripts_compile_against_mail_dictionary(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            for name, source in md.ALL_SCRIPTS.items():
                with self.subTest(script=name):
                    out_scpt = os.path.join(tmpdir, f"{name}.scpt")
                    proc = subprocess.run(
                        ["/usr/bin/osacompile", "-o", out_scpt, "-"],
                        input=source,
                        text=True,
                        capture_output=True,
                        check=False,
                    )
                    self.assertEqual(
                        proc.returncode,
                        0,
                        f"osacompile failed for {name}: {proc.stderr}",
                    )

    def test_no_send_or_destructive_commands_exist(self):
        forbidden_regexes = [
            r"(?m)^\s*send\b",
            r"(?m)^\s*delete\b",
            r"(?m)^\s*move\b",
            r"\bset\s+(read|flagged|deleted|junk\s+mail)\s+status\b",
        ]
        for name, source in md.ALL_SCRIPTS.items():
            for pat in forbidden_regexes:
                self.assertIsNone(
                    re.search(pat, source, flags=re.IGNORECASE),
                    f"Forbidden Mail command {pat!r} found in script {name!r}",
                )


class TestRecipientsAndInputs(unittest.TestCase):
    def test_parse_recipients_valid(self):
        rcpts = md.parse_recipients(
            ['"Doe, Alice" <alice@example.com>, bob@example.com', "carol@example.com"],
            "to",
        )
        self.assertEqual(
            rcpts,
            [
                {"name": "Doe, Alice", "address": "alice@example.com"},
                {"name": "", "address": "bob@example.com"},
                {"name": "", "address": "carol@example.com"},
            ],
        )

    def test_parse_recipients_invalid(self):
        with self.assertRaises(md.MailDraftError):
            md.parse_recipients(["not-an-email"], "to")

    def test_resolve_attachments(self):
        with tempfile.NamedTemporaryFile() as tf:
            resolved = md.resolve_attachments([tf.name])
            self.assertEqual(resolved, [str(Path(tf.name).resolve())])
        with self.assertRaises(md.MailDraftError):
            md.resolve_attachments(["/nonexistent/path/file.pdf"])


class TestCLIAndDryRun(unittest.TestCase):
    def test_new_dry_run_json_before_or_after(self):
        for argv in (
            ["--json", "new", "--to", "alice@example.com", "--subject", "Hi", "--body", "Hello!", "--dry-run"],
            ["new", "--to", "alice@example.com", "--subject", "Hi", "--body", "Hello!", "--dry-run", "--json"],
        ):
            buf = io.StringIO()
            with redirect_stdout(buf):
                rc = md.main(argv)
            self.assertEqual(rc, 0)
            payload = json.loads(buf.getvalue())
            self.assertEqual(payload["action"], "new")
            self.assertTrue(payload["dry_run"])
            self.assertFalse(payload["sent"])
            self.assertEqual(payload["to"][0]["address"], "alice@example.com")
            self.assertEqual(payload["body_preview"], "Hello!")

    def test_reply_mocked_osascript(self):
        fake_d = md.Delimiters(field="<F>", item="<I>", sub="<S>")
        fake_out = "<F>".join(["901", "Re: Interview", "me@example.com"])
        buf = io.StringIO()
        with (
            mock.patch.object(md.Delimiters, "generate", return_value=fake_d),
            mock.patch.object(md, "run_osascript", return_value=fake_out) as mock_run,
            redirect_stdout(buf),
        ):
            rc = md.main(["reply", "12843", "--body", "Sounds great!", "--all", "--open", "--json"])
        self.assertEqual(rc, 0)
        payload = json.loads(buf.getvalue())
        self.assertEqual(payload["action"], "reply-all")
        self.assertEqual(payload["draft_id"], 901)
        self.assertEqual(payload["subject"], "Re: Interview")
        self.assertTrue(payload["opened"])
        self.assertFalse(payload["sent"])
        mock_run.assert_called_once()

    def test_forward_with_body_file(self):
        fake_d = md.Delimiters(field="<F>", item="<I>", sub="<S>")
        fake_out = "<F>".join(["902", "Fwd: Update", "me@example.com"])
        with tempfile.NamedTemporaryFile("w", encoding="utf-8", delete=False) as tf:
            tf.write("FYI see below.")
            body_path = tf.name
        try:
            buf = io.StringIO()
            with (
                mock.patch.object(md.Delimiters, "generate", return_value=fake_d),
                mock.patch.object(md, "run_osascript", return_value=fake_out),
                redirect_stdout(buf),
            ):
                rc = md.main(["forward", "<abc@example.com>", "--to", "bob@example.com", "--body-file", body_path, "--json"])
            self.assertEqual(rc, 0)
            payload = json.loads(buf.getvalue())
            self.assertEqual(payload["action"], "forward")
            self.assertEqual(payload["target_id"], "abc@example.com")
            self.assertEqual(payload["draft_id"], 902)
        finally:
            os.unlink(body_path)

    def test_json_error_output(self):
        err_buf = io.StringIO()
        with redirect_stderr(err_buf):
            rc = md.main(["new", "--to", "bad-address", "--subject", "Hi", "--body", "Yo", "--json"])
        self.assertEqual(rc, 1)
        self.assertIn("Invalid email address", json.loads(err_buf.getvalue())["error"])


if __name__ == "__main__":
    unittest.main()
