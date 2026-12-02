"""Torrents commands.

list, info, create, control, checkcached, requestdl, export,
async-create, edit.
"""

from __future__ import annotations

import sys
from pathlib import Path
from typing import Any

import typer
from typer import Context
from typer._click.core import Command as _ClickCommand
from typer._click.core import Context as _ClickContext
from typer.core import TyperGroup

from torbox.commands._helpers import (
    _get_client,
    _get_field,
    _is_quiet,
    _set_auto_retry,
    _should_json,
    confirm_bulk_destructive,
    confirm_destructive,
    dry_run_guard,
    handle_errors,
    joined_hash_query,
    print_json_envelope,
    split_hashes,
    validate_operation,
)
from torbox.formatters import print_dict_panel, print_panel, print_table


class CheckcachedGroup(TyperGroup):
    """Typer group that defaults to the 'hashes' subcommand."""

    def resolve_command(
        self, ctx: _ClickContext, args: list[str]
    ) -> tuple[str | None, _ClickCommand | None, list[str]]:
        try:
            return super().resolve_command(ctx, args)
        except Exception:
            cmd_name = "hashes"
            return cmd_name, self.get_command(ctx, cmd_name), args


app = typer.Typer(
    help=(
        "Torrent management commands. Supports global --json --field. "
        "list/info use formatters or JSON."
    )
)

checkcached_app = typer.Typer(
    cls=CheckcachedGroup,
    help=("Check cache status by infohash (hashes). Default subcommand is 'hashes'."),
)


@app.command(
    name="list",
    help=(
        "GET /torrents/mylist — List user torrents. "
        "Use -j for JSON, -f data.0.name for field. "
        "Example: torbox torrents list --status completed --limit 10"
    ),
)
@handle_errors
def list_torrents(
    ctx: Context,
    json: bool = typer.Option(False, "--json", "-j", help="Raw JSON output"),
    offset: int = typer.Option(0, "--offset", help="Pagination offset"),
    limit: int = typer.Option(1000, "--limit", help="Pagination limit"),
    status: str | None = typer.Option(None, "--status", help="Filter by status"),
    auto_retry: bool = typer.Option(
        False, "--auto-retry", help="Auto-retry on 429 rate limits with backoff"
    ),
) -> None:
    """List torrents with optional pagination and status filter."""
    _set_auto_retry(ctx, auto_retry)
    client = _get_client(ctx)
    params: dict[str, str | int] = {"offset": offset, "limit": limit}
    if status:
        params["status"] = status
    data: dict[str, Any] = client.get("/torrents/mylist", params=params)
    print_json_envelope(ctx, data, "torrents list", local_json=json)
    if _should_json(ctx, json) or _get_field(ctx):
        return
    if isinstance(data.get("data"), list):
        if not _is_quiet(ctx):
            cols = [
                "id",
                "name",
                "size",
                "status",
                "progress",
                "download_speed",
                "cached",
            ]
            print_table(data["data"], "Torrents", columns=cols)
    elif not _is_quiet(ctx):
        print(data)


@app.command(
    help=(
        "GET /torrents/mylist?id={id} — Torrent info by ID. "
        "Example: torbox torrents info 42"
    )
)
@handle_errors
def info(
    ctx: Context,
    id: int,
    json: bool = typer.Option(False, "--json", "-j", help="Raw JSON output"),
    auto_retry: bool = typer.Option(
        False, "--auto-retry", help="Auto-retry on 429 rate limits with backoff"
    ),
) -> None:
    _set_auto_retry(ctx, auto_retry)
    client = _get_client(ctx)
    data: dict[str, Any] = client.get(f"/torrents/mylist?id={id}")
    print_json_envelope(ctx, data, "torrents info", local_json=json)
    if _should_json(ctx, json) or _get_field(ctx):
        return
    item = data.get("data") if isinstance(data, dict) else data
    if isinstance(item, dict):
        print_dict_panel(item, f"Torrent {id}")
    else:
        print_panel(str(data), f"Torrent {id}")


