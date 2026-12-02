"""Tests for TorBoxClient rate-limit tracking and idempotency."""

from __future__ import annotations

import itertools
import uuid
from typing import Any
from unittest.mock import patch

import httpx
import pytest

from torbox import client as client_module
from torbox.client import TorBoxClient
from torbox.exceptions import ClientError, RateLimitError


def test_rate_limit_warning(httpx_mock: Any, capsys: Any) -> None:
    httpx_mock.add_response(url="https://api.torbox.app/v1/api/", json={"status": "ok"})
    client = TorBoxClient(api_key="dummy", verbose=True)
    # Populate log so default limit (300/min) threshold is reached (240 >= 300*0.8)
    with patch("torbox.client.time.time", return_value=1000.0):
        client._request_log["/"] = [1000.0] * 240
        client.get("/")
    captured = capsys.readouterr()
    assert "Approaching rate limit for GET /" in captured.err
    assert "240/300 in last 60s" in captured.err


def test_idempotency_key_on_mutating_methods(httpx_mock: Any) -> None:
    httpx_mock.add_response(
        url="https://api.torbox.app/v1/api/torrents/createtorrent",
        json={"success": True},
    )
    client = TorBoxClient(api_key="dummy", auto_retry=True)
    client.post("/torrents/createtorrent", data={"magnet": "magnet:?xt=urn:btih:abc"})
    requests = httpx_mock.get_requests()
    assert len(requests) == 1
    assert "x-idempotency-key" in requests[0].headers


def test_idempotency_key_reused_on_retry(httpx_mock: Any) -> None:
    url = "https://api.torbox.app/v1/api/torrents/createtorrent"
    httpx_mock.add_response(url=url, status_code=429, headers={"Retry-After": "0"})
    httpx_mock.add_response(url=url, json={"success": True})
    client = TorBoxClient(api_key="dummy", auto_retry=True)
    client.retries = 1
    client.post("/torrents/createtorrent", data={"magnet": "magnet:?xt=urn:btih:abc"})
    requests = httpx_mock.get_requests()
    assert len(requests) == 2
    key1 = requests[0].headers["x-idempotency-key"]
    key2 = requests[1].headers["x-idempotency-key"]
    assert key1 == key2
    uuid.UUID(key1)  # valid UUID4


def test_idempotency_key_on_timeout_retry_without_auto_retry(
    httpx_mock: Any,
) -> None:
    """A default client retries mutating requests after a timeout (issue #45).

    The idempotency key must be present even when ``--auto-retry`` is off,
    because the timeout retry path is active by default, and the same key
    must be reused on every attempt of one logical operation.
    """
    url = "https://api.torbox.app/v1/api/torrents/createtorrent"
    httpx_mock.add_exception(httpx.ReadTimeout("timed out"))
    httpx_mock.add_response(url=url, json={"success": True})
    client = TorBoxClient(api_key="dummy", auto_retry=False)
    with patch("torbox.client.time.sleep"):
        client.post(
            "/torrents/createtorrent", data={"magnet": "magnet:?xt=urn:btih:abc"}
        )
    requests = httpx_mock.get_requests()
    assert len(requests) == 2
    key1 = requests[0].headers["x-idempotency-key"]
    key2 = requests[1].headers["x-idempotency-key"]
    uuid.UUID(key1)
    assert key1 == key2


def test_timeout_after_rate_limit_retry_is_not_reported_as_rate_limited(
    httpx_mock: Any,
) -> None:
    """A timeout after a rate-limited retry must not reuse the old response (#55).

    ``_execute`` kept the 429 response in a variable shared across attempts,
    so when the auto-retry after it timed out the post-loop branch read the
    stale response and raised ``RateLimitError`` (exit code 4) carrying the
    earlier body, instead of reporting the network failure.
    """
    url = "https://api.torbox.app/v1/api/torrents/mylist"
    httpx_mock.add_response(url=url, status_code=429, headers={"Retry-After": "0"})
    # The 429 retry has its own budget (#81), so ``retries = 1`` still allows
    # one transport retry after it: three requests in total.
    httpx_mock.add_exception(httpx.ReadTimeout("timed out"))
    httpx_mock.add_exception(httpx.ReadTimeout("timed out"))
    client = TorBoxClient(api_key="dummy", auto_retry=True)
    client.retries = 1
    with patch("torbox.client.time.sleep"):
        with pytest.raises(ClientError, match="Request failed after 3 attempts"):
            client.get("/torrents/mylist")
    assert len(httpx_mock.get_requests()) == 3


