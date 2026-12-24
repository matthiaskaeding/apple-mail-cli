# `maildraft` — Draft-Only macOS Mail CLI (`osascript`)

A small, zero-dependency, **strictly draft-only** CLI for composing drafts, reply drafts, and forward drafts in Apple Mail via `osascript`.

**It can never send an email.** A human always reviews the saved draft (or opened compose window) and clicks Send manually.

## Why separate from `mailread`?

- **Read/write separation:** Keep `mailread` strictly read-only (safe to auto-approve), and keep `maildraft` separate so drafting stays deliberate.
- **Prompt-injection resilience:** Even if an incoming email tries to hijack an agent, `maildraft` cannot send anything over the network—the worst case is an unsent draft in your Drafts folder.
- **Human-in-the-loop by default:** Save silently to Drafts or pass `--open` to pop open the compose window in Mail.app for review.

## Quick Start

Installed via `dotfiles/install.sh` to `~/.local/bin/maildraft`:

```bash
maildraft new --to "Alice <alice@example.com>" --subject "Quick update" --body "Hi Alice, ..." --open
maildraft new --to bob@example.com --subject "Report" --body-file notes.txt --attach report.pdf
maildraft reply 12843 --account "Work" --mailbox "INBOX" --body "Thanks, sounds good!" --open
maildraft forward 12843 --to colleague@example.com --body "FYI — see below."
```

## Commands

| Command | Purpose |
| :--- | :--- |
| `maildraft new --to ADDR --subject SUBJ (--body \| --body-file \| --stdin) [--cc] [--bcc] [--from] [--signature] [--attach] [--open] [--dry-run]` | Create a new draft email |
| `maildraft reply ID (--body \| --body-file \| --stdin) [-a ACCOUNT] [-m MAILBOX] [--all] [--from] [--signature] [--attach] [--open] [--dry-run]` | Create a reply (or `--all` reply-all) draft |
| `maildraft forward ID --to ADDR [-a ACCOUNT] [-m MAILBOX] [--cc] [--bcc] [--body \| --body-file \| --stdin] [--from] [--signature] [--attach] [--open] [--dry-run]` | Create a forward draft |

Global flags (accepted before or after the subcommand): `--json`, `--timeout SECS`, `--launch`.

## macOS Automation Permission

Uses the same Mail.app Automation permission as `mailread`:

**System Settings → Privacy & Security → Automation → `<your terminal / agent host>` → Mail**
