"""Shared helpers for all command modules to eliminate DRY violations."""

from __future__ import annotations

import sys
from typing import Any, cast
from urllib.parse import quote

import typer
from typer import Context

try:
    from typer._click.core import Context as _RuntimeContext
except ImportError:  # pragma: no cover - older typer re-exports click
    _RuntimeContext = Context  # type: ignore[misc]

from torbox.client import TorBoxClient
from torbox.exceptions import TorBoxError, ValidationError
from torbox.formatters import (
    format_envelope,
    print_error_json,
    print_human_error,
    print_json,
)

# typer 0.26+ vendors click and injects the runtime command context as a
# keyword argument; that object is ``typer._click.core.Context``, which is
# NOT the same class as ``typer.Context`` (``typer.models.Context``).
# Accept both so context detection works across CLI invocation and direct
# unit-test calls.
_CONTEXT_TYPES = (Context, _RuntimeContext)

_CLIENT_ATTR = "_torbox_client"


def _get_client(ctx: Context) -> TorBoxClient:
    """Create a TorBoxClient from CLI context options.

    The created client is cached on ``ctx.obj`` so that duration tracking
    can be read by ``print_json_envelope`` without requiring explicit
    plumbing through every command.
    """
    if ctx.obj and ctx.obj.get(_CLIENT_ATTR):
        client: object = ctx.obj[_CLIENT_ATTR]
        assert isinstance(client, TorBoxClient)
        return client
    client = TorBoxClient(
        api_key=ctx.obj.get("api_key") if ctx.obj else None,
        config_path=ctx.obj.get("config") if ctx.obj else None,
        profile=ctx.obj.get("profile") if ctx.obj else None,
        verbose=ctx.obj.get("verbose", False) if ctx.obj else False,
        auto_retry=ctx.obj.get("auto_retry", False) if ctx.obj else False,
    )
    if ctx.obj is not None:
        ctx.obj[_CLIENT_ATTR] = client
    # Ensure the underlying httpx.Client (and its connection pool) is closed
    # when the CLI context tears down, avoiding leaked sockets.
    call_on_close = getattr(ctx, "call_on_close", None)
    if callable(call_on_close):
        call_on_close(client.close)
    return client


def _should_json(ctx: Context, local_json: bool = False) -> bool:
    """Return True if JSON output is requested globally or locally."""
    if ctx.obj and ctx.obj.get("json"):
        return True
    return bool(local_json)


def _get_field(ctx: Context, local_field: str | None = None) -> str | None:
    """Return the field dot-path, preferring local override then global."""
    if local_field is not None:
        return local_field
    if ctx.obj:
        field = ctx.obj.get("field")
        return field if isinstance(field, str) else None
    return None


def _is_quiet(ctx: Context) -> bool:
    """Return True if --quiet is enabled."""
    if ctx.obj:
        return bool(ctx.obj.get("quiet", False))
    return False


def _is_compact(ctx: Context) -> bool:
    """Return True if --compact is enabled."""
    if ctx.obj:
        return bool(ctx.obj.get("compact", False))
    return False


def _is_verbose(ctx: Context) -> bool:
    """Return True if --verbose is enabled."""
    if ctx.obj:
        return bool(ctx.obj.get("verbose", False))
    return False


def _set_auto_retry(ctx: Context, auto_retry: bool) -> None:
    """Set auto-retry flag on context if enabled."""
    if auto_retry and ctx.obj is not None:
        ctx.obj["auto_retry"] = True


_SECRET_KEY_NAMES = {
    "token",
    "refresh_token",
    "password",
    "passphrase",
    "secret",
    "api_key",
    "apikey",
    "authorization",
}
_SECRET_KEY_SUFFIXES = (
    "_token",
    "_password",
    "_secret",
    "_key",
    "_apikey",
)
_REDACTED = "<redacted>"


def _is_secret_key(key: str) -> bool:
    """Return True if a payload key carries credential material."""
    normalized = key.lower().replace("-", "_")
    if normalized in _SECRET_KEY_NAMES:
        return True
    return any(normalized.endswith(suffix) for suffix in _SECRET_KEY_SUFFIXES)


