# torbox-cli

[![Python Version](https://img.shields.io/badge/python-3.11%2B-blue.svg)](https://www.python.org/downloads/)
[![License](https://img.shields.io/badge/license-MIT-green.svg)](LICENSE)
[![Code style: ruff](https://img.shields.io/badge/code%20style-ruff-261230.svg)](https://github.com/astral-sh/ruff)
[![Typed: mypy](https://img.shields.io/badge/typed-mypy%20--strict-0395DE.svg)](https://mypy-lang.org/)
[![Tests](https://img.shields.io/badge/tests-pytest-0A9EDC.svg)](https://docs.pytest.org/)
[![Coverage](https://img.shields.io/badge/coverage-88%25-brightgreen.svg)](pyproject.toml)

A full-featured Python CLI wrapper for the [TorBox API v1](https://torbox.app) — manage torrents, usenet downloads, web downloads, RSS feeds, and more, directly from your terminal.

> **Legal Disclaimer:** This project is an **unofficial, third-party, open-source command-line interface** for the TorBox API. It is **not affiliated with, endorsed by, sponsored by, or connected to TorBox** or its parent/operating entities in any capacity. The name "TorBox" and any associated trademarks are the property of their respective owners. This tool is provided "as is" without warranty of any kind, express or implied. Use of this CLI is at your own risk and subject to the TorBox Terms of Service and API usage policies.

---

## About

You already use the TorBox web UI to manage downloads. But every time you want to automate a workflow, integrate with a media server, or run a cron job, you're back to writing fragile curl scripts by hand.

**torbox-cli** is the missing piece: a composable, scriptable interface to your entire TorBox account. Add torrents, monitor progress, check cache status, manage RSS feeds, export files, and extract results — all from the command line, ready to pipe into your existing toolchain.

### Core Features

- **Full TorBox v1 API coverage** — torrents, usenet, web downloads, RSS, queued downloads, streaming, notifications, integrations, vendors (partner accounts), NNTP news server credentials, and user account management
- **Dual output modes** — rich, human-readable tables and panels for interactive use; structured JSON envelopes for `jq`, `xargs`, and LLM agents
- **Dot-path field extraction** (`--field`) — pluck nested fields from API responses without writing custom parsers
- **Compact JSON mode** (`--compact`) — single-line JSON for streaming through line-oriented tools like GNU parallel
- **Auto-retry with exponential backoff** — your cron jobs survive 429 rate limits automatically
- **Multi-source authentication** — CLI flag, environment variable, `.env` file, XDG config, or INI-style profiles for multi-account workflows
- **Dry-run preview** (`--dry-run`) — preview every destructive mutation before committing
- **Request observability** (`--verbose` / `-v`) — full request/response timing and diagnostic logging to stderr
- **Config doctor** (`torbox config doctor`) — inspect exactly which auth source is active and why
- **Shell completions** — bash, zsh, and fish tab-completion out of the box
- **Offline man pages** (`torbox docs --man`) — generate troff man pages for offline reference
- **Live TUI monitor** (`torbox monitor`) — htop-style real-time dashboard across all download categories
- **Pagination** (`--offset`, `--limit`) — iterate through large datasets reliably

---

## Architecture & Tech Stack

```
Command (typer) → Helpers → Client (httpx) → API
                              ↓
                      Formatters (rich / JSON)
```

The CLI follows a layered design:

| Layer | Role | Key Libraries |
|---|---|---|
| **CLI** | Command definitions, argument parsing, input validation | [typer](https://typer.tiangolo.com/) 0.25+, [click](https://click.palletsprojects.com/) 8.0+ |
| **Client** | HTTP transport, authentication, retry logic, rate-limit handling | [httpx](https://www.python-httpx.org/) 0.28+ |
| **Formatters** | Human-readable (rich) and machine-readable (JSON) output | [rich](https://rich.readthedocs.io/) 15.0+ |
| **Config** | Hierarchical config loading with multi-profile support | [python-dotenv](https://github.com/theskumar/python-dotenv) 1.2+ |

**Runtime requirements:** Python 3.11+

---

## Getting Started

### Prerequisites

- Python 3.11 or later
- A [TorBox](https://torbox.app) account with an API key

### Installation

The package is distributed via [GitHub Releases](https://github.com/SwordfishTrumpet/torbox-cli/releases).
Install from source with pip:

```bash
pip install git+https://github.com/SwordfishTrumpet/torbox-cli.git
```

Or with `uv`:

```bash
uv tool install --from git+https://github.com/SwordfishTrumpet/torbox-cli.git torbox-cli
```

### Verify Installation

```bash
torbox --version
torbox general status --json
```

### Configure Your API Key

Set your API key using one of these methods (listed in priority order):

**1. CLI flag** (highest priority):

```bash
torbox --api-key tb-your-key torrents list
```

The flag sets the API key only. `TORBOX_BASE_URL`, `TORBOX_TIMEOUT`, `TORBOX_RETRIES`, the
config file and the active profile still apply.

**2. Environment variable:**

```bash
export TORBOX_API_KEY=tb-your-key
torbox torrents list
```

**3. `.env` file** in the current directory:

```bash
echo "TORBOX_API_KEY=tb-your-key" > .env
chmod 600 .env
torbox torrents list
```

**4. Custom config file** via the global `--config` flag (loaded after the cwd `.env`, before the XDG file):

```bash
echo "TORBOX_API_KEY=tb-your-key" > /path/to/custom.env
chmod 600 /path/to/custom.env
torbox --config /path/to/custom.env torrents list
```

**5. XDG config file** at `~/.config/torbox-cli/config.env`:

```bash
mkdir -p ~/.config/torbox-cli
echo "TORBOX_API_KEY=tb-your-key" > ~/.config/torbox-cli/config.env
chmod 600 ~/.config/torbox-cli/config.env
```

**6. Legacy config** at `~/.torbox-cli.env`.

**7. INI-style profiles** (lowest priority, see [profiles](#profiles-multiple-accounts) below).

> **Tip:** Run `torbox config doctor` at any time to inspect which auth source is active.

### Enable Shell Completion

```bash
source <(torbox --show-completion bash)   # bash
source <(torbox --show-completion zsh)    # zsh
torbox --install-completion fish          # fish
```

---

## Usage & Configuration

### Command Overview

| Group | Commands |
|-------|----------|
| `config` | doctor |
| `general` | status, stats, stats-30days, changelogs, speedtest, ping |
| `vendors` | account, accounts, account-info, refresh, register, register-user, remove-user, update-account |
| `torrents` | list, info, files, create, control, checkcached (hashes), requestdl, export, exportdata, async-create, edit, torrentinfo |
| `usenet` | list, create, async-create, control, requestdl, export, edit, checkcached |
| `webdl` | list, create, async-create, control, edit, requestdl, checkcached, hosters |
| `user` | me, transactions, transaction-pdf, settings, searchengines, stats, subscriptions, auth-device-start, auth-device-token, confirmation, delete, referral-data, refresh-token, add-referral |
| `rss` | list, items, create, edit, delete |
| `queued` | list, control |
| `stream` | create, data |
| `notifications` | list, rss, test, clear, clear-one |
| `monitor` | htop-style live TUI dashboard (torrents, usenet, webdl, queued) |
| `nntp` | credentials, reset-password |
| `integrations` | info, jobs, cancel, upload, list-jobs, oauth (list/info/register/callback/success/unregister/discord-linked-roles) |

Run `torbox --help` or `torbox <group> --help` for detailed usage and examples.

### API Coverage Notes

- **Intentionally not implemented:** `/torrents/getqueued` and `/torrents/controlqueued`
  were deprecated by TorBox v6.2 — the live API returns `HTTP 410 DEPRECATED` for
  them (error code `DEPRECATED`, "use /v1/api/queued/getqueued instead"). Use
  `torbox queued list` / `torbox queued control` instead.
- **Note:** `https://api.torbox.app/openapi.json` still lists the legacy routes even
  though they respond with 410 — audit coverage against the live server, not just
  the spec.
- **No `queued add`:** there is no route to add a queued download. Create queued
  items directly by passing `--as-queued` to `torrents async-create`,
  `usenet async-create`, `webdl create`, or `webdl async-create`.
  (`torrents create` does not support `--as-queued` — use `torrents async-create`.)
- **API version:** the live API is **v1** — every endpoint lives under `/v1/api/`
  and the OpenAPI spec at `https://api.torbox.app/docs` reports version `1.0.0`.
  TorBox's product releases (v9, v9.1, v9.2, …) are a separate version axis; the
  CLI tracks both (see CHANGELOG.md).
- **Not yet implemented:** `GET /usenet/provider/connection` (Usenet provider
  connection info) is present in the live spec but has no CLI command yet.

### Global Flags

These flags are available on every command and must be placed **before** the subcommand:

```bash
torbox --json torrents list          # JSON output
torbox --field data.data.0.name torrents list  # Extract nested field
torbox --compact --json torrents list    # Single-line JSON
torbox --verbose torrents list       # Request diagnostics to stderr
torbox --quiet torrents list         # Suppress human output
torbox --auto-retry torrents list    # Auto-retry on 429 rate limits
torbox --profile work torrents list  # Use named profile
torbox --api-key tb-key torrents list    # Override API key
torbox --config /path/to/custom.env torrents list  # Custom config file
```

`--auto-retry` gives a rate limit its own budget of three backoff retries,
independent of `TORBOX_RETRIES` (default 3), which bounds only timeout and
network retries — so it also works with `TORBOX_RETRIES=0`. The wait follows the
`Retry-After` header in either form (seconds or an HTTP-date) and is capped at
300 seconds; a longer requested wait is reported rather than slept through.
Whenever a retry is possible, requests that change server state (`POST`, `PUT`,
`PATCH`, `DELETE`, plus the GET endpoints `/stream/createstream`,
`/user/auth/device/start` and `/user/getconfirmation`) carry an
`X-Idempotency-Key` header that is reused across every attempt of one logical
operation, so a create, update or delete that timed out after the server
accepted it is not applied twice.

If `--field` names a path the response does not carry, the command prints
`null`. A read exits 1, because the field you asked for is not there. A
command that already changed something on the server (a create, an edit, a
delete, or a stream token) prints a warning on stderr and still exits 0, so
retry logic cannot apply the change twice.

### Common Workflows

```bash
# List your torrents (human-readable)
torbox torrents list

# List torrents as JSON, pipe to jq
torbox torrents list --json | jq '.data.data[].name'

# Extract a single field from the first result
torbox --field data.data.0.name --compact --json torrents list

# Filter by status with pagination
torbox torrents list --status completed --limit 10 --offset 0

# Show detailed info for a specific torrent
torbox torrents info 42

# List files within a torrent
torbox torrents files 42

# Create a torrent from a magnet link (dry-run first)
torbox torrents create --magnet 'magnet:?xt=urn:btih:...' --dry-run
torbox torrents create --magnet 'magnet:?xt=urn:btih:...'

# Create a torrent from a .torrent file
torbox torrents create --file ./ubuntu.torrent --name "Ubuntu ISO"

# Asynchronous create (errors delivered via notifications)
torbox torrents async-create --magnet 'magnet:?xt=urn:btih:...'

# Control torrents (delete, pause, resume)
torbox torrents control 42 --operation delete --yes
torbox torrents control --operation pause --all

# Edit torrent metadata
torbox torrents edit 42 --name "New Name" --tags "linux,iso"

# Check if hashes are cached on TorBox
torbox torrents checkcached hashes a1b2c3d4e5f6a7b8c9d0

# Check many hashes: POST is the default and has no URL limit
torbox torrents checkcached hashes hash1 hash2 hash3

# Force the GET form for a short list (URL-limited to about 220 hashes)
torbox torrents checkcached hashes hash1 hash2 --get

# Look up torrent metadata by hash or magnet link
torbox torrents torrentinfo a1b2c3d4e5f6a7b8c9d0
torbox torrents torrentinfo --magnet 'magnet:?xt=urn:btih:...'

# Export a .torrent file
torbox torrents export 42 --output movie.torrent

# Request a download link for a specific file
torbox torrents requestdl 42 1

# Batch-create torrents from a file (dry-run first)
cat magnets.txt | xargs -I {} torbox torrents create --magnet {} --dry-run

# Check API status (public endpoint, no auth needed)
torbox general status
torbox general status --json

# View service statistics
torbox general stats --json

# Browse recent changelogs
torbox general changelogs
torbox general changelogs --format rss

# Run a speed test
torbox general speedtest --test-length short --region us

# API health check (public, no auth needed)
torbox general ping

# User account information
torbox user me
torbox user me --json

# View and manage search engines
torbox user searchengines

# User settings
torbox user settings --json
torbox user settings --body '{"theme": "dark"}'

# View transactions
torbox user transactions --limit 5

# Download transaction invoice PDF
torbox user transaction-pdf 123 --output invoice.pdf

# Device authentication flow (no API key needed)
# Step 1: start the flow, receive a device code
# Step 2: user verifies the code in the browser, then exchange it for an API token
torbox user auth-device-start
torbox user auth-device-token dc123

# Refresh a session token / add a referral code
torbox user refresh-token <session-token>
torbox user add-referral <referral-code>

# Manage RSS feeds
torbox rss list
torbox rss create https://example.com/feed.xml --name "My Feed" --type torrent
torbox rss edit 2 --name "Updated Feed"
torbox rss items 2
torbox rss delete 2 --yes

# Manage usenet downloads
torbox usenet list --limit 10
torbox usenet create https://example.com/file.nzb --name "My NZB"
torbox usenet async-create https://example.com/file.nzb --as-queued
torbox usenet control 42 --operation delete --yes

# Manage web downloads
torbox webdl list
torbox webdl create https://example.com/file.zip
torbox webdl hosters --json          # List supported hosters (no auth needed)

# NNTP news server credentials (TorBox v9 built-in Usenet News Server)
torbox nntp credentials
torbox nntp reset-password

# Manage queued downloads
# (queued items are created with --as-queued on the create endpoints)
torbox queued list
torbox queued control 5 --operation delete --yes

# Manage notifications
torbox notifications list
torbox notifications test
torbox notifications clear --yes
torbox notifications clear-one 42    # Clear a single notification

# Stream management (no revocation endpoint exists in the API)
torbox stream create 42 torrent --file-id 1
torbox stream data <token>

# Cloud upload jobs (integrations)
torbox integrations jobs <job-id>
torbox integrations cancel <job-id> --yes

# Integration OAuth lifecycle
torbox integrations oauth list
torbox integrations oauth register googledrive --token gtoken --refresh-token grefresh
```

### Cron-Safe Automation

```bash
# Auto-retry with backoff so rate limits don't kill nightly jobs
torbox --quiet torrents list --auto-retry --json > /var/log/torbox-backup.json

# Silent JSON output for scheduled tasks
torbox --quiet torrents list --json
```

### Debug a Failing Command

```bash
# Verbose mode shows request timing and headers
torbox --verbose general status

# Inspect why auth isn't resolving where you expect
torbox config doctor
```

### Profiles (Multiple Accounts)

Create an INI-style config at `~/.config/torbox-cli/config.env`:

```ini
[default]
TORBOX_API_KEY = tb-your-default-key

[work]
TORBOX_API_KEY = tb-your-work-key
TORBOX_TIMEOUT = 60
```

Select a profile with `--profile`:

```bash
torbox --profile work torrents list
torbox --profile work --field data torrents list --json
```

Profiles support all config keys: `TORBOX_API_KEY`, `TORBOX_BASE_URL`, `TORBOX_TIMEOUT`, `TORBOX_RETRIES`.

Only the section you select is read. With no `--profile` the `[default]`
section applies, and other sections never contribute a key or a base URL. Keys
written before the first section header are read as `[default]`, so a file that
mixes flat keys with profiles keeps its flat keys.

A profile is the lowest-priority source: an exported `TORBOX_API_KEY`,
`TORBOX_BASE_URL`, `TORBOX_TIMEOUT` or `TORBOX_RETRIES` still wins over the
profile's value for that key.

### Live Monitor (`monitor`)

Full-screen htop-style TUI dashboard showing live download activity across all TorBox categories. Polls all 4 list endpoints in parallel and refreshes every second.

```bash
# Start the monitor
torbox monitor

# Custom refresh interval and sort
torbox monitor --interval 2 --sort speed

# Filter by name substring
torbox monitor --filter linux

# Fewer columns for small terminals
torbox monitor --compact
```

#### What You See

```
 TorBox Monitor   Active: 7   DL: 45.2 MB/s   Sort: status   Ctrl-C quit

 Torrents (3)
  ID  Name              Status  Size      Progress   Speed     ETA
  42  Game of Thrones   DL      8.2 GB    ████░ 67%  12.3MB/s  3m42s
  15  Ubuntu 22.04      SD      4.5 GB    █████100%    -        -

 Usenet (2)
  ID  Name              Status  Size      Progress   Speed     ETA
  10  Linux ISO          DL      2.1 GB    ██░░░ 34%   5.1MB/s  5m12s

 Web Downloads (1) / Queued (1)
  ID  Name              Status  Size      Progress   Speed     ETA
 20   file.zip           DL      500 MB    ░░░░░ 12%   2.3MB/s  3m10s
  5   Music Album       WA         -         -          -        -
```

#### Monitor Flags

| Flag | Default | Description |
|------|---------|-------------|
| `-i, --interval` | `1.0` | Refresh interval in seconds |
| `-s, --sort` | `status` | Sort column: status, name, size, speed, progress |
| `-f, --filter` | — | Filter items by name or status substring |
| `-l, --limit` | `20` | Max items per category |
| `--compact` | — | Hide type badge, speed, and ETA columns |
| `--auto-retry` | — | Auto-retry on rate limits |

Press **Ctrl-C** to exit. The terminal is restored cleanly.

---

## Troubleshooting

### Config Doctor

Run `torbox config doctor` to inspect which auth source is active and what the effective values are:

```bash
torbox config doctor          # human-readable output
torbox config doctor --json   # machine-readable output
```

### Error Output

Every failure names the operation and a next step. The JSON envelope (written to
stderr) carries the same `command` field the success envelope does, plus the
`endpoint` when the failure came from a request:

```json
{"success": false, "error": "RateLimitError", "command": "torrents list",
 "detail": "Rate limited after 1 attempt. Retry after 30s.", "endpoint": "GET /torrents/mylist", "exit_code": 4}
```

Human output uses the same identity: `❌ Rate limited [torrents list]: …`,
followed by the recovery that applies. A failed HTTP response reports its status
or the API's own detail rather than the raw body.

### Exit Codes

| Exit Code | Meaning |
|-----------|---------|
| 0 | Success |
| 1 | General / validation error |
| 2 | Authentication failure |
| 3 | API / server error |
| 4 | Rate limited |
| 5 | Plan restricted |
| 6 | Not found |
| 130 | Interrupted (Ctrl-C) |

---

## Releasing

Releases are cut by pushing a `v*` tag. The `Release` workflow builds the wheel,
the source archive and a pinned `requirements.lock.txt`, then publishes them on
the GitHub Releases page. Distribution is only through GitHub Releases.

### Rolling back a release

If a published release is broken, unsafe, or wrong, withdraw it and ship a
superseding patch. A repository admin (write access is enough) can do this; no
other permission is needed.

1. **Withdraw the release page** so nobody installs it by accident:

   ```bash
   gh release delete v1.4.0 --yes          # remove the release page, keep the tag
   gh release delete v1.4.0 --yes --cleanup-tag   # remove the release page and the tag
   ```

2. **Remove the tag** if you kept it and still want it gone (tags are immutable
   history, so a released tag is never reused for a different commit):

   ```bash
   git tag -d v1.4.0
   git push origin :refs/tags/v1.4.0
   ```

3. **Ship the fix as the next patch.** Land the correction on `master`, then tag
   `v1.4.1` and push the tag. Never move or reuse the withdrawn tag.

4. **Point users at the last good release while the fix is in flight.** Install a
   specific tag instead of the default branch:

   ```bash
   pip install "git+https://github.com/SwordfishTrumpet/torbox-cli.git@v1.3.1"
   uv tool install --from "git+https://github.com/SwordfishTrumpet/torbox-cli.git@v1.3.1" torbox-cli
   ```

5. **Confirm the withdrawal.** The deleted release must be gone and the latest
   release must name the previous good tag (or the patch that supersedes it):

   ```bash
   gh release view v1.4.0                 # must fail: release not found
   gh api repos/SwordfishTrumpet/torbox-cli/releases/latest --jq .tag_name
   ```

Withdrawing a release does not recall copies that people already downloaded, so
the superseding patch is the only fix for an installed copy. Record the
withdrawal in `CHANGELOG.md` under the next release.

---

## Contributing

1. Install dependencies:
   ```bash
   uv sync
   ```
   Requires uv 0.12 or newer — the committed `uv.lock` uses a lock format
   older uv releases cannot read, and `uv` will say so instead of failing
   with a missing-field error.

2. Enable git hooks:
   ```bash
   pre-commit install
   ```

3. Add the CLI command to `torbox/commands/*.py` with real-world `help=` text.
   Every example you put in the README or in a command's `Example:` help line is
   executed by `tests/test_documented_examples.py`, so keep those invocations
   runnable — global flags (`--json`, `--quiet`, `--verbose`, `--field`,
   `--compact`) go **before** the subcommand.

4. Add tests in `tests/test_<group>.py`.

5. Run every check CI runs with one command:
   ```bash
   npm run check
   ```
   `package.json` only names the commands (no JavaScript is involved): it runs
   `uv run ruff check .`, `uv run ruff format --check .`,
   `uv run mypy --strict torbox` and `uv run pytest`, the same four steps
   `.github/workflows/ci.yml` runs. `npm run lint`, `npm run typecheck` and
   `npm test` run them one at a time, and `npm run test:fast` skips coverage.
   The pipeline's quality gate reads these scripts, so a command added to CI
   belongs in `package.json` too — `tests/test_check_entry_point.py` fails
   when they drift apart.

---

## See Also

- [DISCLAIMER.md](DISCLAIMER.md) — legal disclaimer and third-party service notices
- [CHANGELOG.md](CHANGELOG.md) — version history and release notes
- [TorBox API Documentation](https://torbox.app/)
- [TorBox Terms of Service](https://torbox.app/terms)

---

## License

MIT
