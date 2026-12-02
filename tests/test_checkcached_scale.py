"""Large hash lists must not break ``checkcached`` (#83).

Both commands joined every hash into one GET query, which grows 35 bytes per
hash. At about 300 hashes the request line passed the 8 KiB an nginx edge
accepts by default and the server answered 414; at about 1870 it passed httpx's
65536-byte URL limit and the command exited with httpx's own ``InvalidURL``
without checking a single hash. ``usenet checkcached`` had always used POST.
"""

from __future__ import annotations

import json
from typing import Any

from typer.testing import CliRunner

from tests.conftest import strip_ansi
from torbox.cli import app
from torbox.commands._helpers import MAX_HASH_GET_QUERY_BYTES

runner = CliRunner()
_ENV = {"TORBOX_API_KEY": "dummy"}
# A hash file of the size the probe used: past the URL limit and past an 8 KiB
# request line.
MANY_HASHES = [f"{index:032x}" for index in range(1900)]


def _invoke(command: list[str], hashes: list[str]) -> Any:
    return runner.invoke(app, [*command, *hashes, "--json"], env=_ENV)


def test_webdl_checkcached_checks_1900_hashes_by_default(httpx_mock: Any) -> None:
    """The default path sends the hashes in the body, so there is no URL limit."""
    httpx_mock.add_response(
        url="https://api.torbox.app/v1/api/webdl/checkcached",
        json={"success": True, "data": []},
    )
    result = _invoke(["webdl", "checkcached"], MANY_HASHES)
    assert result.exit_code == 0, result.output
    request = httpx_mock.get_requests()[0]
    assert request.method == "POST"
    assert len(json.loads(request.content)["hashes"]) == len(MANY_HASHES)
    assert len(str(request.url)) < MAX_HASH_GET_QUERY_BYTES


def test_torrents_checkcached_checks_1900_hashes_by_default(httpx_mock: Any) -> None:
    httpx_mock.add_response(
        url="https://api.torbox.app/v1/api/torrents/checkcached",
        json={"success": True, "data": []},
    )
    result = _invoke(["torrents", "checkcached", "hashes"], MANY_HASHES)
    assert result.exit_code == 0, result.output
    assert httpx_mock.get_requests()[0].method == "POST"


def test_the_get_opt_in_refuses_a_query_no_server_accepts(httpx_mock: Any) -> None:
    """``--get`` stays available for small lists and explains its own limit."""
    result = runner.invoke(
        app,
        ["webdl", "checkcached", *MANY_HASHES, "--get", "--json"],
        env=_ENV,
    )
    assert result.exit_code == 1
    assert httpx_mock.get_requests() == [], (
        "an oversized GET was sent anyway, so the failure is httpx's again"
    )
    text = strip_ansi(result.output)
    assert "over the 8000-byte GET limit" in text
    assert "drop --get" in text


def test_a_small_list_still_fits_a_get_query(httpx_mock: Any) -> None:
    """The opt-in is not broken for the lists it can carry."""
    hashes = [f"{index:032x}" for index in range(20)]
    httpx_mock.add_response(
        url=(
            "https://api.torbox.app/v1/api/webdl/checkcached?hash=" + ",".join(hashes)
        ),
        json={"success": True, "data": []},
    )
    result = runner.invoke(
        app, ["webdl", "checkcached", *hashes, "--get", "--json"], env=_ENV
    )
    assert result.exit_code == 0, result.output
    request = httpx_mock.get_requests()[0]
    assert request.method == "GET"
    assert f"hash={hashes[0]}" in str(request.url)


def test_a_comma_separated_argument_is_split_into_hashes(httpx_mock: Any) -> None:
    """Issue #91: the documented input is one argument holding two hashes.

    `torbox webdl checkcached a1b2c3d4,e5f6` was POSTed as one array item
    `["a1b2c3d4,e5f6"]`, so the second hash was never checked.
    """
    httpx_mock.add_response(
        url="https://api.torbox.app/v1/api/webdl/checkcached",
        json={"success": True, "data": []},
    )
    result = runner.invoke(
        app, ["webdl", "checkcached", "a1b2c3d4,e5f6", "--json"], env=_ENV
    )
    assert result.exit_code == 0, result.output
    request = httpx_mock.get_requests()[0]
    assert request.method == "POST"
    assert json.loads(request.content)["hashes"] == ["a1b2c3d4", "e5f6"]