def redact_secrets(value: Any) -> Any:
    """Recursively replace secret values with a redaction marker.

    Walks nested dicts and lists so payloads that embed credentials in
    sub-objects are protected too. Non-secret values are returned as-is.
    """
    if isinstance(value, dict):
        return {
            key: _REDACTED if _is_secret_key(str(key)) else redact_secrets(item)
            for key, item in value.items()
        }
    if isinstance(value, list):
        return [redact_secrets(item) for item in value]
    return value


def dry_run_guard(
    ctx: Context,
    action: str,
    payload: dict[str, Any] | None = None,
    dry_run: bool = False,
) -> bool:
    """If --dry-run is enabled, print what would be done and return True.

    Callers should skip the actual request when this returns True.
    Secret-bearing payload keys (tokens, passwords, api keys) are
    redacted before printing so credentials never reach stdout.
    """
    if dry_run:
        print(f"[dry-run] {action}")
        if payload:
            print(f"[dry-run] payload: {redact_secrets(payload)}")
        return True
    return False


def validate_operation(operation: str) -> str:
    """Validate and normalize a control operation."""
    allowed = {"delete", "pause", "resume"}
    op = operation.lower()
    if op not in allowed:
        raise typer.BadParameter(
            f"operation must be one of: {', '.join(sorted(allowed))}"
        )
    return op


def validate_stream_type(type: str) -> str:
    """Validate and normalize a stream type."""
    allowed = {"torrent", "usenet", "webdownload"}
    t = type.lower()
    if t not in allowed:
        raise typer.BadParameter(f"type must be one of: {', '.join(sorted(allowed))}")
    return t


def confirm_destructive(operation: str, resource: str, id: int, yes: bool) -> bool:
    """Prompt for confirmation on destructive operations unless --yes is given."""
    if operation != "delete" or yes:
        return True
    prompt = f"Are you sure you want to delete {resource} {id}? [y/N]: "
    answer = input(prompt).strip().lower()
    return answer in {"y", "yes"}


def split_hashes(hashes: list[str]) -> list[str]:
    """Split comma-separated hash arguments into individual hashes (#91).

    The documented example is `torbox webdl checkcached a1b2c3d4,e5f6`: one
    argument holding two hashes. The old GET form joined the list with commas
    again and happened to work, while the POST form sent the pair as one
    malformed hash, so the second hash was never checked.
    """
    return [part.strip() for item in hashes for part in item.split(",") if part.strip()]


# Nginx ships `large_client_header_buffers 4 8k` by default and httpx refuses a
# URL past 65536 bytes, so a GET query has to stay well under 8 KiB to work
# behind a typical edge (issue #83).
MAX_HASH_GET_QUERY_BYTES = 8000


def joined_hash_query(hashes: list[str], command: str) -> str:
    """Join hashes for a GET query, refusing one no server will accept (#83).

    The GET form sends every hash in the URL: 35 bytes each, so a large list
    produced an ``InvalidURL`` from httpx or an HTTP 414 from the edge, and the
    error named neither the cause nor the fix.
    """
    query = ",".join(hashes)
    # Measure the query as it goes on the wire: httpx percent-encodes each
    # comma as `%2C`, so counting the raw separators under-reported a 240-hash
    # request by more than 500 bytes and it still crossed an 8 KiB limit (#105).
    encoded = quote(query, safe="")
    if len(encoded) > MAX_HASH_GET_QUERY_BYTES:
        raise ValidationError(
            f"--get with {len(hashes)} hashes builds a {len(encoded)}-byte "
            f"encoded query, over the {MAX_HASH_GET_QUERY_BYTES}-byte GET limit; "
            f"drop --get to send them by POST ({command})"
        )
    return query


def confirm_bulk_destructive(operation: str, resource: str, yes: bool) -> bool:
    """Prompt for confirmation on bulk destructive operations unless --yes."""
    if operation != "delete" or yes:
        return True
    prompt = (
        f"Are you sure you want to delete ALL {resource}s? "
        "This cannot be undone. [y/N]: "
    )
    try:
        answer = input(prompt).strip().lower()
    except (EOFError, KeyboardInterrupt):
        return False
    return answer in {"y", "yes"}