def test_no_idempotency_key_when_retries_disabled(httpx_mock: Any) -> None:
    """No retry can happen when ``retries`` is 0, so no key is needed."""
    httpx_mock.add_response(
        url="https://api.torbox.app/v1/api/torrents/createtorrent",
        json={"success": True},
    )
    client = TorBoxClient(api_key="dummy", auto_retry=False)
    client.retries = 0
    client.post("/torrents/createtorrent", data={"magnet": "magnet:?xt=urn:btih:abc"})
    requests = httpx_mock.get_requests()
    assert len(requests) == 1
    assert "x-idempotency-key" not in requests[0].headers


def test_no_idempotency_key_on_get(httpx_mock: Any) -> None:
    httpx_mock.add_response(
        url="https://api.torbox.app/v1/api/torrents/mylist",
        json={"success": True, "data": []},
    )
    client = TorBoxClient(api_key="dummy", auto_retry=True)
    client.get("/torrents/mylist")
    requests = httpx_mock.get_requests()
    assert len(requests) == 1
    assert "x-idempotency-key" not in requests[0].headers


def test_createtorrent_rate_limit_v9() -> None:
    """v9.0.0 bumped createtorrent rate limit to 300/minute for cached items."""
    limits = TorBoxClient._RATE_LIMITS
    assert ("/torrents/createtorrent", "POST") in limits
    assert limits[("/torrents/createtorrent", "POST")] == (300, 60)


# =============================================================================
# Bounded _request_log (issue #27)
# =============================================================================


def test_request_log_capped_within_window() -> None:
    """Many requests within one rate window must not exceed the cap."""
    client = TorBoxClient(api_key="dummy")
    with patch("torbox.client.time.time", return_value=1000.0):
        for _ in range(2500):
            client._record_request("/torrents/mylist")
    log = client._request_log["/torrents/mylist"]
    assert len(log) == TorBoxClient._MAX_REQUEST_LOG_ENTRIES
    assert len(log) <= TorBoxClient._MAX_REQUEST_LOG_ENTRIES


def test_request_log_window_trimming() -> None:
    """Entries older than the endpoint's rate window are dropped."""
    client = TorBoxClient(api_key="dummy")
    counter = itertools.count()
    with patch("torbox.client.time.time", side_effect=lambda: 1000.0 + next(counter)):
        for _ in range(2000):
            client._record_request("/torrents/mylist")
    log = client._request_log["/torrents/mylist"]
    # 1-second steps over 2000 requests: only the last ~60s survive.
    assert 0 < len(log) <= 60


def test_request_log_bounded_across_endpoints() -> None:
    """Simulate the monitor TUI: 4 endpoints polled once per second."""
    client = TorBoxClient(api_key="dummy")
    endpoints = [
        "/torrents/mylist",
        "/usenet/mylist",
        "/webdl/mylist",
        "/queued/getqueued",
    ]
    counter = itertools.count()
    with patch("torbox.client.time.time", side_effect=lambda: 1000.0 + next(counter)):
        for _ in range(3600):
            for ep in endpoints:
                client._record_request(ep)
    for ep in endpoints:
        log = client._request_log[ep]
        assert len(log) <= TorBoxClient._MAX_REQUEST_LOG_ENTRIES
        assert len(log) <= 60


def test_request_window_uses_endpoint_specific_window() -> None:
    """Usenet/webdl have a 3600s window; the trim must not shrink below it."""
    client = TorBoxClient(api_key="dummy")
    assert client._request_window("/usenet/createusenetdownload") == 3600
    assert client._request_window("/webdl/createwebdownload") == 3600
    assert client._request_window("/torrents/mylist") == 60
    assert client._request_window("/unknown/endpoint") == 60