def test_comma_separated_arguments_split_on_every_command(httpx_mock: Any) -> None:
    """The three checkcached commands reach the API the same way (#91)."""
    httpx_mock.add_response(
        url="https://api.torbox.app/v1/api/torrents/checkcached",
        json={"success": True, "data": []},
    )
    result = runner.invoke(
        app, ["torrents", "checkcached", "hashes", "aa,bb", "--json"], env=_ENV
    )
    assert result.exit_code == 0, result.output
    assert json.loads(httpx_mock.get_requests()[0].content)["hashes"] == ["aa", "bb"]


def test_usenet_checkcached_get_refuses_an_oversized_query(httpx_mock: Any) -> None:
    """Issue #100: usenet's GET opt-in had no guard while the other two did.

    1900 hashes built a 77899-byte query and failed inside httpx with an empty
    message, and 300 hashes still produced a request line over an 8 KiB edge.
    """
    result = runner.invoke(
        app, ["usenet", "checkcached", *MANY_HASHES, "--get", "--json"], env=_ENV
    )
    assert result.exit_code == 1
    assert httpx_mock.get_requests() == []
    assert "over the 8000-byte GET limit" in strip_ansi(result.output)


def test_usenet_checkcached_defaults_to_post(httpx_mock: Any) -> None:
    httpx_mock.add_response(
        url="https://api.torbox.app/v1/api/usenet/checkcached",
        json={"success": True, "data": []},
    )
    result = runner.invoke(
        app, ["usenet", "checkcached", "aa", "bb", "--json"], env=_ENV
    )
    assert result.exit_code == 0, result.output
    request = httpx_mock.get_requests()[0]
    assert request.method == "POST"
    assert json.loads(request.content)["hashes"] == ["aa", "bb"]


def test_the_get_guard_counts_the_encoded_query(httpx_mock: Any) -> None:
    """Issue #105: httpx writes each comma as `%2C`, so commas cost 3 bytes.

    The guard measured the raw query, so 240 hashes passed it (7919 raw bytes)
    and still sent an 8450-byte URL, over the 8192-byte request line an nginx
    edge accepts by default.
    """
    hashes = [f"{index:032x}" for index in range(240)]
    result = runner.invoke(
        app, ["webdl", "checkcached", *hashes, "--get", "--json"], env=_ENV
    )
    assert httpx_mock.get_requests() == []
    assert result.exit_code == 1
    text = strip_ansi(result.output)
    assert "over the 8000-byte GET limit" in text
    # The reported size is the encoded one, which is what the server sees.
    assert "encoded query" in text


def test_the_get_guard_still_admits_a_list_that_fits_encoded(httpx_mock: Any) -> None:
    hashes = [f"{index:032x}" for index in range(100)]
    httpx_mock.add_response(
        url=(
            "https://api.torbox.app/v1/api/webdl/checkcached?hash=" + ",".join(hashes)
        ),
        json={"success": True, "data": []},
    )
    result = runner.invoke(
        app, ["webdl", "checkcached", *hashes, "--get", "--json"], env=_ENV
    )
    assert result.exit_code == 0, result.output
    assert httpx_mock.get_requests()[0].method == "GET"


def test_the_list_format_shows_the_cache_result_in_human_output(
    httpx_mock: Any,
) -> None:
    """Issue #106: `--format list` printed only "Cache check completed.".

    The API answers with one row per hash; the human path rendered a bare panel
    for any non-dict result, so the cache answer was invisible while the JSON
    output carried it.
    """
    httpx_mock.add_response(
        url="https://api.torbox.app/v1/api/webdl/checkcached?format=list",
        json={
            "success": True,
            "data": [
                {"hash": "a1b2c3d4", "cached": True},
                {"hash": "e5f6a7b8", "cached": False},
            ],
        },
    )
    result = runner.invoke(
        app,
        ["webdl", "checkcached", "a1b2c3d4", "e5f6a7b8", "--format", "list"],
        env=_ENV,
    )
    assert result.exit_code == 0, result.output
    text = strip_ansi(result.output)
    assert "a1b2c3d4" in text and "e5f6a7b8" in text
    assert "True" in text and "False" in text
    assert "Cache check completed." not in text
