"""A failure must name the operation and offer a next step (#80).

The success envelope carried ``command`` all along, but the error envelope had
no command field, ``ClientError`` carried neither method nor endpoint, and a
configuration failure printed a bare message. Neither a person nor a script
reading the output could tell which operation failed or what to change.
"""

from __future__ import annotations

import json
import sys
from typing import Any

import httpx
import pytest
from typer.testing import CliRunner

from tests.conftest import strip_ansi
from torbox.cli import app
from torbox.client import TorBoxClient
from torbox.config import ConfigValidationError
from torbox.exceptions import ClientError, RateLimitError, ServerError
from torbox.formatters import print_error_json, print_human_error

runner = CliRunner()
# A closed loopback port: the connect fails immediately and the conftest network
# guard allows loopback, so the CLI sees a real connection error offline.
UNREACHABLE = "http://127.0.0.1:1"
_ENV = {
    "TORBOX_API_KEY": "dummy",
    "TORBOX_BASE_URL": UNREACHABLE,
    "TORBOX_RETRIES": "0",
}


def test_json_error_carries_the_command_and_the_endpoint(capsys: Any) -> None:
    exc = RateLimitError("Rate limited after 1 attempt.")
    exc.command = "torrents list"
    exc.endpoint = "GET /torrents/mylist"
    print_error_json(exc, command="torrents list")
    payload = json.loads(capsys.readouterr().err)
    assert payload["command"] == "torrents list"
    assert payload["endpoint"] == "GET /torrents/mylist"
    assert payload["success"] is False
    assert payload["exit_code"] == 4


def test_json_error_omits_an_endpoint_it_does_not_have(capsys: Any) -> None:
    """A configuration error has no endpoint; an empty field would be a lie."""
    print_error_json(
        ConfigValidationError("Config file not found"), command="config doctor"
    )
    payload = json.loads(capsys.readouterr().err)
    assert payload["command"] == "config doctor"
    assert "endpoint" not in payload


def test_a_failed_http_response_names_the_endpoint_and_drops_the_markup(
    httpx_mock: Any,
) -> None:
    """The raw body used to replace the diagnostic, HTML page included."""
    httpx_mock.add_response(
        url="https://api.torbox.app/v1/api/torrents/mylist",
        status_code=500,
        text="<html><body><h1>Internal Server Error</h1></body></html>",
    )
    client = TorBoxClient(api_key="dummy")
    with pytest.raises(ServerError) as excinfo:
        client.get("/torrents/mylist")
    assert excinfo.value.endpoint == "GET /torrents/mylist"
    assert "<html>" not in str(excinfo.value)
    assert str(excinfo.value)


def test_a_json_error_body_keeps_its_detail(httpx_mock: Any) -> None:
    """A structured error still reaches the user, shortened to one line."""
    httpx_mock.add_response(
        url="https://api.torbox.app/v1/api/torrents/mylist",
        status_code=500,
        json={"detail": "database is locked\n please retry"},
    )
    client = TorBoxClient(api_key="dummy")
    with pytest.raises(ServerError, match="database is locked please retry"):
        client.get("/torrents/mylist")


def test_a_network_failure_names_the_endpoint(httpx_mock: Any) -> None:
    httpx_mock.add_exception(httpx.ConnectError("connection refused"))
    client = TorBoxClient(api_key="dummy")
    client.retries = 0
    with pytest.raises(ClientError) as excinfo:
        client.get("/torrents/mylist")
    assert "GET /torrents/mylist" in str(excinfo.value)
    assert excinfo.value.endpoint == "GET /torrents/mylist"


@pytest.mark.parametrize(
    "exc, expected",
    [
        (ClientError("Request failed after 1 attempt"), "network"),
        (
            ConfigValidationError("Config file not found: /nope/config.env"),
            "config doctor",
        ),
    ],
)
def test_human_error_gives_every_class_a_next_step(
    exc: Exception, expected: str, capsys: Any
) -> None:
    print_human_error(exc, command="torrents list")
    text = strip_ansi(capsys.readouterr().err)
    assert "[torrents list]" in text
    assert expected in text


def test_the_cli_names_the_failing_command_in_json() -> None:
    result = runner.invoke(app, ["--json", "torrents", "list"], env=_ENV)
    assert result.exit_code == 1
    payload = json.loads(result.output.strip().splitlines()[-1])
    assert payload["success"] is False
    assert payload["command"] == "torrents list"
    assert "GET /torrents/mylist" in payload["endpoint"]


def test_the_cli_names_the_failing_command_in_human_mode() -> None:
    result = runner.invoke(app, ["torrents", "list"], env=_ENV)
    assert result.exit_code == 1
    text = strip_ansi(result.output)
    assert "[torrents list]" in text
    assert "GET /torrents/mylist" in text