def _print_error_json(exc: Any, command: str | None = None) -> None:
    """Print a JSON error payload including the exit_code and the command."""
    print_error_json(exc, command=command)


def _command_name(ctx: Context | None) -> str | None:
    """Return ``"torrents list"`` for the running command, without the binary."""
    if ctx is None:
        return None
    path = str(getattr(ctx, "command_path", "") or "")
    parts = path.split()
    return " ".join(parts[1:]) if len(parts) > 1 else None


def _command_context(args: tuple[Any, ...], kwargs: dict[str, Any]) -> Context | None:
    """Return the typer Context passed to a wrapped command, if any.

    typer injects the context as a keyword argument at runtime
    (``typer._click.core.Context``); direct unit-test invocation may pass
    ``typer.Context`` positionally. Both expose ``.obj`` for CLI options.
    """
    for value in (*args, *kwargs.values()):
        if isinstance(value, _CONTEXT_TYPES):
            return cast(Context, value)
    return None


def handle_errors(func: Any) -> Any:
    """Decorator that catches TorBoxError and exits with typed codes.

    Works for commands that receive a typer.Context as the first argument.
    """
    import functools

    @functools.wraps(func)
    def wrapper(*args: Any, **kwargs: Any) -> Any:
        ctx = _command_context(args, kwargs)
        try:
            return func(*args, **kwargs)
        except TorBoxError as exc:
            # Name the operation that failed (#80): the success envelope has
            # always carried it, and a bare error left the caller guessing.
            command = _command_name(ctx)
            if command and not exc.command:
                exc.command = command
            # Honor the global --json flag (ctx.obj) or the command's own
            # local --json option (passed as a keyword by typer).
            local_json = bool(kwargs.get("json", False))
            if ctx is not None and (_should_json(ctx, local_json) or _get_field(ctx)):
                _print_error_json(exc, command=command)
            else:
                verbose = (
                    ctx is not None and bool(ctx.obj.get("verbose", False))
                    if ctx and ctx.obj
                    else False
                )
                print_human_error(exc, verbose=verbose, command=command)
            raise typer.Exit(code=exc.exit_code)

    return wrapper


def print_json_envelope(
    ctx: Context,
    data: Any,
    command: str,
    duration_ms: float = 0.0,
    local_json: bool = False,
    field: str | None = None,
) -> None:
    """Print API data wrapped in normalized JSON envelope.

    Respects --field and --compact. Raises typer.Exit(code=1) when a
    --field path is missing from a read-only response. When the response
    follows a mutating request the write is already committed, so a missing
    field only warns on stderr and the command still exits 0 (#64).

    If ``duration_ms`` is 0.0 (the default), the method will attempt to
    read the actual request duration from the cached client on
    ``ctx.obj`` (set by ``_get_client``).
    """
    use_json = _should_json(ctx, local_json)
    fld = field if field is not None else _get_field(ctx)
    compact = _is_compact(ctx)
    verbose = _is_verbose(ctx)
    if not use_json and not fld:
        return
    cached_client: TorBoxClient | None = (
        ctx.obj.get(_CLIENT_ATTR) if ctx.obj is not None else None
    )
    if not duration_ms and cached_client is not None:
        duration_ms = cached_client.last_request_duration_ms
    envelope = format_envelope(data, command, duration_ms=duration_ms)
    ok = print_json(envelope, field=fld, compact=compact, verbose=verbose)
    if not ok:
        # The requested path is absent. For a read that is a usage error. For a
        # mutation the write is already committed, so a nonzero exit would make
        # retrying scripts write twice (#64): report the miss on stderr and
        # keep the exit status a success.
        if cached_client is not None and cached_client.last_request_mutates:
            print(
                f"[warn] --field {fld!r} was not in the response; "
                f"{command} was already applied server-side, so exiting 0",
                file=sys.stderr,
            )
            return
        raise typer.Exit(code=1)
