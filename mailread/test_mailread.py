#!/usr/bin/env python3
"""Unit, regression, and AppleScript compilation tests for mailread."""

from __future__ import annotations

import datetime as dt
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


SCRIPT_PATH = Path(__file__).resolve().parent / "mailread"


def load_mailread():
    loader = importlib.machinery.SourceFileLoader("mailread_mod", str(SCRIPT_PATH))
    spec = importlib.util.spec_from_loader(loader.name, loader)
    assert spec is not None
    mod = importlib.util.module_from_spec(spec)
    sys.modules[loader.name] = mod
    loader.exec_module(mod)
    return mod


mr = load_mailread()


class TestAppleScriptCompilationAndSafety(unittest.TestCase):
    def test_all_applescripts_compile_against_mail_dictionary(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            for name, source in mr.ALL_SCRIPTS.items():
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

    def test_all_applescripts_are_strictly_read_only(self):
        forbidden_regexes = [
            r"\bmake\s+new\s+outgoing\s+message\b",
            r"\b(send|delete|move|duplicate|redirect|forward|save|close)\b\s+(?:the\s+)?(?:message|messages|outMsg|m\b|mb\b)",
            r"(?m)^\s*(send|delete|move|duplicate|reply|forward|redirect|open|save|close|mailto|GetURL|synchronize|check\s+for\s+new\s+mail|import\s+Mail\s+mailbox)\b",
            r"\bset\s+(read|flagged|deleted|junk\s+mail)\s+status\b",
            r"\bset\s+(flag\s+index|background\s+color)\b",
        ]
        for name, source in mr.ALL_SCRIPTS.items():
            for pat in forbidden_regexes:
                self.assertIsNone(
                    re.search(pat, source, flags=re.IGNORECASE),
                    f"Mutating Mail pattern {pat!r} found in script {name!r}",
                )

    def test_applescript_helpers_edge_cases(self):
        # Verify C1 (30-bit int overflow), C2 (asPropList on missing value), M1 (ISO-8601 TZ + 4-digit year), C3 (isUnifiedAlias)
        probe = mr.APPLESCRIPT_PREAMBLE + r'''
on run argv
    set big1 to my safeIntText(536870912)
    set big2 to my safeIntText(2147483648)
    set prop1 to my asPropList(missing value, 1)
    set prop1Len to count of prop1
    set uSpam to my isUnifiedAlias("", "spam")
    set uDel to my isUnifiedAlias("", "deleted")
    set uSentMb to my isUnifiedAlias("", "sent mailbox")
    set uAcct to my isUnifiedAlias("Work", "inbox")
    set dIso to my isoDate(my epochToDate("1784066400"))
    set dOld to my isoDate(my epochToDate("-30610224000"))
    return big1 & "|" & big2 & "|" & (prop1Len as text) & "|" & (uSpam as text) & "|" & (uDel as text) & "|" & (uSentMb as text) & "|" & (uAcct as text) & "|" & dIso & "|" & dOld
end run
'''
        proc = subprocess.run(
            ["/usr/bin/osascript", "-"],
            input=probe,
            text=True,
            capture_output=True,
            check=False,
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)
        parts = proc.stdout.strip().split("|")
        self.assertEqual(parts[0], "536870912")
        self.assertEqual(parts[1], "2147483648")
        self.assertEqual(parts[2], "1")
        self.assertEqual(parts[3:7], ["true", "true", "true", "false"])
        # Valid RFC 3339 / ISO-8601 with timezone offset & 4-digit year
        self.assertRegex(parts[7], r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:Z|[+-]\d{2}:\d{2})$")
        self.assertRegex(parts[8], r"^0999-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}")

    def test_applescript_insert_top_k_ordering_and_missing_dates(self):
        probe = mr.APPLESCRIPT_PREAMBLE + r'''
on run argv
    script topBuf
        property idxList : {}
        property dateList : {}
    end script
    set d1 to my epochToDate("1700000100")
    set d2 to my epochToDate("1700000500")
    set d3 to my epochToDate("1700000300")
    set d4 to my epochToDate("1700000500")
    set d5 to my epochToDate("1700000900")
    my insertTopK(topBuf, 3, 1, d1)
    my insertTopK(topBuf, 3, 2, missing value)
    my insertTopK(topBuf, 3, 3, d2)
    my insertTopK(topBuf, 3, 4, d3)
    my insertTopK(topBuf, 3, 5, d4)
    my insertTopK(topBuf, 3, 6, d5)
    my insertTopK(topBuf, 3, 7, missing value)
    set outParts to {}
    repeat with idx in topBuf's idxList
        set end of outParts to (idx as text)
    end repeat
    return my joinList(outParts, ",")
end run
'''
        proc = subprocess.run(
            ["/usr/bin/osascript", "-"],
            input=probe,
            text=True,
            capture_output=True,
            check=False,
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)
        # Expect newest 3: idx 6 (900), idx 3 (500, earlier tie), idx 5 (500, later tie)
        self.assertEqual(proc.stdout.strip(), "6,3,5")

    def test_applescript_no_slow_range_specifier(self):
        # Regression: `messages A thru B of mb` is O(K*M) in Apple Mail and times out on large mailboxes.
        for name, source in mr.ALL_SCRIPTS.items():
            with self.subTest(script=name):
                self.assertNotRegex(source, r"\bmessages\s+\w+\s+thru\s+\w+\s+of\b")
                self.assertIn("with timeout of timeoutSecs seconds", source)


class TestDateParsing(unittest.TestCase):
    def test_parse_since_variants(self):
        tz = dt.timezone(dt.timedelta(hours=1))
        now = dt.datetime(2026, 12, 24, 18, 30, 0, tzinfo=tz)

        self.assertEqual(
            mr.parse_since("today", now=now),
            int(dt.datetime(2026, 12, 24, 0, 0, 0, tzinfo=tz).timestamp()),
        )
        self.assertEqual(
            mr.parse_since("yesterday", now=now),
            int(dt.datetime(2026, 12, 23, 0, 0, 0, tzinfo=tz).timestamp()),
        )
        self.assertEqual(
            mr.parse_since("7d", now=now),
            int((now - dt.timedelta(days=7)).timestamp()),
        )
        self.assertEqual(
            mr.parse_since("12h", now=now),
            int((now - dt.timedelta(hours=12)).timestamp()),
        )
        self.assertEqual(
            mr.parse_since("30m", now=now),
            int((now - dt.timedelta(minutes=30)).timestamp()),
        )
        self.assertEqual(
            mr.parse_since("2026-12-01", now=now),
            int(dt.datetime(2026, 12, 1, 0, 0, 0, tzinfo=tz).timestamp()),
        )
        self.assertEqual(
            mr.parse_since("2026-12-01T12:00:00Z", now=now),
            int(dt.datetime(2026, 12, 1, 12, 0, 0, tzinfo=dt.timezone.utc).timestamp()),
        )
        # Python 3.9 ISO edge cases (H2)
        self.assertEqual(
            mr.parse_since("2026-12-01T12:00:00.5Z", now=now),
            int(dt.datetime(2026, 12, 1, 12, 0, 0, 500000, tzinfo=dt.timezone.utc).timestamp()),
        )
        self.assertEqual(
            mr.parse_since("2026-12-01T12:00:00+0200", now=now),
            int(dt.datetime(2026, 12, 1, 10, 0, 0, tzinfo=dt.timezone.utc).timestamp()),
        )

    def test_parse_since_dst_accuracy(self):
        # H2: Naive date with now=None should use OS timezone offset for THAT date, not today's
        summer_ts = mr.parse_since("2026-07-15")
        expected = int(dt.datetime(2026, 7, 15, 0, 0, 0).astimezone().timestamp())
        self.assertEqual(summer_ts, expected)

    def test_parse_since_invalid_and_overflow(self):
        for bad in ("next tuesday", "", "9999999d", "9999999999d", "2026-02-30"):
            with self.subTest(spec=bad):
                with self.assertRaises(mr.MailReadError):
                    mr.parse_since(bad)


class TestParsersAndFormatters(unittest.TestCase):
    def setUp(self):
        self.d = mr.Delimiters(rec="<R>", field="<F>", item="<I>", sub="<S>")

    def test_parse_accounts(self):
        raw = "<R>".join([
            "<F>".join(["Work", "acc-1", "Alice Doe", "1", "alice@co.com<I>alias@co.com"]),
            "<F>".join(["Old", "acc-2", "", "0", ""]),
        ])
        parsed = mr.parse_accounts(raw, self.d)
        self.assertEqual(len(parsed), 2)
        self.assertEqual(parsed[0]["email_addresses"], ["alice@co.com", "alias@co.com"])
        self.assertTrue(parsed[0]["enabled"])
        self.assertFalse(parsed[1]["enabled"])
        self.assertIn("Work (alice@co.com, alias@co.com) [enabled]", mr.format_accounts_text(parsed))

    def test_parse_mailboxes_with_and_without_counts(self):
        raw = "<R>".join([
            "<F>".join(["Work", "[Gmail]/All Mail", "4", "250"]),
            "<F>".join(["Work", "Archive", "-1", "-1"]),
        ])
        parsed = mr.parse_mailboxes(raw, self.d)
        self.assertEqual(parsed[0]["unread_count"], 4)
        self.assertEqual(parsed[0]["message_count"], 250)
        self.assertIsNone(parsed[1]["unread_count"])
        self.assertIsNone(parsed[1]["message_count"])
        txt = mr.format_mailboxes_text(parsed)
        self.assertIn("Work / [Gmail]/All Mail  (4 unread, 250 total)", txt)
        self.assertIn("Work / Archive", txt)

    def test_parse_list_result_exact_and_capped(self):
        raw_exact = "<R>".join([
            "<F>".join(["Unified", "INBOX", "42", "500", "20", "1", "1"]),
            "<F>".join(["1001", "Interview Invite", "recruiter@example.com", "2026-12-24T10:15:00+01:00", "0", "1", "Work", "INBOX"]),
        ])
        res = mr.parse_list_result(raw_exact, self.d)
        self.assertEqual(res["total"], 42)
        self.assertEqual(res["mailbox_total"], 500)
        self.assertTrue(res["total_exact"])
        self.assertTrue(res["has_more"])
        self.assertIn("[1001] 2026-12-24 10:15 [UNREAD,FLAGGED]", mr.format_list_text(res))

        # C4: Capped search always reports scanned slice even for field=header
        raw_search = "<F>".join(["Work", "INBOX", "0", "15000", "1000", "0", "1"])
        sres = mr.parse_search_result(raw_search, self.d, "invoice", "header")
        stxt = mr.format_search_text(sres)
        self.assertIn("scanned 1000 of 15000", stxt)
        self.assertIn("--scan-limit 0", stxt)

    def test_parse_full_message_bcc_sanitization_and_truncation(self):
        body = "Hello\r\n" * 50
        raw_src = "From: a@b.com\r\nSubject: Hi\r\n\r\nBody\r\n"
        raw = "<F>".join([
            "536870912",
            "msg-abc@example.com",
            "Work",
            "INBOX",
            "Interview\nFlags: spoofed\r\n---",
            "Recruiter <recruiter@example.com>",
            "reply@example.com",
            "Alice<S>alice@example.com",
            "Hiring Mgr<S>mgr@example.com",
            "Secret<S>bcc@example.com",
            "2026-12-24T10:14:55+01:00",
            "2026-12-24T10:15:00+01:00",
            "0",
            "1",
            "0",
            "0",
            "4096",
            "agenda.pdf<S>application/pdf<S>2048<S>1<I>mystery.bin<S>application/octet-stream<S>-1<S>0",
            body,
            "From: recruiter@example.com\r\nSubject: Interview Invite",
            raw_src,
        ])
        msg = mr.parse_full_message(raw, self.d, max_chars=25, include_headers=True, include_raw=True)
        self.assertEqual(msg["id"], 536870912)
        self.assertTrue(msg["truncated"])
        self.assertEqual(len(msg["body"]), 25)
        self.assertNotIn("\r", msg["body"])
        self.assertEqual(msg["bcc"][0]["address"], "bcc@example.com")
        self.assertTrue(msg["raw_truncated"])
        self.assertIn("\r\n", msg["raw_source"])  # M2: CRLF preserved in --raw

        text = mr.format_message_text(msg)
        # M5: newline-spoofed subject collapsed onto one line
        self.assertIn("Subject:  Interview Flags: spoofed ---", text)
        self.assertIn("Bcc:      Secret <bcc@example.com>", text)
        self.assertIn("agenda.pdf (application/pdf, 2.0 KB)", text)
        self.assertIn("mystery.bin (application/octet-stream, unknown size, not downloaded)", text)
        self.assertIn("pass --max-chars 0 for full body", text)

        body_only = mr.format_message_text(msg, body_only=True)
        self.assertIn("pass --max-chars 0 for full body", body_only)
        self.assertNotIn("Subject:", body_only)

    def test_malformed_osascript_output_raises(self):
        # L3: garbage output must raise MailReadError instead of silently returning empty
        with self.assertRaises(mr.MailReadError):
            mr.parse_accounts("NOT_DELIMITED_GARBAGE", self.d)
        with self.assertRaises(mr.MailReadError):
            mr.parse_mailboxes("NOT_DELIMITED_GARBAGE", self.d)
        with self.assertRaises(mr.MailReadError):
            mr.parse_list_result("NOT_DELIMITED_GARBAGE", self.d)
        with self.assertRaises(mr.MailReadError):
            mr.parse_search_result("NOT_DELIMITED_GARBAGE", self.d, "q", "header")
        with self.assertRaises(mr.MailReadError):
            mr.parse_selected_result("NOT_DELIMITED_GARBAGE", self.d)


class TestCLIAndErrors(unittest.TestCase):
    def test_json_flag_before_or_after_subcommand(self):
        fake_d = mr.Delimiters(rec="<R>", field="<F>", item="<I>", sub="<S>")
        fake_out = "<F>".join(["Work", "acc-1", "Alice", "1", "alice@co.com"])

        for argv in (["--json", "accounts"], ["accounts", "--json"]):
            buf = io.StringIO()
            with (
                mock.patch.object(mr.Delimiters, "generate", return_value=fake_d),
                mock.patch.object(mr, "run_osascript", return_value=fake_out),
                redirect_stdout(buf),
            ):
                rc = mr.main(argv)
            self.assertEqual(rc, 0)
            payload = json.loads(buf.getvalue())
            self.assertEqual(payload["count"], 1)
            self.assertEqual(payload["accounts"][0]["name"], "Work")

    def test_invalid_timeout_rejected(self):
        for bad in ("0", "-5", "nan", "inf", "-inf"):
            with self.subTest(timeout=bad):
                err_buf = io.StringIO()
                with redirect_stderr(err_buf):
                    rc = mr.main([f"--timeout={bad}", "accounts", "--json"])
                self.assertEqual(rc, 1)
                self.assertIn("positive finite", json.loads(err_buf.getvalue())["error"])

    def test_unicode_digits_not_treated_as_numeric_id(self):
        # H7: "²" and "١٢٣" must be treated as string Message-IDs, not numeric IDs
        fake_d = mr.Delimiters(rec="<R>", field="<F>", item="<I>", sub="<S>")
        fake_msg = "<F>".join(["1", "²", "Work", "INBOX", "Subj", "a@b.com", "", "", "", "", "", "", "1", "0", "0", "0", "10", "", "Body", "", ""])
        for target in ("²", "١٢٣"):
            with (
                mock.patch.object(mr.Delimiters, "generate", return_value=fake_d),
                mock.patch.object(mr, "run_osascript", return_value=fake_msg) as mock_run,
                redirect_stdout(io.StringIO()),
            ):
                rc = mr.main(["read", target, "--json"])
            self.assertEqual(rc, 0)
            passed_args = mock_run.call_args[0][1]
            self.assertEqual(passed_args[5], "0")  # is_numeric == "0"

    def test_error_translation_preserves_parentheses(self):
        self.assertIn("not running", mr.translate_osascript_error("execution error: MAIL_NOT_RUNNING (9001)"))
        self.assertIn("Automation", mr.translate_osascript_error("Not authorized to send Apple events to Mail. (-1743)"))
        self.assertIn("Timed out", mr.translate_osascript_error("Mail got an error: AppleEvent timed out. (-1712)"))
        self.assertIn(
            "Mailbox not found: Work (IMAP)/Taxes (2025).",
            mr.translate_osascript_error("execution error: MAILBOX_NOT_FOUND:Work (IMAP)/Taxes (2025) (9003)"),
        )
        self.assertIn(
            "Message not found: foo(bar)@example.com.",
            mr.translate_osascript_error("execution error: MESSAGE_NOT_FOUND:foo(bar)@example.com (9004)"),
        )

    def test_default_scan_limits_for_search_and_list(self):
        fake_d = mr.Delimiters(rec="<R>", field="<F>", item="<I>", sub="<S>")
        fake_meta = "<F>".join(["Unified", "INBOX", "0", "0", "0", "1", "0"])

        for argv, expected_scan_limit in (
            (["search", "invoice", "--json"], "0"),
            (["search", "invoice", "--field", "subject", "--json"], "0"),
            (["search", "invoice", "--field", "body", "--json"], str(mr.DEFAULT_SCAN_LIMIT)),
            (["search", "invoice", "--field", "all", "--json"], str(mr.DEFAULT_SCAN_LIMIT)),
            (["search", "invoice", "--scan-limit", "50", "--json"], "50"),
        ):
            with self.subTest(argv=argv):
                with (
                    mock.patch.object(mr.Delimiters, "generate", return_value=fake_d),
                    mock.patch.object(mr, "run_osascript", return_value=fake_meta) as mock_run,
                    redirect_stdout(io.StringIO()),
                ):
                    rc = mr.main(argv)
                self.assertEqual(rc, 0)
                passed_args = mock_run.call_args[0][1]
                self.assertEqual(passed_args[11], expected_scan_limit)

    def test_mail_lock_serializes_and_times_out_when_held(self):
        if mr.fcntl is None:
            self.skipTest("fcntl unavailable on this platform")
        with tempfile.TemporaryDirectory() as tmpdir:
            lock_path = os.path.join(tmpdir, "test.lock")
            fd = os.open(lock_path, os.O_CREAT | os.O_RDWR, 0o600)
            try:
                mr.fcntl.flock(fd, mr.fcntl.LOCK_EX | mr.fcntl.LOCK_NB)
                with self.assertRaises(mr.MailReadError) as ctx:
                    with mr._mail_lock(0.15, lock_path=lock_path):
                        pass
                self.assertIn("waiting for another mailread process", str(ctx.exception))
            finally:
                mr.fcntl.flock(fd, mr.fcntl.LOCK_UN)
                os.close(fd)

            # Once released, acquiring succeeds immediately with positive remaining budget
            with mr._mail_lock(5.0, lock_path=lock_path) as remaining:
                self.assertGreater(remaining, 0.0)
                self.assertLessEqual(remaining, 5.0)

    def test_run_osascript_appends_timeout_arg(self):
        fake_proc = mock.Mock(returncode=0, stdout=b"ok\n", stderr=b"")
        with (
            mock.patch.object(mr, "_mail_lock") as mock_lock,
            mock.patch.object(mr.subprocess, "run", return_value=fake_proc) as mock_sub,
        ):
            mock_lock.return_value.__enter__.return_value = 12.7
            mock_lock.return_value.__exit__.return_value = False
            out = mr.run_osascript("script", ["a", "b"], 15.0)
        self.assertEqual(out, "ok")
        cmd = mock_sub.call_args[0][0]
        self.assertEqual(cmd, ["/usr/bin/osascript", "-", "a", "b", "12"])
        self.assertAlmostEqual(mock_sub.call_args[1]["timeout"], 12.7)

    def test_json_error_on_argparse_failure(self):
        err_buf = io.StringIO()
        with redirect_stderr(err_buf):
            with self.assertRaises(SystemExit) as ctx:
                mr.main(["--json", "list", "--bogus-flag"])
        self.assertEqual(ctx.exception.code, 2)
        self.assertIn("error", json.loads(err_buf.getvalue()))

    def test_selected_total_selected(self):
        fake_d = mr.Delimiters(rec="<R>", field="<F>", item="<I>", sub="<S>")
        fake_msg = "<F>".join(["10", "id@x", "Work", "INBOX", "Hi", "a@b.com", "", "", "", "", "", "", "1", "0", "0", "0", "10", "", "Body", "", ""])
        raw = "<R>".join(["3", fake_msg])
        buf = io.StringIO()
        with (
            mock.patch.object(mr.Delimiters, "generate", return_value=fake_d),
            mock.patch.object(mr, "run_osascript", return_value=raw),
            redirect_stdout(buf),
        ):
            rc = mr.main(["selected", "--limit", "1"])
        self.assertEqual(rc, 0)
        self.assertIn("showing 1 of 3 selected messages", buf.getvalue())

    def test_broken_pipe_handled_cleanly(self):
        fake_d = mr.Delimiters(rec="<R>", field="<F>", item="<I>", sub="<S>")
        fake_out = "<F>".join(["Work", "acc-1", "Alice", "1", "alice@co.com"])
        with (
            mock.patch.object(mr.Delimiters, "generate", return_value=fake_d),
            mock.patch.object(mr, "run_osascript", return_value=fake_out),
            mock.patch("builtins.print", side_effect=BrokenPipeError),
        ):
            rc = mr.main(["accounts"])
        self.assertEqual(rc, 0)


if __name__ == "__main__":
    unittest.main()