def test_the_command_is_read_from_argv_outside_typers_context(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """``cli_entry`` runs after typer's context is gone; argv is the record."""
    from torbox.cli import _invoked_command

    monkeypatch.setattr(sys, "argv", ["torbox", "--json", "torrents", "list"])
    assert _invoked_command() == "torrents list"
    monkeypatch.setattr(sys, "argv", ["torbox", "user", "me", "--verbose"])
    assert _invoked_command() == "user me"
    monkeypatch.setattr(sys, "argv", ["torbox", "--version"])
    assert _invoked_command() is None
    monkeypatch.setattr(
        sys, "argv", ["torbox", "--api-key", "abc", "--config", "/x.env", "rss", "list"]
    )
    assert _invoked_command() == "rss list"


def test_a_public_200_that_reports_failure_is_a_failure(httpx_mock: Any) -> None:
    """Issue #98: only the authenticated path checked `success`.

    The public and optional-auth endpoints returned the API's `success: false`
    body as a result, so `user auth-device-token` printed "Device auth token
    retrieved." and exited 0 while the API had answered INVALID_DEVICE.
    """
    httpx_mock.add_response(
        url="https://api.torbox.app/v1/api/general/status",
        json={"success": False, "error": "DATABASE_ERROR", "detail": "down"},
    )
    client = TorBoxClient(api_key=None)
    with pytest.raises(ServerError) as excinfo:
        client.public_get("/general/status")
    assert excinfo.value.exit_code == 3
    assert excinfo.value.endpoint == "GET /general/status"
    assert "down" in str(excinfo.value)


def test_an_optional_auth_200_that_reports_failure_is_a_failure(
    httpx_mock: Any,
) -> None:
    """The optional-auth path used the same unchecked branch (issue #98)."""
    httpx_mock.add_response(
        url="https://api.torbox.app/v1/api/webdl/hosters",
        json={"success": False, "error": "UNKNOWN_ERROR", "detail": "nope"},
    )
    client = TorBoxClient(api_key="dummy")
    with pytest.raises(ServerError):
        client.optional_get("/webdl/hosters")


def test_the_cli_exits_nonzero_when_a_public_call_reports_failure(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The command must not print a success panel for an API failure (#98)."""
    import httpx as _httpx

    def _fake_request(self: Any, method: str, url: str, **kwargs: Any) -> Any:
        request = _httpx.Request(method, url)
        return _httpx.Response(
            200,
            json={"success": False, "error": "DATABASE_ERROR", "detail": "down"},
            request=request,
        )

    monkeypatch.setattr(_httpx.Client, "request", _fake_request)
    result = runner.invoke(app, ["--json", "general", "status"], env=_ENV)
    assert result.exit_code == 3
    payload = json.loads(result.stderr)
    assert payload["success"] is False
    assert payload["command"] == "general status"


def test_a_2xx_with_a_non_json_body_names_the_endpoint(httpx_mock: Any) -> None:
    """Issue #99: the raw JSONDecodeError carried no endpoint and no recovery."""
    httpx_mock.add_response(
        url="https://api.torbox.app/v1/api/torrents/mylist",
        status_code=200,
        headers={"content-type": "text/html"},
        text="<html><body>maintenance</body></html>",
    )
    client = TorBoxClient(api_key="dummy")
    with pytest.raises(ClientError) as excinfo:
        client.get("/torrents/mylist")
    message = str(excinfo.value)
    assert "GET /torrents/mylist" in message
    assert "text/html" in message
    assert "maintenance" in message
    assert excinfo.value.endpoint == "GET /torrents/mylist"


def test_the_cli_offers_a_recovery_for_a_non_json_body(monkeypatch: Any) -> None:
    import httpx as _httpx

    def _fake_request(self: Any, method: str, url: str, **kwargs: Any) -> Any:
        request = _httpx.Request(method, url)
        return _httpx.Response(
            200,
            text="<html>maintenance</html>",
            headers={"content-type": "text/html"},
            request=request,
        )

    monkeypatch.setattr(_httpx.Client, "request", _fake_request)
    result = runner.invoke(app, ["torrents", "list"], env=_ENV)
    assert result.exit_code == 1
    text = strip_ansi(result.output)
    assert "Request failed" in text
    assert "network" in text


def test_a_json_error_body_never_reaches_a_raw_export_file(
    httpx_mock: Any, tmp_path: Any
) -> None:
    """Issue #102: a 200 JSON error was written over the user's export.

    `torrents export` writes `resp.content` to disk, so an API error delivered
    with HTTP 200 replaced a real `.torrent` with
    `{"success":false,"error":"DOWNLOAD_TOO_LARGE",...}` and exited 0.
    """
    from torbox.config import DEFAULT_BASE_URL

    httpx_mock.add_response(
        url=f"{DEFAULT_BASE_URL}/torrents/mylist?id=42",
        json={"success": True, "data": {"hash": "a1b2c3d4"}},
    )
    httpx_mock.add_response(
        url=f"{DEFAULT_BASE_URL}/torrents/magnettofile",
        json={
            "success": False,
            "error": "DOWNLOAD_TOO_LARGE",
            "detail": "This download is too large for your plan",
        },
    )
    output = tmp_path / "movie.torrent"
    output.write_bytes(b"ORIGINAL")
    result = runner.invoke(
        app,
        ["torrents", "export", "42", "--output", str(output)],
        env={"TORBOX_API_KEY": "dummy"},
    )
    assert result.exit_code == 5, result.output
    assert output.read_bytes() == b"ORIGINAL", "the export clobbered the file"