@app.command(
    help=(
        "GET /torrents/mylist?id={id} — List files within a torrent. "
        "Fetches torrent info and displays the files table. "
        "Example: torbox torrents files 42"
    )
)
@handle_errors
def files(
    ctx: Context,
    id: int,
    json: bool = typer.Option(False, "--json", "-j", help="Raw JSON output"),
    auto_retry: bool = typer.Option(
        False, "--auto-retry", help="Auto-retry on 429 rate limits with backoff"
    ),
) -> None:
    """List files within a torrent by ID."""
    _set_auto_retry(ctx, auto_retry)
    client = _get_client(ctx)
    data: dict[str, Any] = client.get(f"/torrents/mylist?id={id}")
    print_json_envelope(ctx, data, "torrents files", local_json=json)
    if _should_json(ctx, json) or _get_field(ctx):
        return
    item = data.get("data") if isinstance(data, dict) else data
    if not isinstance(item, dict):
        if not _is_quiet(ctx):
            print_panel(str(data), f"Torrent {id}")
        return
    file_list = item.get("files")
    if isinstance(file_list, list) and file_list:
        if not _is_quiet(ctx):
            print_table(
                file_list,
                f"Torrent {id} Files",
                columns=[
                    "id",
                    "short_name",
                    "size",
                    "mimetype",
                    "infected",
                ],
            )
    else:
        if not _is_quiet(ctx):
            print_panel("No files listed for this torrent.", f"Torrent {id}")


@app.command(
    help=(
        "POST /torrents/createtorrent — Create from magnet or file. "
        "Example: torbox torrents create --magnet 'magnet:?xt=...'"
    )
)
@handle_errors
def create(
    ctx: Context,
    magnet: str | None = None,
    file: str | None = None,
    name: str | None = typer.Option(None, "--name", help="Custom name for the torrent"),
    seed: int | None = typer.Option(
        None, "--seed", help="Seed option: 1=auto, 2=always, 3=never"
    ),
    json: bool = typer.Option(False, "--json", "-j", help="Raw JSON output"),
    dry_run: bool = typer.Option(
        False, "--dry-run", help="Show what would be sent without making the request"
    ),
    auto_retry: bool = typer.Option(
        False, "--auto-retry", help="Auto-retry on 429 rate limits with backoff"
    ),
) -> None:
    _set_auto_retry(ctx, auto_retry)
    client = _get_client(ctx)
    payload: dict[str, str | int] = {}
    if magnet:
        payload["magnet"] = magnet
    if name:
        payload["name"] = name
    if seed is not None:
        payload["seed"] = seed
    if file:
        path = Path(file)
        if not path.exists():
            raise typer.BadParameter(f"File not found: {file}")
        if dry_run_guard(
            ctx,
            "POST /torrents/createtorrent",
            payload={**payload, "file": file},
            dry_run=dry_run,
        ):
            return
        with path.open("rb") as fh:
            files = {"file": (path.name, fh, "application/x-bittorrent")}
            data: dict[str, Any] = client.post(
                "/torrents/createtorrent", data=payload, files=files
            )
    else:
        if not magnet:
            raise typer.BadParameter("Either --magnet or --file is required")
        if dry_run_guard(
            ctx, "POST /torrents/createtorrent", payload=payload, dry_run=dry_run
        ):
            return
        data = client.post("/torrents/createtorrent", data=payload)
    print_json_envelope(ctx, data, "torrents create", local_json=json)
    if _should_json(ctx, json) or _get_field(ctx):
        return
    if not _is_quiet(ctx):
        print_panel("Torrent created successfully.", "Created")


