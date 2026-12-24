# apple-mail-cli

Two small, zero-dependency macOS Apple Mail CLIs powered by `osascript`, separated by privilege level for safe use by AI agents:

- **`mailread`** — **Strictly read-only.** Lists accounts, mailboxes, unread/filtered messages, searches, reads full messages (`to`/`cc`/`bcc`, attachments, headers, raw source), and reads the current Mail.app selection. Zero mutation or send commands exist.
- **`maildraft`** — **Strictly draft-only.** Creates new drafts, reply / reply-all drafts, and forward drafts with optional attachments and `--open` (opens a compose window in Mail.app). Zero send commands exist—a human always reviews and clicks Send.

## Why two separate CLIs?

Incoming emails are untrusted input (prompt-injection risk). Separating read and compose into distinct binaries lets you auto-allow `mailread` freely while keeping `maildraft` deliberate—and omitting `send` completely guarantees an agent can never silently send email on your behalf.

## Install

```sh
./install.sh
```

This symlinks:
- `~/.local/bin/mailread` and `~/.local/bin/maildraft`
- Agent skills (`SKILL.md`) into `~/.agents/skills/`, `~/.claude/skills/`, and `~/.gemini/config/skills/`

Make sure `~/.local/bin` is on your `PATH`, and grant Mail Automation permission when macOS prompts (**System Settings → Privacy & Security → Automation**).

## Quick Examples

```sh
# Read (strictly read-only)
mailread accounts --json
mailread mailboxes --no-counts
mailread unread --limit 10 --json
mailread search "invoice" --since 30d --json
mailread read 12843 --account "Work" --mailbox "INBOX"
mailread selected

# Draft (never sends)
maildraft new --to "Alice <alice@example.com>" --subject "Update" --body "Hi Alice" --open
maildraft reply 12843 --account "Work" --mailbox "INBOX" --body "Looks good!" --open
maildraft forward 12843 --to bob@example.com --body "FYI" --dry-run
```

## Tests

```sh
make test
```

Validates Python parsers/CLI behavior, compiles every AppleScript against `/System/Applications/Mail.app`'s scripting dictionary via `osacompile`, and asserts read-only / no-`send` safety invariants.

See [`mailread/README.md`](mailread/README.md) and [`maildraft/README.md`](maildraft/README.md) for full flag documentation.
