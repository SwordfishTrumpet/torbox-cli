"""Usenet commands: list, create, control, requestdl."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import typer
from typer import Context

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

app = typer.Typer(help="Usenet management commands")


@app.command(
    name="list",
    help=(
        "GET /usenet/mylist — List all usenet downloads. "
        "Example: torbox usenet list --limit 50"
    ),
)
@handle_errors
def list_usenet(
    ctx: Context,
    json: bool = typer.Option(False, "--json", "-j", help="Raw JSON output"),
    offset: int = typer.Option(0, "--offset", help="Pagination offset"),
    limit: int = typer.Option(1000, "--limit", help="Pagination limit"),
    auto_retry: bool = typer.Option(
        False, "--auto-retry", help="Auto-retry on 429 rate limits with backoff"
    ),
) -> None:
    _set_auto_retry(ctx, auto_retry)
    client = _get_client(ctx)
    params: dict[str, str | int] = {"offset": offset, "limit": limit}
    data: dict[str, Any] = client.get("/usenet/mylist", params=params)
    print_json_envelope(ctx, data, "usenet list", local_json=json)
    if _should_json(ctx, json) or _get_field(ctx):
        return
    else:
        if isinstance(data.get("data"), list):
            if not _is_quiet(ctx):
                # Field names follow the live response (GetUsenetListOkResponseData
                # in the official SDK): 34 keys per item render unreadable.
                print_table(
                    data["data"],
                    "Usenet Downloads",
                    columns=[
                        "id",
                        "name",
                        "size",
                        "download_state",
                        "progress",
                        "download_speed",
                        "eta",
                    ],
                )
        elif not _is_quiet(ctx):
            print("Usenet list: OK")


@app.command(
    help=(
        "POST /usenet/createusenetdownload — Create usenet download from NZB. "
        "Example: torbox usenet create 'https://example.com/file.nzb'"
    )
)
@handle_errors
def create(
    ctx: Context,
    nzb: str,
    name: str | None = typer.Option(
        None, "--name", help="Custom name for the download"
    ),
    password: str | None = typer.Option(
        None, "--password", help="Password if required"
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
    # API schema expects "link" (not "nzb") for the NZB URL.
    payload: dict[str, str] = {"link": nzb}
    if name:
        payload["name"] = name
    if password:
        payload["password"] = password
    if dry_run_guard(
        ctx, "POST /usenet/createusenetdownload", payload=payload, dry_run=dry_run
    ):
        return
    data: dict[str, Any] = client.post("/usenet/createusenetdownload", data=payload)
    print_json_envelope(ctx, data, "usenet create", local_json=json)
    if _should_json(ctx, json) or _get_field(ctx):
        return
    elif not _is_quiet(ctx):
        print_panel("Usenet download created successfully.", "Created")


@app.command(
    help=(
        "POST /usenet/asynccreateusenetdownload — Create usenet download "
        "asynchronously. Returns instantly; errors delivered via notifications. "
        "Example: torbox usenet async-create 'https://example.com/file.nzb'"
    )
)
@handle_errors
def async_create(
    ctx: Context,
    link: str | None = typer.Argument(
        None, help="NZB link or URL (mutually exclusive with --file)"
    ),
    file: str | None = None,
    name: str | None = typer.Option(
        None, "--name", help="Custom name for the download"
    ),
    password: str | None = typer.Option(
        None, "--password", help="Password if required"
    ),
    post_processing: int | None = typer.Option(
        None, "--post-processing", help="Post-processing option for the usenet client"
    ),
    as_queued: bool = typer.Option(False, "--as-queued", help="Add as queued download"),
    add_only_if_cached: bool = typer.Option(
        False, "--add-only-if-cached", help="Only add if already cached"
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
    if link:
        payload["link"] = link
    if name:
        payload["name"] = name
    if password:
        payload["password"] = password
    if post_processing is not None:
        payload["post_processing"] = post_processing
    if as_queued:
        payload["as_queued"] = 1
    if add_only_if_cached:
        payload["add_only_if_cached"] = 1
    if file:
        path = Path(file)
        if not path.exists():
            raise typer.BadParameter(f"File not found: {file}")
        if dry_run_guard(
            ctx,
            "POST /usenet/asynccreateusenetdownload",
            payload={**payload, "file": file},
            dry_run=dry_run,
        ):
            return
        with path.open("rb") as fh:
            files = {"file": (path.name, fh, "application/x-nzb")}
            data: dict[str, Any] = client.post(
                "/usenet/asynccreateusenetdownload", data=payload, files=files
            )
    else:
        if not link:
            raise typer.BadParameter("Either a link or --file is required")
        if dry_run_guard(
            ctx,
            "POST /usenet/asynccreateusenetdownload",
            payload=payload,
            dry_run=dry_run,
        ):
            return
        data = client.post("/usenet/asynccreateusenetdownload", data=payload)
    print_json_envelope(ctx, data, "usenet async-create", local_json=json)
    if _should_json(ctx, json) or _get_field(ctx):
        return
    elif not _is_quiet(ctx):
        print_panel(
            "Async usenet download creation submitted. "
            "Errors delivered via notifications.",
            "Async Created",
        )


@app.command(
    help=(
        "POST /usenet/controlusenetdownload — Control usenet (delete|pause|resume). "
        "Example: torbox usenet control 10 --operation delete --yes"
    )
)
@handle_errors
def control(
    ctx: Context,
    id: int | None = typer.Argument(
        None, help="Usenet download ID (mutually exclusive with --all)"
    ),
    operation: str = typer.Option(None, "--operation", help="delete | pause | resume"),
    json: bool = typer.Option(False, "--json", "-j", help="Raw JSON output"),
    yes: bool = typer.Option(False, "--yes", "-y", help="Skip confirmation prompt"),
    all: bool = typer.Option(False, "--all", help="Apply to all usenet downloads"),
    dry_run: bool = typer.Option(
        False, "--dry-run", help="Show request payload and exit"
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
        payload["usenet_id"] = id
    if dry_run_guard(
        ctx,
        "POST /usenet/controlusenetdownload",
        payload=payload,
        dry_run=dry_run,
    ):
        return
    if all:
        if not confirm_bulk_destructive(operation, "usenet download", yes):
            raise typer.Exit(code=0)
    else:
        assert id is not None
        if not confirm_destructive(operation, "usenet download", id, yes):
            raise typer.Exit(code=0)
    client = _get_client(ctx)
    data: dict[str, Any] = client.post("/usenet/controlusenetdownload", json=payload)
    print_json_envelope(ctx, data, "usenet control", local_json=json)
    if _should_json(ctx, json) or _get_field(ctx):
        return
    elif not _is_quiet(ctx):
        print_panel(f"Operation '{operation}' completed successfully.", f"Usenet {id}")


@app.command(
    help=(
        "POST /usenet/nzbtofile — Export .nzb file. "
        "Fetches the usenet download info, then downloads raw .nzb bytes. "
        "Example: torbox usenet export 10 --output file.nzb"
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
    """Export a .nzb file by ID. Fetches info first, then raw bytes."""
    _set_auto_retry(ctx, auto_retry)
    import sys
    from pathlib import Path

    client = _get_client(ctx)
    # Step 1: get usenet download info.
    info_data: dict[str, Any] = client.get(f"/usenet/mylist?id={id}")
    item = info_data.get("data") if isinstance(info_data, dict) else info_data
    if not isinstance(item, dict):
        raise typer.BadParameter(f"Usenet download {id} not found or invalid response")
    # Step 2: download raw .nzb bytes via nzb-to-file endpoint.
    resp = client.post_bytes("/usenet/nzbtofile", json={"usenet_id": id})
    if _should_json(ctx, json) or _get_field(ctx):
        meta = {
            "success": True,
            "data": {
                "id": id,
                "size": len(resp.content),
                "filename": output,
            },
        }
        print_json_envelope(ctx, meta, "usenet export", local_json=json)
        return
    if output:
        Path(output).write_bytes(resp.content)
        if not _is_quiet(ctx):
            print_panel(f"Saved {len(resp.content)} bytes to {output}", f"Export {id}")
    else:
        sys.stdout.buffer.write(resp.content)


@app.command(
    help=(
        "GET /usenet/requestdl — Request download link for usenet file. "
        "Example: torbox usenet requestdl 10 1"
    ),
)
@handle_errors
def requestdl(
    ctx: Context,
    id: int,
    file_id: int = typer.Argument(..., help="File ID within the usenet download"),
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
        "usenet_id": id,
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
    data: dict[str, Any] = client.get("/usenet/requestdl", params=params)
    print_json_envelope(ctx, data, "usenet requestdl", local_json=json)
    if _should_json(ctx, json) or _get_field(ctx):
        return
    elif not _is_quiet(ctx):
        print_panel("Download link requested.", f"Request DL {id}/{file_id}")


@app.command(
    help=(
        "PUT /usenet/editusenetdownload — Edit cached usenet download metadata. "
        "Example: torbox usenet edit 5 --name 'My Movie' --tags action,hd"
    )
)
@handle_errors
def edit(
    ctx: Context,
    id: int,
    name: str | None = typer.Option(None, "--name", help="New name for the download"),
    tags: str | None = typer.Option(None, "--tags", help="Comma-separated tags"),
    alternative_hashes: str | None = typer.Option(
        None, "--alternative-hashes", help="Comma-separated alternative hashes"
    ),
    airlocked: bool | None = typer.Option(
        None,
        "--airlocked/--no-airlocked",
        help="Keep file in permanent storage (Airlock); --no-airlocked releases it",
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
    payload: dict[str, str | int | bool | list[str]] = {"usenet_download_id": id}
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
        ctx, "PUT /usenet/editusenetdownload", payload=payload, dry_run=dry_run
    ):
        return
    client = _get_client(ctx)
    data: dict[str, Any] = client.put("/usenet/editusenetdownload", json=payload)
    print_json_envelope(ctx, data, "usenet edit", local_json=json)
    if _should_json(ctx, json) or _get_field(ctx):
        return
    elif not _is_quiet(ctx):
        print_panel("Usenet download edited successfully.", f"Usenet {id}")


@app.command(
    help=(
        "GET|POST /usenet/checkcached — Check if usenet hash(es) are cached. "
        "Use --get for quick single-hash checks via query params. "
        "Example: torbox usenet checkcached a1b2c3d4 e5f6g7h8 --list-files"
    )
)
@handle_errors
def checkcached(
    ctx: Context,
    hashes: list[str],
    json: bool = typer.Option(False, "--json", "-j", help="Raw JSON output"),
    format: str | None = typer.Option(
        None, "--format", help="Response format (object | list)"
    ),
    list_files: bool = typer.Option(
        False, "--list-files", help="Include file details in result"
    ),
    get: bool = typer.Option(
        False,
        "--get",
        help="Use GET with comma-joined hash query param (URL-limited)",
    ),
    auto_retry: bool = typer.Option(
        False, "--auto-retry", help="Auto-retry on 429 rate limits with backoff"
    ),
) -> None:
    _set_auto_retry(ctx, auto_retry)
    client = _get_client(ctx)
    hashes = split_hashes(hashes)
    params: dict[str, str | int] = {}
    if format:
        params["format"] = format
    if list_files:
        params["list_files"] = 1
    if get:
        # The GET form has a URL limit like the other two commands; without the
        # guard a large list failed inside httpx with no message (#100).
        params["hash"] = joined_hash_query(hashes, "usenet checkcached")
        data: dict[str, Any] = client.get("/usenet/checkcached", params=params)
    else:
        data = client.post(
            "/usenet/checkcached", json={"hashes": list(hashes)}, params=params
        )
    print_json_envelope(ctx, data, "usenet checkcached", local_json=json)
    if _should_json(ctx, json) or _get_field(ctx):
        return
    if not _is_quiet(ctx):
        item = data.get("data") if isinstance(data, dict) else data
        if isinstance(item, dict):
            print_dict_panel(item, "Cache Status")
        else:
            print_panel("Cache check completed.", "Check Cached")