@app.command(
    help=(
        "POST /torrents/controltorrent — Control torrent (delete|pause|resume). "
        "Example: torbox torrents control 42 --operation delete --yes"
    )
)
@handle_errors
def control(
    ctx: Context,
    id: int | None = typer.Argument(
        None, help="Torrent ID (mutually exclusive with --all)"
    ),
    operation: str = typer.Option(None, "--operation", help="delete | pause | resume"),
    json: bool = typer.Option(False, "--json", "-j", help="Raw JSON output"),
    yes: bool = typer.Option(False, "--yes", "-y", help="Skip confirmation prompt"),
    all: bool = typer.Option(False, "--all", help="Apply to all torrents"),
    dry_run: bool = typer.Option(
        False, "--dry-run", help="Show what would be sent without making the request"
    ),
    auto_retry: bool = typer.Option(
        False, "--auto-retry", help="Auto-retry on 429 rate limits with backoff"
    ),
) -> None:
    _set_auto_retry(ctx, auto_retry)
    if not operation:
        raise typer.BadParameter("--operation is required")
    operation = validate_operation(operation)
    if not all and id is None:
        raise typer.BadParameter("Either provide an ID or use --all")
    if all and id is not None:
        raise typer.BadParameter("--all and ID are mutually exclusive")
    payload: dict[str, Any] = {"operation": operation}
    if all:
        payload["all"] = 1
    else:
        payload["torrent_id"] = id
    if dry_run_guard(
        ctx,
        "POST /torrents/controltorrent",
        payload=payload,
        dry_run=dry_run,
    ):
        return
    if all:
        if not confirm_bulk_destructive(operation, "torrent", yes):
            raise typer.Exit(code=0)
    else:
        assert id is not None
        if not confirm_destructive(operation, "torrent", id, yes):
            raise typer.Exit(code=0)
    client = _get_client(ctx)
    data: dict[str, Any] = client.post("/torrents/controltorrent", json=payload)
    print_json_envelope(ctx, data, "torrents control", local_json=json)
    if _should_json(ctx, json) or _get_field(ctx):
        return
    if not _is_quiet(ctx):
        print_panel(f"Operation '{operation}' completed successfully.", f"Torrent {id}")


@checkcached_app.command(
    name="hashes",
    help=(
        "GET|POST /torrents/checkcached — Check if hash(es) cached. "
        "Use --batch for many hashes (POST). "
        "Example: torbox torrents checkcached hashes a1b2c3d4"
    ),
)
@handle_errors
def checkcached_hashes(
    ctx: Context,
    hashes: list[str],
    json: bool = typer.Option(False, "--json", "-j", help="Raw JSON output"),
    batch: bool = typer.Option(
        False,
        "--batch",
        help="Accepted for compatibility: POST is the default",
    ),
    get: bool = typer.Option(
        False,
        "--get",
        help="Send one GET with comma-joined hashes (URL-limited, about 220)",
    ),
    auto_retry: bool = typer.Option(
        False, "--auto-retry", help="Auto-retry on 429 rate limits with backoff"
    ),
) -> None:
    _set_auto_retry(ctx, auto_retry)
    client = _get_client(ctx)
    hashes = split_hashes(hashes)
    # POST by default (#83): one GET query for every hash exceeded httpx's URL
    # limit at about 1870 hashes and an 8 KiB request line at about 300.
    if get:
        data: dict[str, Any] = client.get(
            "/torrents/checkcached",
            params={"hash": joined_hash_query(hashes, "torrents checkcached")},
        )
    else:
        data = client.post("/torrents/checkcached", json={"hashes": hashes})
    print_json_envelope(ctx, data, "torrents checkcached", local_json=json)
    if _should_json(ctx, json) or _get_field(ctx):
        return
    if not _is_quiet(ctx):
        item = data.get("data") if isinstance(data, dict) else data
        if isinstance(item, dict):
            print_dict_panel(item, "Cache Status")
        else:
            print_panel("Cache check completed.", "Check Cached")


@app.command(
    help=(
        "GET /torrents/requestdl — Request download link for file. "
        "Example: torbox torrents requestdl 42 1"
    )
)
@handle_errors
def requestdl(
    ctx: Context,
    id: int,
    file_id: int = typer.Argument(..., help="File ID within the torrent"),
    json: bool = typer.Option(False, "--json", "-j", help="Raw JSON output"),
    zip_link: bool = typer.Option(False, "--zip-link", help="Request a zip link"),
    user_ip: str | None = typer.Option(None, "--user-ip", help="User IP address"),
    redirect: bool = typer.Option(False, "--redirect", help="Return redirect link"),
    append_name: bool = typer.Option(
        False, "--append-name", help="Append filename to link"
    ),
    auto_retry: bool = typer.Option(
        False, "--auto-retry", help="Auto-retry on 429 rate limits with backoff"
    ),
) -> None:
    _set_auto_retry(ctx, auto_retry)
    client = _get_client(ctx)
    params: dict[str, str | int] = {
        "torrent_id": id,
        "file_id": file_id,
        "token": client.api_key,
    }
    if zip_link:
        params["zip_link"] = 1
    if user_ip:
        params["user_ip"] = user_ip
    if redirect:
        params["redirect"] = 1
    if append_name:
        params["append_name"] = 1
    data: dict[str, Any] = client.get("/torrents/requestdl", params=params)
    print_json_envelope(ctx, data, "torrents requestdl", local_json=json)
    if _should_json(ctx, json) or _get_field(ctx):
        return
    if not _is_quiet(ctx):
        item = data.get("data") if isinstance(data, dict) else data
        if isinstance(item, dict) and "link" in item:
            print_dict_panel(item, f"Download Link {id}/{file_id}")
        else:
            print_panel("Download link requested.", f"Request DL {id}/{file_id}")


