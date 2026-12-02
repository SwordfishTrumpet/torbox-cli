"""Config commands: doctor, inspect config resolution."""

from __future__ import annotations

import json as _json_module
import os
import sys
from pathlib import Path
from typing import Any

import typer
from typer import Context

from torbox.commands._helpers import (
    _get_field,
    handle_errors,
    print_json_envelope,
)
from torbox.config import ConfigValidationError, load_config
from torbox.formatters import format_envelope, print_dict_panel

app = typer.Typer(help="Configuration inspection and diagnostics")


def _resolve_config_sources(config_path: str | None = None) -> list[dict[str, Any]]:
    """Inspect the config resolution order and report what was found."""
    sources: list[dict[str, Any]] = []

    # 1. CLI override
    sources.append(
        {
            "source": "CLI --api-key",
            "present": False,
            "value": None,
        }
    )

    # 2. Env var
    env_key = os.getenv("TORBOX_API_KEY")
    sources.append(
        {
            "source": "TORBOX_API_KEY env var",
            "present": bool(env_key),
            "value": "***" if env_key else None,
        }
    )

    # 3. .env in cwd
    cwd_dotenv = Path.cwd() / ".env"
    sources.append(
        {
            "source": f".env in CWD ({cwd_dotenv})",
            "present": cwd_dotenv.exists(),
            "value": None,
        }
    )

    # 4. Custom config file
    if config_path:
        custom = Path(config_path)
        sources.append(
            {
                "source": f"Custom --config ({custom})",
                "present": custom.exists(),
                "value": None,
            }
        )

    # 5. XDG config
    xdg = Path.home() / ".config" / "torbox-cli" / "config.env"
    sources.append(
        {
            "source": f"XDG config ({xdg})",
            "present": xdg.exists(),
            "value": None,
        }
    )

    # 6. Legacy fallback
    legacy = Path.home() / ".torbox-cli.env"
    sources.append(
        {
            "source": f"Legacy config ({legacy})",
            "present": legacy.exists(),
            "value": None,
        }
    )

    return sources


@app.command(
    help=(
        "Inspect config resolution order and effective values. "
        "Example: torbox config doctor --json"
    )
)
@handle_errors
def doctor(
    ctx: Context,
    json: bool = typer.Option(False, "--json", "-j", help="Raw JSON output"),
) -> None:
    """Show how configuration is resolved and what the effective values are."""
    config_path = ctx.obj.get("config") if ctx.obj else None
    profile = ctx.obj.get("profile") if ctx.obj else None
    # The CLI --api-key flag is the highest-priority source, so it is passed to
    # load_config: otherwise the effective values disagree with the source list,
    # which reports the flag as present (issue #56).
    api_key_override = ctx.obj.get("api_key") if ctx.obj else None
    failure: str | None = None
    try:
        cfg = load_config(
            api_key_override=api_key_override,
            config_path=config_path,
            profile=profile,
        )
    except ConfigValidationError as exc:
        # Every other command's advice for a configuration failure is "run
        # config doctor", so doctor has to survive the error it is asked to
        # diagnose instead of dying with the same message (#96).
        failure = str(exc)
        cfg = {"api_key": None, "base_url": None, "timeout": None, "retries": None}
    sources = _resolve_config_sources(config_path)

    # Mark CLI override if present
    if api_key_override:
        sources[0]["present"] = True
        sources[0]["value"] = "***"

    effective = {
        "api_key": "***" if cfg["api_key"] else None,
        "base_url": cfg["base_url"],
        "timeout": cfg["timeout"],
        "retries": cfg["retries"],
        "profile": profile,
    }

    data = {
        "success": failure is None,
        "sources": sources,
        "effective": effective,
        "error": failure,
    }

    if failure is not None:
        # The envelope has to stay machine-readable and honest: a command that
        # exits 1 is not a success (#96).
        use_json = (
            bool(ctx.obj and ctx.obj.get("json")) or json or bool(_get_field(ctx))
        )
        if use_json:
            # An error envelope goes to stderr like every other failure in this
            # CLI (#80), so a script parsing stdout is not fed a half-report.
            envelope = format_envelope(
                data,
                "config doctor",
                success=False,
                error="ConfigValidationError",
                detail=failure,
                exit_code=1,
            )
            print(_json_module.dumps(envelope), file=sys.stderr)
        else:
            _print_sources(sources, profile)
            print(f"\nConfiguration error: {failure}")
            print(
                "Fix or unset that value and re-run `torbox config doctor`; "
                "the source list above shows which file supplied it."
            )
        raise typer.Exit(code=1)

    print_json_envelope(ctx, data, "config doctor", local_json=json)
    if (ctx.obj and ctx.obj.get("json")) or json or _get_field(ctx):
        return
    _print_sources(sources, profile)
    print("\nEffective Values:")
    print_dict_panel(effective, "Effective Config")


def _print_sources(sources: list[dict[str, Any]], profile: str | None) -> None:
    """Print the resolution order, which is the diagnostic doctor exists for."""
    print("Config Resolution Order:\n")
    for src in sources:
        status = "✓" if src["present"] else "✗"
        print(f"  [{status}] {src['source']}")
    if profile:
        print(f"\nActive Profile: {profile}")
