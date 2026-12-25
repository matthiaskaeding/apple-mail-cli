# `mailread` — Read-Only macOS Mail CLI (`osascript`)

A tiny, zero-dependency, **strictly read-only** CLI for reading Apple Mail via `osascript`, built so AI agents can inspect emails safely without any ability to send, delete, move, or mark messages read.

## Why it's agent-friendly

- **Strictly read-only by construction:** No send, reply, forward, delete, move, or read-status mutation commands exist in the script. Reading a message does not mark it as read.
- **Structured JSON (`--json`) + compact text:** Every command supports `--json` (either before or after the subcommand), including JSON-formatted errors on `stderr`.
- **Fast & safe on big mailboxes:** Single-IPC bulk property fetches (`every message` instead of slow `messages A thru B` ranges), globally date-sorted unified mailboxes (never misses newer accounts), advisory process locking so parallel agent calls serialize cleanly without contending on Mail.app, bounded body search (`--scan-limit 200` for `--field body|all`, `0`/unlimited for metadata & header queries), explicit `scanned` / `mailbox_total` / `has_more` reporting, `--max-chars` truncation (default 20,000 chars for body and `--raw`; `0` for unlimited), and `--timeout` (default 30s, enforced in both AppleScript and Python).
- **Injection-safe & locale-independent:** All user inputs pass via `osascript` `argv` (never interpolated into AppleScript), dates are emitted as RFC 3339 / ISO-8601 with timezone offsets, 64-bit integer serialization avoids AppleScript's 30-bit overflow, and per-run random delimiters prevent parsing collisions.
- **No surprise GUI launches:** Fails cleanly if Mail.app is not running unless `--launch` is passed.

## Quick Start

Install via `dotfiles/install.sh` (symlinks to `~/.local/bin/mailread`), make sure Mail.app is open, then run:

```bash
mailread accounts
mailread mailboxes
mailread unread --limit 10
mailread list --account "Work" --mailbox "INBOX" --since 7d
mailread search "interview" --since 30d
mailread read 12843
mailread selected
```

## Commands

| Command | Purpose |
| :--- | :--- |
| `mailread accounts` | List configured Mail accounts and email addresses |
| `mailread mailboxes [-a ACCOUNT] [--no-counts]` | List mailboxes (including nested folders) with optional unread & total counts |
| `mailread list [-a ACCOUNT] [-m MAILBOX] [--unread] [--flagged] [--since SPEC] [-n LIMIT] [--offset N] [--scan-limit N]` | List messages (default: unified `inbox`, 20 items) |
| `mailread unread [-a ACCOUNT] [-m MAILBOX] [--flagged] [--since SPEC] [-n LIMIT] [--offset N] [--scan-limit N]` | Shortcut for `list --unread` |
| `mailread search QUERY [-a ACCOUNT] [-m MAILBOX] [--field header\|subject\|sender\|body\|all] [--unread] [--flagged] [--since SPEC] [-n LIMIT] [--scan-limit N]` | Search messages via single-IPC bulk scan (default `header` = subject+sender; unified mailboxes sorted newest-first across all accounts; use `--` before leading-dash queries) |
| `mailread read ID [-a ACCOUNT] [-m MAILBOX] [--headers] [--raw] [--body-only] [--max-chars N]` | Read full email (`to`/`cc`/`bcc`, attachments, body) by Mail ID or RFC `Message-ID` |
| `mailread selected [-n LIMIT] [--headers] [--raw] [--body-only] [--max-chars N]` | Read the email(s) currently selected in Mail.app |

Global flags (accepted before or after the subcommand): `--json`, `--timeout SECS`, `--launch`.

`--since` accepts `YYYY-MM-DD`, ISO timestamps, `today`, `yesterday`, or relative durations (`7d`, `24h`, `30m`).

## macOS Automation Permission

The first time your terminal or agent host runs `mailread`, macOS will prompt to allow Automation access to **Mail.app**. If denied (`-1743`), enable it in:

**System Settings → Privacy & Security → Automation → `<your terminal / agent host>` → Mail**

## Agent Prompt Snippet

You can give agents a one-liner like:

> Use `mailread` (read-only macOS Mail CLI) to inspect emails. Prefer `--json` for parsing, start with `unread` or `search` before calling `read <id>`, and pass `--account`/`--mailbox` when known for faster lookups.