@app.command(
    help=(
        "POST /torrents/magnettofile — Export .torrent file. "
        "Fetches the torrent hash, then downloads raw .torrent bytes. "
        "Example: torbox torrents export 42 --output file.torrent"
    )
)
@handle_errors
def export(
    ctx: Context,
    id: int,
    output: str | None = typer.Option(
        None, "--output", "-o", help="Output file path (default: stdout)"
    ),
    json: bool = typer.Option(False, "--json", "-j", help="Raw JSON output"),
    auto_retry: bool = typer.Option(
        False, "--auto-retry", help="Auto-retry on 429 rate limits with backoff"
    ),
) -> None:
    """Export a .torrent file by ID. Fetches hash first, then raw bytes."""
    _set_auto_retry(ctx, auto_retry)
    client = _get_client(ctx)
    # Step 1: get torrent hash from info endpoint.
    info_data: dict[str, Any] = client.get(f"/torrents/mylist?id={id}")
    item = info_data.get("data") if isinstance(info_data, dict) else info_data
    if not isinstance(item, dict):
        raise typer.BadParameter(f"Torrent {id} not found or invalid response")
    hash_val = item.get("hash")
    if not hash_val:
        raise typer.BadParameter(f"Torrent {id} has no hash available for export")
    magnet = f"magnet:?xt=urn:btih:{hash_val}"
    # Step 2: download raw .torrent bytes via magnet-to-file endpoint.
    resp = client.post_bytes("/torrents/magnettofile", json={"magnet": magnet})
    if _should_json(ctx, json) or _get_field(ctx):
        meta = {
            "success": True,
            "data": {
                "id": id,
                "hash": hash_val,
                "size": len(resp.content),
                "filename": output,
            },
        }
        print_json_envelope(ctx, meta, "torrents export", local_json=json)
        return
    if output:
        Path(output).write_bytes(resp.content)
        if not _is_quiet(ctx):
            print_panel(f"Saved {len(resp.content)} bytes to {output}", f"Export {id}")
    else:
        sys.stdout.buffer.write(resp.content)