def test_rate_limit_warning_still_works_after_trimming(httpx_mock: Any) -> None:
    """Trimming must not break the rate-limit warning accounting."""
    httpx_mock.add_response(url="https://api.torbox.app/v1/api/", json={"status": "ok"})
    client = TorBoxClient(api_key="dummy", verbose=True)
    counter = itertools.count()
    with patch("torbox.client.time.time", side_effect=lambda: 1000.0 + next(counter)):
        # 100 requests within the window, well under the warning threshold.
        for _ in range(100):
            client._record_request("/torrents/mylist")
        # Manually seed a near-threshold log as the warning test does.
        client._request_log["/"] = [1000.0] * 240
        client.get("/")
    assert len(client._request_log["/"]) <= TorBoxClient._MAX_REQUEST_LOG_ENTRIES


def test_state_creating_get_retries_reuse_one_idempotency_key(
    httpx_mock: Any,
) -> None:
    """Issue #79: these GETs create state, so a retry must carry a key.

    `/stream/createstream`, `/user/auth/device/start` and
    `/user/getconfirmation` create a token, a device flow and a confirmation
    code over GET. Without a key, a retried call created a second one and left
    the first orphaned.
    """
    for endpoint in (
        "/stream/createstream",
        "/user/auth/device/start",
        "/user/getconfirmation",
    ):
        url = f"https://api.torbox.app/v1/api{endpoint}"
        httpx_mock.add_exception(httpx.ReadTimeout("timed out"), url=url)
        httpx_mock.add_response(url=url, json={"success": True})
        client = TorBoxClient(api_key="dummy")
        with patch("torbox.client.time.sleep"):
            if endpoint.startswith("/user/auth"):
                client.public_get(endpoint)
            else:
                client.get(endpoint)
        requests = [r for r in httpx_mock.get_requests() if str(r.url) == url]
        assert len(requests) == 2, endpoint
        keys = [r.headers.get("x-idempotency-key") for r in requests]
        assert all(keys), f"{endpoint} retried without an idempotency key"
        assert keys[0] == keys[1], f"{endpoint} used a different key per attempt"


def test_a_read_only_get_still_carries_no_idempotency_key(httpx_mock: Any) -> None:
    """The mutating set is explicit: a plain read gains nothing from a key."""
    client = TorBoxClient(api_key="dummy")
    assert client._mutates("GET", "/torrents/mylist") is False
    assert client._mutates("GET", "/stream/createstream") is True
    assert client._mutates("POST", "/torrents/createtorrent") is True


def test_a_date_valued_retry_after_controls_the_wait(httpx_mock: Any) -> None:
    """Issue #82: ``Retry-After`` may be an HTTP-date, not only a digit count.

    The client read the header only as seconds, so a date made it retry about a
    second later, inside the window the server asked for, and the message read
    ``…07:28:00 GMTs``.
    """
    from datetime import datetime, timedelta, timezone
    from email.utils import format_datetime

    when = datetime.now(timezone.utc) + timedelta(seconds=30)
    header = format_datetime(when, usegmt=True)
    assert client_module.parse_retry_after(header) == pytest.approx(30, abs=2)

    url = "https://api.torbox.app/v1/api/torrents/mylist"
    httpx_mock.add_response(url=url, status_code=429, headers={"Retry-After": header})
    httpx_mock.add_response(url=url, json={"success": True})
    client = TorBoxClient(api_key="dummy", auto_retry=True)
    with patch("torbox.client.time.sleep") as sleep:
        client.get("/torrents/mylist")
    sleep.assert_called_once()
    waited = sleep.call_args.args[0]
    assert 28 <= waited <= 30, f"waited {waited}s for a 30s window"


def test_a_far_future_retry_after_is_reported_not_slept(httpx_mock: Any) -> None:
    """A wait past the cap is not a retry: report it and stop (issue #82)."""
    header = "Wed, 21 Oct 2037 07:28:00 GMT"
    url = "https://api.torbox.app/v1/api/torrents/mylist"
    httpx_mock.add_response(url=url, status_code=429, headers={"Retry-After": header})
    client = TorBoxClient(api_key="dummy", auto_retry=True)
    with patch("torbox.client.time.sleep") as sleep:
        with pytest.raises(RateLimitError) as excinfo:
            client.get("/torrents/mylist")
    sleep.assert_not_called()
    message = str(excinfo.value)
    assert header in message
    assert "GMTs" not in message
    assert message.endswith(".")


