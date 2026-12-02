# Changelog

All notable changes to this project will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [2.0.0] - 2026-12-02

### Breaking
- Python 3.10 is no longer supported: `requires-python` is `>=3.11`, the
  classifier list covers 3.11-3.13 and CI runs those three (closes #84). Python
  3.10 stopped receiving security fixes on 2026-10-31, so the package no longer
  claims it as supported. This is the reason for the major version: an install
  on 3.10 that worked with 1.6.0 does not resolve this release.

### Added
- `--get` on `webdl checkcached` and `torrents checkcached hashes` keeps the
  old single-request GET form for short lists (closes #83, #91, #100, #105).
  The default now sends the hashes in a POST body, because the GET form put
  every hash in the URL: about 300 hashes passed an 8 KiB edge limit and about
  1870 passed httpx's URL limit. A GET that would not fit is refused with the
  limit and the fix in the message, measured after URL encoding.
- The JSON error envelope carries `command`, and `endpoint` when the failure
  came from a request (closes #80). Human errors read `❌ <kind> [<command>]: …`
  followed by a recovery.

### Changed
- `webdl checkcached` and `torrents checkcached hashes` default to POST
  (closes #83). `--batch` still parses and is now a no-op.
- A comma-separated argument is split into individual hashes on all three
  checkcached commands, so the documented `torbox webdl checkcached a1b2c4,e5f6`
  checks two hashes (closes #91).
- `--auto-retry` has its own budget of three rate-limit retries, independent of
  `TORBOX_RETRIES`, so it works with `TORBOX_RETRIES=0`; the error names the
  attempts spent (closes #81). A `Retry-After` past the 300-second cap is
  reported instead of slept through, and the message no longer recommends a
  flag that cannot help there (closes #82, #97).
- `webdl checkcached --format list` renders the rows instead of only a panel
  (closes #106).
- `monitor` rejects a zero or negative `--interval` before polling
  (closes #103).
- `config doctor` survives the configuration error it is asked to diagnose,
  prints the resolution order with the failing value, and exits 1; `--field`
  now ends the command like it does everywhere else (closes #96, #101).
- The release workflow refuses a tag whose commit is not on master or whose CI
  suite did not pass (closes #104), and the release job's pin file is exported
  with `--no-emit-project --no-dev` and installed in an empty directory before
  publishing (closes #76).
- `[build-system].requires` pins `hatchling==1.33.0` and `hatch-vcs==0.5.0`
  (closes #77), and the CI workflow declares the weekly `schedule` and
  `workflow_dispatch` triggers its dependency-audit job waits for
  (closes #78).

### Fixed
- A profile file whose section headers carry a trailing comment takes the INI
  path again, so `--profile` uses the selected section's API key instead of the
  last profile's (closes #90, the cross-account hazard #63 fixed for plain
  headers).
- A profile value containing a percent sign is no longer treated as a template,
  so it loads unchanged and a configuration error never quotes a key
  (closes #108).
- A 200 whose body reports `success: false` is a failure on the public and
  optional-auth endpoints too, so the exit code matches the API (closes #98).
- A 2xx body that is not JSON raises an error naming the endpoint instead of
  escaping as a raw decode error (closes #99), and a raw byte response that is
  really a JSON error document no longer overwrites the file a command exports
  (closes #102).
- Retries of the GET endpoints that create state (`/stream/createstream`,
  `/user/auth/device/start`, `/user/getconfirmation`) reuse one idempotency key
  (closes #79), and they carry a key whenever either retry budget can retry.
- The Homebrew helper orders locked versions with PEP 440, honors `--python`
  through `resolution-markers`, rejects non-final versions including `dev0` and
  `post0`, rejects a leading-zero `--python`, and validates or escapes every
  value it writes into Ruby (closes #73, #74, #75, #94, #95).

### Security
- The pre-commit secret guard now scans renames, matches the current OpenAI
  project-key form, and decodes UTF-16 files before scanning them, so a staged
  token in any of those shapes is refused (closes #92, #93, #109).
- Tests run with an empty home and no `TORBOX_*` variables, so the documented
  suite cannot load a developer's live key (closes #107).

## [1.6.0] - 2026-11-19

### Added
- `--no-airlocked` on `torrents edit`, `usenet edit` and `webdl edit`, so a file in permanent storage can be released again (closes #72). The option only had the positive spelling, so typer never accepted a negative one and the handler's `airlocked is False` branch was unreachable: a download could be locked into AirLock and kept consuming the plan's quota with no way to stop it from the CLI. Neither flag leaves the key out of the request, so an edit that does not mention Airlock cannot change it.
- `npm run check` runs every check CI runs — `uv run ruff check .`, `uv run ruff format --check .`, `uv run mypy --strict torbox` and `uv run pytest` — and the quality gate can read them (closes #86). The commands existed only inside `.github/workflows/ci.yml` and in prose, so a tool had nothing to run and a contributor had no single command that matched CI. `package.json` and `package-lock.json` only name the commands (npm is a task runner here; there is no JavaScript), CI gained the ruff format check the local command runs, and `tests/test_check_entry_point.py` fails when the two lists drift apart.

### Changed
- A config file with several INI profiles now contributes only the section you select, and `[default]` applies when you pass no `--profile` (closes #63). Keys written before the first section header are read as `[default]`, so a file that mixes flat keys with profiles keeps them. See the Security entry below for what this fixes.
- A profile is once again the lowest-priority source for every setting: an exported `TORBOX_BASE_URL`, `TORBOX_TIMEOUT` or `TORBOX_RETRIES` wins over the profile's value instead of being overwritten by it (closes #70).
- `.gitignore` covers `.pipeline/*`, so a blanket `git add -A` can no longer stage the pipeline's probe scripts and evidence captures; the tracked `.pipeline/verify.tsv` registry stays visible (closes #85).
- The release job installs the built wheel in a fresh venv and runs `torbox --version` and `torbox general --help` before it publishes, and deletes the release it created when the asset check fails, keeping the tag (closes #65). The job previously checked only asset file names, so a revision CI would have rejected could become `releases/latest` and users would install a CLI that cannot start.
- `astral-sh/setup-uv` moved to v10.3.3 and `softprops/action-gh-release` to v3.0.4 in the workflows (Dependabot). Every reference stays pinned to a commit sha, and the uv binary stays at 0.12.19, so `uv lock --check` is unaffected.
- `certifi` is floored at 2026.10.19 (`PYSEC-2026-4320`) in `[tool.uv] constraint-dependencies` and locked at 2026.10.23, alongside a `typer` and `ruff` refresh; CI gained a `pip-audit` job over `uv export --frozen` so a locked advisory is caught without waiting for a schedule.

### Fixed
- A `--field` path the response does not carry no longer turns a completed write into a failure (closes #64). The envelope was printed after the request had gone out, and a missing path exited 1, so automation that retries on a nonzero exit wrote a second time — 39 mutating commands were affected, from torrents and usenet creates to notification tests and integration uploads. A miss after a mutation now prints `null`, warns on stderr and exits 0; a read that asked for a field it did not get still exits 1.
- `webdl edit` and `usenet edit` send an explicitly empty `--tags`, `--alternative-hashes` or `--name` instead of dropping it (closes #71). Their guards tested truthiness, so clearing tags reported success while the old tags stayed on the download and tag-based automation kept acting on stale metadata; all three edit commands now agree.
- `user transactions` shows the payment id and date (closes #69). The table asked for `transaction_id` and `at` while the API returns `id` and `created_at`, so both cells were blank in human output.
- The monitor reports Usenet and WebDL downloads with their real state (closes #66). Those list endpoints report `download_state`, not `status`, so every such row rendered as UN, was left out of the Active count and could not be found with a status filter.
- The monitor's header counts describe the rows on screen when `--filter` is used (closes #67). Active and Items counted every fetched row while the DL total counted only visible rows, and each section header counted visible rows: three populations on one screen.
- Sorting the monitor by status places metadata-fetching downloads at their declared rank, before seeding and paused (closes #68), instead of last. The order map kept the camel-case `metaDL` key while the lookup lowercased the item status, so the lookup always missed.

### Security
- Choosing a profile no longer sends another account's API key (closes #63). A config file with several profiles was read twice: once as a flat `key=value` file, where python-dotenv ignores section headers and keeps the last duplicate key, and again as INI. The flat read won, so every command — including creates and deletes — acted on the account in the file's last section while reporting success, and `[default]` never supplied its own key. A file with section headers is now detected before the merge and only the selected section is read.

## [1.5.0] - 2026-10-10

### Added
- `queued control` accepts `--operation delete|pause|resume`, the same option the `torrents`, `usenet` and `webdl` control commands already take. The positional word still works and the option wins when both are given, so no existing script breaks (closes #57).

### Fixed
- A request that times out after a rate limit is now reported as a network timeout instead of a rate limit (closes #55). The client kept the previous attempt's response across retries, so when an automatically retried request hit a 429 and the next attempt timed out, the command raised the rate-limit error (exit code 4) carrying the 429 body. Tooling that backs off on exit code 4 was waiting out a limit that had already cleared, and the message blamed the wrong failure.
- `config doctor` now shows `--api-key` as the effective key (closes #56). The source list already reported the CLI flag as present, but the effective values were resolved without it, so `torbox --api-key ... config doctor` printed `api_key: null` beside a source line saying the flag was set.
- Release pages no longer carry a `default.gitignore` download (closes #53). `uv build` writes a `.gitignore` into `dist/` and the release job uploaded the whole directory, so every release page offered that build file next to the wheel, the source archive and `requirements.lock.txt`. The workflow removes it before uploading and `scripts/check_release_assets.sh` fails the release job when the published assets are anything else.

### Changed
- The README documents how to withdraw a broken release: delete the release page, remove the tag, ship the fix as the next patch, and point users at the last good tag (closes #52).
- `astral-sh/setup-uv` moved from v5 to v10.2.0 in all three workflow steps (Dependabot). The reference stays pinned to a commit sha and the uv binary it installs stays at 0.12.19, so `uv lock --check` is unaffected.

## [1.4.0] - 2026-09-27

### Removed
- Three utility helpers that no command called (`parse_size`, `parse_date`, `is_valid_torrent_hash`) and the dev-only `types-python-dateutil` type stub (closes #46). `torbox/utils.py` now exports only `format_size`, which `monitor` uses; `tests/test_utils.py` fails if another uncalled helper is added, and `uv.lock` was regenerated without the stub.
- `torbox/models.py` (Pydantic request/response models) deleted — the runtime serializes raw dicts end-to-end and never used the models layer; removed the unused `pydantic` runtime dependency. `tests/test_models.py` renamed to `tests/test_field_config.py` (field extraction + profile config tests retained) and the model tests dropped (closes #29).

### Security
- Every GitHub Actions reference is pinned to a full commit sha with a `# vN` comment and CI runs with read-only permissions (closes #43). The workflows trusted mutable major tags (`actions/checkout@v7`, `astral-sh/setup-uv@v5`, `codecov/codecov-action@v7`, `softprops/action-gh-release@v3`), so a retagged or compromised action could change what CI runs and what the release job — which holds `contents: write` — publishes. The repository now enforces hash pinning for actions, has Dependabot security updates and vulnerability alerts enabled, and protects `master` with the `lint-type-test` matrix and `smoke-test` jobs as required status checks (reviews are deliberately not required: a single-operator repository with an agent pipeline would otherwise be unable to merge anything). `tests/test_workflow_pinning.py` fails if a reference is not a 40-character sha, if a pin loses its version comment, if CI widens its permissions, or if Dependabot stops maintaining the action pins.

### Fixed
- A retried create, update or delete is no longer submitted twice without a dedup marker (closes #45). The client attached `X-Idempotency-Key` only when `--auto-retry` was set, while the timeout retry path (three attempts by default) retried every method regardless, so a mutation that timed out after the server accepted it could be repeated with nothing linking the attempts. Every mutating request (`POST`, `PUT`, `PATCH`, `DELETE`) now carries one random key per logical operation, reused across every attempt; the README states that `--auto-retry` adds 429 backoff only and timeout retries follow `TORBOX_RETRIES`.
- Every list command renders a documented column subset instead of one column per API key (closes #40). Eleven call sites — `usenet list`, `queued list`, `notifications list`, `rss list`, `rss items`, `user transactions`, `user subscriptions`, `vendors accounts`, `integrations jobs`, `integrations list-jobs` and `webdl hosters` — passed no column list, so `print_table` derived its columns from the item keys: at a normal terminal width the API's 20–34 keys left a few characters per column and no readable value. The subsets come from the official TorBox SDK models, the live response keys, and sibling clients, and are asserted per command in `tests/test_list_columns.py` (the documented columns must have headers; a key outside the subset must not become one). `vendors accounts` is the one judgement call: the Vendors API is documented as incomplete, so its columns follow the account identifiers its sibling commands already use (`user_auth_id`, `email`, `created_at`).
- The Homebrew formula helper now generates a formula that installs (closes #41). Its url is built from the artifact name releases actually publish (`torbox_cli-<version>.tar.gz`, normalized to underscores) instead of the hyphenated one, so the download no longer 404s; the checksum is real (computed by streaming the asset when `--sha256` is omitted, which also proves the url exists) instead of a placeholder; and the `resource` blocks are generated from the committed `uv.lock` via PyPI metadata, giving the full transitive closure rather than `typer` alone. Running it for v1.3.1 emits 37 resources and a url whose filename matches the published release asset.
- The release documents describe the tool that actually ships (closes #44). `DISCLAIMER.md` no longer describes the `search` command group's Cinemeta title resolution and Stremio addon traffic — both were deleted in `429b641` and shipped in 1.2.0, and the public privacy statement was describing an outbound data flow that stopped existing. `CHANGELOG.md` records that removal under 1.2.0, the `[unreleased]` diff link compares from `v1.3.1` instead of `v1.1.0` (which was never tagged, so the old link showed two releases of unrelated history), and the missing `[1.2.0]`, `[1.3.0]` and `[1.3.1]` link definitions exist. `pyproject.toml`'s `Changelog` url points at `master` instead of the non-existent `main`. `tests/test_docs_consistency.py` now fails when a release heading has no link definition, when the unreleased link drifts off the newest release, or when the metadata url names a branch the repository does not have.
- The locked transitive `anyio` (via `httpx`) is now 4.15.1, above the 4.14.2 fix for three published advisories — TLS host name encoding that can enable certificate spoofing, process-pool workers blocking on an undrained error stream, and supplementary groups not applied to child processes (closes #42). The vulnerable code paths were unreachable (the CLI is synchronous and imports no `anyio` module), so this closes a latent finding rather than a live defect: `pip-audit -l` now reports no known vulnerabilities for the environment. `tests/test_lockfile_pinning.py` records a version floor per advisory, so a future refresh cannot silently resolve back below a fix.
- `uv lock --check` now passes on a fresh checkout, so the lint/type/test CI job runs again on `master`: the committed lockfile recorded the project's own `hatch-vcs`-derived version, which is computed from local git state and can never match a fresh clone, so the guard failed on every push since it landed (closes #36). `uv.lock` was regenerated with uv 0.12.19 — the root project is recorded as dynamic and the lock is revision 3, with all 38 resolved dependency versions unchanged. Every `astral-sh/setup-uv` step in `ci.yml` and `release.yml` now pins `0.12.19`, so the lock and the uv that validates it stay in step. `[tool.uv] required-version = ">=0.12"` and a README note make that floor explicit, so a contributor on an older uv gets an upgrade prompt instead of a missing-field error.
- Nine commands send the request their endpoint documents, so they work instead of being rejected by validation (closes #37): `webdl requestdl` sends the required `web_id` query parameter (was `webdl_id`); `user add-referral` sends `referral` as a query parameter instead of a JSON body keyed `referral_code`; `user delete` always sends the required `session_token`; `integrations oauth register` always sends the required `refresh_token`; and `torrents async-create` (magnet), `torrents torrentinfo` (magnet), `vendors register`, `vendors register-user` and `vendors update-account` send form-encoded bodies instead of JSON. `tests/test_request_shapes.py` asserts the method, path, media type, query parameters and required fields of these call sites and of the siblings that already matched.
- Supplying `--api-key` no longer discards the rest of the configuration (closes #38). The flag wins for the key only, and the base url, timeout, retries, config file and profile resolve as documented; previously the loader returned immediately, so a user pointing the CLI at a mirror, proxy or self-hosted gateway with `--api-key` silently got the default endpoint with the default timeout and retry policy.
- Six documented commands could not run and now do (closes #39): the README's cron recipe put `--quiet` after the subcommand, its debug recipe put `--verbose` after the subcommand, and the `torrents`, `usenet` and `webdl` `control` help lines showed the operation as a positional argument instead of `--operation`. A seventh example (the `xargs` batch-create recipe) passed the magnet positionally, and the `user delete` help example predated the now-required `--session-token`. `tests/test_documented_examples.py` now runs every invocation found in the README and in each command's `Example:` help line, so an example cannot drift out of runnable form again.
- `DOWNLOAD_TOO_LARGE` now exits with code 5 (plan restricted) instead of 1 (validation) (closes #35). The documented error table files it under plan limits with an upgrade recommendation, and the CLI's contract reserves exit code 5 for plan restrictions; automation that shows "upgrade your plan" messaging was reading an upgrade prompt as bad input. Every other error code keeps its exception type and exit code.

### Changed
- The suite's guard against live network calls now blocks `connect_ex` and datagram sends (closes #47). It patched only `socket.connect`, so a raw-socket helper could reach a non-loopback address through `connect_ex` or a UDP `sendto` while the suite stayed green; `tests/conftest.py` routes all four primitives through one check, and `tests/test_network_guard.py` covers each path and the loopback passthrough.
- `git add -A` can no longer stage the pipeline's local runtime state (closes #48). `.gitignore` now covers `LEDGER.tsv`, the `.pipeline-lock` writer lock and `TODO.md.*` temp files, so a release commit cannot publish local audit history (audited areas, model names, probe notes) or capture a transient lock. `tests/test_ignore_rules.py` asserts both.
- Three options that the API requires are now required by the CLI, so a command fails at parse time instead of sending a body the API rejects: `user delete --session-token`, `integrations oauth register --token` and `integrations oauth register --refresh-token`. The README's OAuth registration example was updated accordingly (closes #37).
- Added 49 error-path/human-mode tests for the `queued`, `vendors`, and `integrations` command groups — line coverage for all three modules raised to 100%, with every `raise` path (BadParameter, confirm-decline `typer.Exit`) asserted (closes #32).
- `uv.lock` is now committed and CI installs via `uv sync --frozen` (plus a `uv lock --check` drift guard), making dev builds reproducible. Dev tooling consolidated into `[dependency-groups] dev` (the `dev` optional-dependencies extra was removed); release workflow now attaches a `requirements.lock.txt` pin list (`uv export --frozen`) to each GitHub Release so resolved versions are recorded (closes #30).
- `.pre-commit-config.yaml` hooks bumped to the locked tool versions (`ruff-pre-commit` v0.15.18, `mirrors-mypy` v2.1.0) so local pre-commit and CI enforce identical rules; tree reformatted with the new formatter (closes #31).
- Bumped GitHub Actions to current majors (`setup-python@v7`, `upload-artifact@v7`, `download-artifact@v8`), removing the Node 20 deprecation warnings.

## [1.3.1] - 2026-08-24

### Fixed
- `ci.yml` smoke-test now checks out with `fetch-depth: 0`, so hatch-vcs builds artifact versions from real release tags instead of the fallback `0.1.devN+...` version string.
- CI now runs on the `master` default branch — the workflow previously triggered on `main`, which does not exist, so CI never ran on pushes or PRs.
- `ci.yml` smoke-test sdist glob corrected to `dist/torbox_cli-*.tar.gz` (normalized underscore name); the old `torbox-cli-*.tar.gz` glob never matched.
- Two CLI error-message tests made robust to ANSI-colored output emitted on CI runners (`GITHUB_ACTIONS=true`); added a `strip_ansi()` test helper.

### Changed
- README installation section now documents GitHub Releases as the distribution channel: `pip install git+...` and `uv tool install --from git+...`; removed the stale `pipx install torbox-cli` instructions and the duplicate "Install from Source" section.

## [1.3.0] - 2026-08-24

### Added
- **Vendors API command group** — `vendors account`, `accounts`, `account-info`, `refresh`, `register`, `register-user`, `remove-user`, `update-account` (closes #23).
- **`integrations oauth` subcommand group** — list, info, register, callback, success, unregister, discord-linked-roles for the `/integration/oauth/*` lifecycle (closes #20).
- **Dropbox upload provider** — `integrations upload dropbox` via POST /integration/dropbox (closes #19).
- **`user delete`** — DELETE /user/deleteme (closes #16).
- **`user subscriptions`** — GET /user/subscriptions (closes #15).
- **`user stats`** — GET /user/stats (closes #14).
- **`user referral-data`** — GET /user/referraldata (closes #13).
- **`general stats-30days`** — GET /stats/30days (closes #12).
- **`torrents exportdata`** — GET /torrents/exportdata (closes #11).
- **`usenet async-create`** — POST /usenet/asynccreateusenetdownload (closes #10).
- **`usenet checkcached --get`** — GET variant of checkcached, previously POST-only (closes #9).
- **`webdl checkcached --batch`** — POST batch cache checks for unlimited hashes (closes #8).

### Fixed
- Removed `stream delete` and `queued add`, which targeted endpoints absent from the live API (HTTP 404) (closes #22, #21).
- Repointed `nntp credentials`/`nntp reset-password` from non-existent `/user/nntp/*` routes to the live `/usenet/provider/account` and `/usenet/provider/account/resetpw` endpoints (closes #18).
- Replaced broken `user auth-device-poll`/`auth-device-complete` with `user auth-device-token` (POST /user/auth/device/token); added `TorBoxClient.public_post()` for auth-less POST endpoints (closes #17).

### Changed
- README documents intentional non-coverage of the deprecated `/torrents/getqueued` routes and the absence of a `queued add` command.

## [1.2.0] - 2026-07-06

### Added
- **NNTP News Server commands** — `nntp credentials` (GET) and `nntp reset-password` (POST) for the TorBox v9 built-in Usenet News Server.
- **Integration cloud-upload commands** — `integrations upload <provider> <file_id>` (googledrive, pixeldrain, onedrive, gofile, 1fichier), `integrations info <job_id>`, and `integrations list-jobs`.
- **`notifications clear-one <id>`** — clear a single notification (POST /notifications/clear/{id}).
- **`user refresh-token`** and **`user add-referral`** commands.
- **`general ping`** — root health check against `https://api.torbox.app/` via `public_get_absolute()` (bypasses the versioned base URL).
- **`torrents torrentinfo`** — dual-mode: GET by hash or POST by `--magnet`.
- **`--airlocked` option** on `torrents edit`, `usenet edit`, and `webdl edit` (v9.0.0 airlock support).
- TODO.md API gap inventory and diagnostics findings.

### Fixed
- **Test isolation** — nine tests were making real, unmocked calls to the live TorBox API (leaking SSL sockets, passing regardless of response). They now mock endpoints via `httpx_mock` or isolate the environment. Added a permanent `tests/conftest.py` network guard that fails any test attempting a non-loopback connection.
- **Connection-pool leak** — `_get_client()` now closes the `httpx.Client` via `ctx.call_on_close`, preventing leaked sockets.
- Removed an unnecessary `# type: ignore` in `_get_field` by narrowing the return type; `mypy --strict` remains clean.

### Changed
- Rate limit for `/torrents/createtorrent` updated to 300/minute per the v9.0.0 spec.
- Synced dependency floors: `pydantic>=2.13.4`, `python-dotenv>=1.2.2`.

### Removed
- **`search` command group** (`streams`, `library`, `popular`, `info`) and the `torrents checkcached show` subcommand, with their `stremio.py` client, `search.py` module, `guessit` dependency and Cinemeta title resolution. These were announced in 1.1.0 and removed in this release (commit `429b641`) — the 1.1.0 Cinemeta and Stremio disclaimer sections no longer described the shipped tool, so they were dropped too. The removal was not recorded here until it was written down (closes #44).

## [1.1.0] - 2026-07-06

> No `v1.1.0` tag was ever published: these changes shipped in the [1.2.0] release, which is the first tag after `v1.0.0`.

### Added
- **`monitor` command** — Full-screen htop-style TUI dashboard showing live download activity across torrents, usenet, webdl, and queued. Uses Rich `Live` with `screen=True`, polls all 4 APIs concurrently via `ThreadPoolExecutor`, computes speed/ETA from progress deltas, and refreshes every 1s. Supports `--interval`, `--sort`, `--filter`, `--limit`, `--compact`.
- **API parity commands** — `webdl requestdl`, `usenet export`, `webdl async-create`, `queued add`, `stream delete`, `user auth-device-poll`, `user auth-device-complete`, `torrents files`. These fill symmetric gaps where one download type had a feature the others lacked, or an API endpoint existed without a CLI command.
- **`config_cmd` in package exports** — Added to `commands/__init__.py` imports and `__all__` for consistency.
- **`parse_size` utility tests** — Full test coverage for the new `utils.parse_size` function.
- **Search commands (Stremio addon)** — `streams`, `library`, `popular`, `info` subcommands with Cinemeta title resolution, torrent stream filtering, and metadata lookup.
- `guessit` dependency for rich torrent filename parsing (resolution, source, release group, codecs, year).
- Client-side stream filtering: resolution, cached status, size, seeders, quality, source, genre; plus sorting by seeders/size/quality.
- `DISCLAIMER.md` with legal notice, third-party service disclaimers, and privacy/API key policy.
- README improvements: Requirements, Tips & Flags in Practice, Contributing workflow, See Also section, Cinemeta disclaimer.
- 30+ new tests for search error paths, quiet mode, interactive picker, retry logic, and guessit edge cases.
- Test coverage improved from ~83% to ~87%.
- Snapshot-style regression tests for human-mode table and panel output.
- Dependabot configuration for pip and GitHub Actions.
- Packaging verification tests for wheel/sdist `py.typed` inclusion.
- Homebrew formula update helper script.
- Release artifact signing guidance (`docs/RELEASE_SIGNING.md`).

### Fixed
- **StremioClient 429 retry exhaustion** — Fixed bug where a 429 rate-limit response on the final retry attempt would raise a generic `RuntimeError` instead of the actual `HTTPStatusError`.
- **DRY violation: `format_size` duplication** — Removed duplicated `format_size` implementation from `search.py`; now imports from `utils.py`.
- **Inline import cleanup** — Moved repeated inline `import sys` and `from rich.table import Table` imports to module level in `client.py`, `stremio.py`, `search.py`, and `torrents.py`.
- **Import ordering** — Fixed ruff I001 violation in `search.py`.
- **Inconsistent `@handle_errors`** — Added missing decorator to all command functions in `torrents.py`, `usenet.py`, `user.py`, `stream.py`, `webdl.py`, and `queued.py` for consistent per-command JSON error output.
- **Inconsistent JSON envelope pattern** — Standardized `print_json_envelope` call ordering in `queued.py`, `integrations.py`, and `stream.py` to match the rest of the codebase.
- **Redundant imports** — Removed unnecessary `builtins` import in `usenet.py` and redundant local `from pathlib import Path` in `torrents.py`.
- **Unused parameter** — Removed dead `_path` parameter from `formatters.py:extract_field`.
- **DRY: `parse_size`** — Extracted size-parsing logic to `utils.parse_size` for reuse; `search.py` wraps it with CLI-specific error handling.
- **Audit Round 3 (2026-05-20):** 8 bugs fixed across monitor, helpers, torrents, and tests. Highlights: renamed silently-skipped test (`keeps_api_progress`), removed dead dry-run code in `_helpers.py`, fixed `_normalize_items` falsy `downloaded=0` bug, `checkcached show` now emits JSON envelope on Cinemeta failures, deduplicated StremioClient config loading, and covered untested confirmation prompts for `stream delete` and `notifications clear`.
- **Audit Round 3 tests:** 18 new tests added — torrents export edge cases, `extract_field` negative index, `format_envelope` edge cases, `print_error_json` direct unit test, `map_http_status` catchall codes, and confirmation prompt denial tests. Coverage maintained at 88%.

## [1.0.0] - 2026-05-18

### Added
- Full API v1 coverage: torrents, usenet, web downloads, general, user, RSS, queued, stream.
- JSON mode (`--json` / `-j`) with normalized envelope for LLM/agent consumption.
- Field extraction (`--field` / `-f`) with jq-like dot-path support.
- Rich human-mode output: tables, panels, colored errors.
- Authentication hierarchy: CLI flag > env var > `.env` > XDG config > legacy fallback.
- Rate-limit awareness: `--auto-retry` with exponential backoff and `Retry-After` support.
- Typed exception hierarchy with meaningful exit codes.
- Config doctor (`torbox config doctor`) showing resolution order and effective values.
- Dry-run support (`--dry-run`) on control/edit/delete commands.
- Shell completion support for bash, zsh, and fish.
- Man page generation (`torbox docs --man`).
- `python -m torbox` entry point support.
- Pagination on all list commands.
- Search and export for torrents.
- Destructive confirmation prompts with `--yes` override.
- Verbose request diagnostics (`--verbose`) including timing.
- Compact JSON mode (`--compact`).
- PEP 561 compliance (`torbox/py.typed`).
- Comprehensive test suite with pytest, pytest-httpx, and coverage reporting.
- GitHub Actions CI for lint, type check, and test matrix (Python 3.10–3.12).

### Fixed
- Human-mode error standardization with actionable messages.
- Ctrl-C graceful exit with POSIX exit code 130.
- Missing `--field` paths return `null` and exit code 1.

[unreleased]: https://github.com/SwordfishTrumpet/torbox-cli/compare/v2.0.0...HEAD
[2.0.0]: https://github.com/SwordfishTrumpet/torbox-cli/compare/v1.6.0...v2.0.0
[1.6.0]: https://github.com/SwordfishTrumpet/torbox-cli/compare/v1.5.0...v1.6.0
[1.5.0]: https://github.com/SwordfishTrumpet/torbox-cli/compare/v1.4.0...v1.5.0
[1.4.0]: https://github.com/SwordfishTrumpet/torbox-cli/compare/v1.3.1...v1.4.0
[1.3.1]: https://github.com/SwordfishTrumpet/torbox-cli/compare/v1.3.0...v1.3.1
[1.3.0]: https://github.com/SwordfishTrumpet/torbox-cli/compare/v1.2.0...v1.3.0
[1.2.0]: https://github.com/SwordfishTrumpet/torbox-cli/compare/v1.0.0...v1.2.0
[1.1.0]: https://github.com/SwordfishTrumpet/torbox-cli/compare/v1.0.0...v1.2.0
[1.0.0]: https://github.com/SwordfishTrumpet/torbox-cli/releases/tag/v1.0.0