@app.command(
    help=(
        "GET /torrents/exportdata — Export torrent magnet or .torrent file\n\n"
        "Example: torbox torrents exportdata 42 --type magnet\n"
        "         torbox torrents exportdata 42 --type file --output movie.torrent"
    )
)
@handle_errors
def exportdata(
    ctx: Context,
    id: int,
    type: str = typer.Option("magnet", "--type", help="Export type: magnet | file"),
    output: str | None = typer.Option(
        None,
        "--output",
        "-o",
        help="Output file path for --type file (default: stdout)",
    ),
    json: bool = typer.Option(False, "--json", "-j", help="Raw JSON output"),
    dry_run: bool = typer.Option(
        False, "--dry-run", help="Show what would be sent without making the request"
    ),
    auto_retry: bool = typer.Option(
        False, "--auto-retry", help="Auto-retry on 429 rate limits with backoff"
    ),
) -> None:
    """Export a torrent's magnet link or raw .torrent bytes by ID."""
    _set_auto_retry(ctx, auto_retry)
    type = type.lower()
    if type not in {"magnet", "file"}:
        raise typer.BadParameter("--type must be one of: magnet, file")
    if dry_run_guard(
        ctx,
        f"GET /torrents/exportdata?torrent_id={id}&type={type}",
        dry_run=dry_run,
    ):
        return
    client = _get_client(ctx)
    params: dict[str, str | int] = {"torrent_id": id, "type": type}
    resp = client.get_bytes("/torrents/exportdata", params=params)
    # The endpoint returns JSON for --type magnet and raw bytes for --type file.
    try:
        data: dict[str, Any] = resp.json()
    except ValueError:
        raw = resp.content
        if _should_json(ctx, json) or _get_field(ctx):
            meta = {
                "success": True,
                "data": {
                    "id": id,
                    "type": type,
                    "size": len(raw),
                    "filename": output,
                },
            }
            print_json_envelope(ctx, meta, "torrents exportdata", local_json=json)
            return
        if output:
            Path(output).write_bytes(raw)
            if not _is_quiet(ctx):
                print_panel(f"Saved {len(raw)} bytes to {output}", f"Export {id}")
        else:
            sys.stdout.buffer.write(raw)
        return
    print_json_envelope(ctx, data, "torrents exportdata", local_json=json)
    if _should_json(ctx, json) or _get_field(ctx):
        return
    if not _is_quiet(ctx):
        item = data.get("data") if isinstance(data, dict) else data
        if isinstance(item, dict):
            print_dict_panel(item, f"Export Data {id}")
        else:
            print_panel("Torrent export data retrieved.", f"Export {id}")


@app.command(
    help=(
        "POST /torrents/asynccreatetorrent — Create torrent asynchronously. "
        "Returns instantly; errors delivered via notifications. "
        "Example: torbox torrents async-create --magnet 'magnet:?xt=...'"
    )
)
@handle_errors
def async_create(
    ctx: Context,
    magnet: str | None = None,
    file: str | None = None,
    name: str | None = typer.Option(None, "--name", help="Custom name for the torrent"),
    seed: int | None = typer.Option(
        None, "--seed", help="Seed option: 1=auto, 2=always, 3=never"
    ),
    as_queued: bool = typer.Option(False, "--as-queued", help="Add as queued download"),
    add_only_if_cached: bool = typer.Option(
        False, "--add-only-if-cached", help="Only add if already cached"
    ),
    allow_zip: bool = typer.Option(
        False, "--allow-zip", help="Allow zip format for downloads"
    ),
    json: bool = typer.Option(False, "--json", "-j", help="Raw JSON output"),
    dry_run: bool = typer.Option(
        False, "--dry-run", help="Show what would be sent without making the request"
    ),
    auto_retry: bool = typer.Option(
        False, "--auto-retry", help="Auto-retry on 429 rate limits with backoff"
    ),
) -> None:
    _set_auto_retry(ctx, auto_retry)
    client = _get_client(ctx)
    payload: dict[str, str | int] = {}
    if magnet:
        payload["magnet"] = magnet
    if name:
        payload["name"] = name
    if seed is not None:
        payload["seed"] = seed
    if as_queued:
        payload["as_queued"] = 1
    if add_only_if_cached:
        payload["add_only_if_cached"] = 1
    if allow_zip:
        payload["allow_zip"] = 1
    if file:
        path = Path(file)
        if not path.exists():
            raise typer.BadParameter(f"File not found: {file}")
        if dry_run_guard(
            ctx,
            "POST /torrents/asynccreatetorrent",
            payload={**payload, "file": file},
            dry_run=dry_run,
        ):
            return
        with path.open("rb") as fh:
            files = {"file": (path.name, fh, "application/x-bittorrent")}
            data: dict[str, Any] = client.post(
                "/torrents/asynccreatetorrent", data=payload, files=files
            )
    else:
        if not magnet:
            raise typer.BadParameter("Either --magnet or --file is required")
        if dry_run_guard(
            ctx,
            "POST /torrents/asynccreatetorrent",
            payload=payload,
            dry_run=dry_run,
        ):
            return
        data = client.post("/torrents/asynccreatetorrent", data=payload)
    print_json_envelope(ctx, data, "torrents async-create", local_json=json)
    if _should_json(ctx, json) or _get_field(ctx):
        return
    if not _is_quiet(ctx):
        print_panel(
            "Async torrent creation submitted. Errors delivered via notifications.",
            "Async Created",
        )