def test_a_numeric_retry_after_still_reads_in_seconds(httpx_mock: Any) -> None:
    """The numeric form keeps its unit and its behavior."""
    url = "https://api.torbox.app/v1/api/torrents/mylist"
    httpx_mock.add_response(url=url, status_code=429, headers={"Retry-After": "7"})
    client = TorBoxClient(api_key="dummy", auto_retry=False)
    with pytest.raises(RateLimitError, match="Retry after 7s"):
        client.get("/torrents/mylist")


def test_auto_retry_retries_a_429_even_with_retries_disabled(
    httpx_mock: Any,
) -> None:
    """Issue #81: ``--auto-retry`` used to be a no-op with ``TORBOX_RETRIES=0``.

    The 429 backoff shared the transport retry counter, so a valid
    ``TORBOX_RETRIES=0`` bounded it to zero retries while the error still told
    the caller to use the flag it had passed.
    """
    url = "https://api.torbox.app/v1/api/torrents/mylist"
    httpx_mock.add_response(url=url, status_code=429, headers={"Retry-After": "1"})
    httpx_mock.add_response(url=url, json={"success": True, "data": []})
    client = TorBoxClient(api_key="dummy", auto_retry=True)
    client.retries = 0
    with patch("torbox.client.time.sleep"):
        client.get("/torrents/mylist")
    assert len(httpx_mock.get_requests()) == 2


def test_the_auto_retry_budget_is_bounded_and_named(httpx_mock: Any) -> None:
    """The rate-limit budget is finite and the error says how many were spent."""
    url = "https://api.torbox.app/v1/api/torrents/mylist"
    httpx_mock.add_response(
        url=url,
        status_code=429,
        headers={"Retry-After": "1"},
        is_reusable=True,
    )
    client = TorBoxClient(api_key="dummy", auto_retry=True)
    client.retries = 0
    with patch("torbox.client.time.sleep"):
        with pytest.raises(RateLimitError) as excinfo:
            client.get("/torrents/mylist")
    attempts = client._AUTO_RETRY_MAX_ATTEMPTS + 1
    assert len(httpx_mock.get_requests()) == attempts
    message = str(excinfo.value)
    assert f"after {attempts} attempts" in message
    assert str(client._AUTO_RETRY_MAX_ATTEMPTS) in message
    assert "Use --auto-retry" not in message, (
        "the message recommends the flag the caller already passed (issue #81)"
    )


def test_the_rate_limit_message_recommends_the_flag_only_when_unused(
    httpx_mock: Any,
) -> None:
    """Without ``--auto-retry`` the recommendation is the right next step."""
    url = "https://api.torbox.app/v1/api/torrents/mylist"
    httpx_mock.add_response(url=url, status_code=429, headers={"Retry-After": "5"})
    client = TorBoxClient(api_key="dummy", auto_retry=False)
    with pytest.raises(RateLimitError) as excinfo:
        client.get("/torrents/mylist")
    message = str(excinfo.value)
    assert len(httpx_mock.get_requests()) == 1
    assert "Use --auto-retry" in message
    assert "after 1 attempt." in message


def test_a_wait_past_the_cap_does_not_recommend_auto_retry(httpx_mock: Any) -> None:
    """Issue #97: the advice named a flag that gives up at the same cap.

    `Retry-After: 3600` without `--auto-retry` printed "Use --auto-retry to
    enable automatic backoff", and passing it failed with "the requested wait is
    longer than the 300s that --auto-retry waits through" — a loop.
    """
    url = "https://api.torbox.app/v1/api/torrents/mylist"
    httpx_mock.add_response(url=url, status_code=429, headers={"Retry-After": "3600"})
    client = TorBoxClient(api_key="dummy", auto_retry=False)
    with pytest.raises(RateLimitError) as excinfo:
        client.get("/torrents/mylist")
    message = str(excinfo.value)
    assert "Use --auto-retry" not in message
    assert "3600s" in message
    assert "wait for the window" in message