@app.command(
    help=(
        "PUT /torrents/edittorrent — Edit a cached torrent. "
        "Example: torbox torrents edit 42 --name 'New Name' --tags 'linux,iso'"
    )
)
@handle_errors
def edit(
    ctx: Context,
    id: int,
    name: str | None = typer.Option(None, "--name", help="New name for the torrent"),
    tags: str | None = typer.Option(None, "--tags", help="Comma-separated tags"),
    alternative_hashes: str | None = typer.Option(
        None,
        "--alternative-hashes",
        help="Comma-separated alternative hashes",
    ),
    airlocked: bool | None = typer.Option(
        None,
        "--airlocked/--no-airlocked",
        help="Keep file in permanent storage (Airlock); --no-airlocked releases it",
    ),
    json: bool = typer.Option(False, "--json", "-j", help="Raw JSON output"),
    dry_run: bool = typer.Option(
        False,
        "--dry-run",
        help="Show what would be sent without making the request",
    ),
    auto_retry: bool = typer.Option(
        False, "--auto-retry", help="Auto-retry on 429 rate limits with backoff"
    ),
) -> None:
    _set_auto_retry(ctx, auto_retry)
    payload: dict[str, Any] = {"torrent_id": id}
    if name is not None:
        payload["name"] = name
    if tags is not None:
        payload["tags"] = [t.strip() for t in tags.split(",") if t.strip()]
    if alternative_hashes is not None:
        payload["alternative_hashes"] = [
            h.strip() for h in alternative_hashes.split(",") if h.strip()
        ]
    if airlocked is not None:
        payload["airlocked"] = airlocked
    if dry_run_guard(
        ctx,
        "PUT /torrents/edittorrent",
        payload=payload,
        dry_run=dry_run,
    ):
        return
    client = _get_client(ctx)
    data: dict[str, Any] = client.put("/torrents/edittorrent", json=payload)
    print_json_envelope(ctx, data, "torrents edit", local_json=json)
    if _should_json(ctx, json) or _get_field(ctx):
        return
    if not _is_quiet(ctx):
        print_panel(f"Torrent {id} edited successfully.", "Edited")


@app.command(
    help=(
        "GET|POST /torrents/torrentinfo — Look up torrent metadata\n\n"
        "Example: torbox torrents torrentinfo a1b2c3d4\n"
        "         torbox torrents torrentinfo --magnet 'magnet:?xt=urn:btih:...'"
    )
)
@handle_errors
def torrentinfo(
    ctx: Context,
    hash: str | None = typer.Argument(None, help="Infohash to look up"),
    magnet: str | None = typer.Option(None, "--magnet", help="Magnet link (uses POST)"),
    json: bool = typer.Option(False, "--json", "-j", help="Raw JSON output"),
    dry_run: bool = typer.Option(False, "--dry-run", help="Show what would be sent"),
    auto_retry: bool = typer.Option(
        False, "--auto-retry", help="Auto-retry on 429 rate limits with backoff"
    ),
) -> None:
    _set_auto_retry(ctx, auto_retry)
    client = _get_client(ctx)
    if magnet:
        payload = {"magnet": magnet}
        if dry_run_guard(
            ctx, "POST /torrents/torrentinfo", payload=payload, dry_run=dry_run
        ):
            return
        data: dict[str, Any] = client.post("/torrents/torrentinfo", data=payload)
    else:
        if not hash:
            raise typer.BadParameter("Either provide a hash or use --magnet")
        if dry_run_guard(
            ctx, f"GET /torrents/torrentinfo?hash={hash}", dry_run=dry_run
        ):
            return
        data = client.get("/torrents/torrentinfo", params={"hash": hash})
    print_json_envelope(ctx, data, "torrents torrentinfo", local_json=json)
    if _should_json(ctx, json) or _get_field(ctx):
        return
    if not _is_quiet(ctx):
        from torbox.formatters import print_dict_panel

        item = data.get("data") if isinstance(data, dict) else data
        if isinstance(item, dict):
            print_dict_panel(item, "Torrent Info")
        else:
            print_panel("Torrent info retrieved.", "Torrent Info")


app.add_typer(checkcached_app, name="checkcached")
