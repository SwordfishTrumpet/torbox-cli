"""HTTP client for TorBox API using httpx with auth and retries."""

from __future__ import annotations

import sys
import time
import uuid
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from typing import Any, Literal, overload

import httpx

from torbox.config import load_config
from torbox.exceptions import (
    AuthenticationError,
    ClientError,
    RateLimitError,
    map_error_code,
    map_http_status,
)

# The longest wait `--auto-retry` will sit through. A server may ask for a
# Retry-After far in the future; sleeping that long is not a retry, so the
# client reports the wait instead of blocking for it.
_MAX_AUTO_RETRY_WAIT_SECONDS = 300.0


def parse_retry_after(value: str) -> float | None:
    """Return the wait a ``Retry-After`` header asks for, in seconds (issue #82).

    RFC 9110 allows both forms: a number of seconds and an HTTP-date. Only the
    numeric form was honored, so a date-valued header produced a retry roughly a
    second into the requested window. ``None`` means the header is absent or
    unparseable and the caller should fall back to its own backoff.
    """
    text = value.strip()
    if not text:
        return None
    if text.isdigit():
        return float(int(text))
    try:
        when = parsedate_to_datetime(text)
    except (TypeError, ValueError):
        return None
    if when is None:
        return None
    if when.tzinfo is None:
        when = when.replace(tzinfo=timezone.utc)
    return max(0.0, (when - datetime.now(timezone.utc)).total_seconds())


def _json_error_in_raw(response: httpx.Response) -> tuple[str, str] | None:
    """Return ``(error, detail)`` when a raw response is really a JSON error.

    Only a body that says ``success: false`` counts, so a legitimate JSON
    payload requested as bytes is still returned as bytes.
    """
    if "json" not in str(response.headers.get("content-type", "")).lower():
        return None
    try:
        payload = response.json()
    except ValueError:
        return None
    if isinstance(payload, dict) and payload.get("success") is False:
        return (
            str(payload.get("error", "UNKNOWN_ERROR")),
            str(payload.get("detail", "")),
        )
    return None


def _content_type(response: httpx.Response) -> str:
    """Return the response's media type, or a placeholder when it has none."""
    return str(response.headers.get("content-type", "no content-type"))


def _excerpt(response: httpx.Response, limit: int = 120) -> str:
    """Return a short, single-line excerpt of a response body."""
    text = " ".join((response.text or "").split())
    return text[:limit] if text else "<empty>"


def _error_detail(response: httpx.Response) -> str:
    """Return a short diagnostic for a failed response (issue #80).

    The raw body used to be passed through, so a 500 that answers with an HTML
    error page replaced the API diagnostic with markup.
    """
    try:
        payload = response.json()
    except ValueError:
        payload = None
    if isinstance(payload, dict):
        for key in ("detail", "error", "message"):
            value = payload.get(key)
            if isinstance(value, str) and value.strip():
                return " ".join(value.split())[:300]
    text = (response.text or "").strip()
    reason = response.reason_phrase or f"HTTP {response.status_code}"
    if not text or text.startswith("<"):
        return reason
    return " ".join(text.splitlines()[0].split())[:300]


def _attempt_count(count: int) -> str:
    """Render an attempt count with a readable plural (issue #81)."""
    return f"{count} attempt" if count == 1 else f"{count} attempts"


def describe_retry_after(value: str) -> str:
    """Render the header for a message without inventing a unit (issue #82).

    A numeric header is seconds, so it reads ``30s``. A date is already a unit
    of its own: appending ``s`` produced the unreadable ``… 07:28:00 GMTs``.
    """
    text = value.strip()
    if not text:
        return ""
    return f"{text}s" if text.isdigit() else text


class TorBoxClient:
    """Base HTTP client handling auth, retries, and error mapping."""

    _RATE_LIMITS: dict[tuple[str, str], tuple[int, int]] = {
        ("/torrents/createtorrent", "POST"): (300, 60),
        ("/usenet/createusenetdownload", "POST"): (60, 3600),
        ("/webdl/createwebdownload", "POST"): (60, 3600),
    }
    _DEFAULT_RATE_LIMIT = 300
    _DEFAULT_RATE_WINDOW = 60
    # Endpoints that change server-side state over a safe HTTP method. The
    # method alone cannot decide whether a request was a mutation, and a
    # caller whose `--field` misses must not be told the command failed after
    # the change already landed (#64).
    #
    # `/stream/createstream` mints a token, `/user/auth/device/start` starts a
    # device-authorization flow and `/user/getconfirmation` creates a
    # confirmation code: a retried GET creates a second one and orphans the
    # first, so they also need the idempotency key (#79).
    _MUTATING_SAFE_ENDPOINTS: frozenset[str] = frozenset(
        {"/stream/createstream", "/user/auth/device/start", "/user/getconfirmation"}
    )
    # The methods that mutate by HTTP semantics.
    _MUTATING_METHODS: frozenset[str] = frozenset({"POST", "PUT", "PATCH", "DELETE"})
    # How many times ``--auto-retry`` re-attempts one 429 before giving up. Its
    # own budget, so it works with ``TORBOX_RETRIES=0`` (issue #81).
    _AUTO_RETRY_MAX_ATTEMPTS = 3
    # Defense in depth: never keep more than this many timestamps per
    # endpoint even if a client runs for weeks (e.g. the monitor TUI polls
    # several endpoints once per second).
    _MAX_REQUEST_LOG_ENTRIES = 1000

    def __init__(
        self,
        api_key: str | None = None,
        config_path: str | None = None,
        profile: str | None = None,
        verbose: bool = False,
        auto_retry: bool = False,
    ) -> None:
        cfg = load_config(
            api_key_override=api_key,
            config_path=config_path,
            profile=profile,
        )
        self.api_key = cfg["api_key"]
        self.base_url = cfg["base_url"]
        self.timeout = cfg["timeout"]
        self.retries = cfg["retries"]
        self.verbose = verbose
        self.auto_retry = auto_retry
        self._request_log: dict[str, list[float]] = {}
        self._last_request_duration_ms: float = 0.0
        self._last_request_method: str | None = None
        self._last_request_endpoint: str | None = None
        self.client = httpx.Client(
            base_url=self.base_url,
            timeout=self.timeout,
            limits=httpx.Limits(max_connections=20),
        )

    @property
    def last_request_duration_ms(self) -> float:
        """Return the duration (ms) of the most recent request."""
        return self._last_request_duration_ms

    @property
    def last_request_mutates(self) -> bool:
        """Return True when the most recent request changed server-side state.

        True for POST/PUT/PATCH/DELETE, and for the few documented endpoints
        that mutate over GET. Used to decide whether a `--field` extraction
        failure may still fail the command: once a mutation has been sent, the
        write is committed and a nonzero exit would invite a duplicate on
        retry (#64).
        """
        method = self._last_request_method
        if method is not None and method.upper() in self._MUTATING_METHODS:
            return True
        endpoint = self._last_request_endpoint
        return endpoint is not None and endpoint in self._MUTATING_SAFE_ENDPOINTS

    def _mutates(self, method: str, endpoint: str) -> bool:
        """Return True when this request changes server-side state.

        A GET counts when its endpoint is one of the documented state-creating
        ones, which is what keeps their retries de-duplicated (#79).
        """
        return method.upper() in self._MUTATING_METHODS or (
            endpoint in self._MUTATING_SAFE_ENDPOINTS
        )

    @classmethod
    def _rate_limit_message(
        cls,
        retry_after: str,
        attempts: int,
        auto_retry: bool,
        budget_spent: bool,
        wait: float | None = None,
    ) -> str:
        """Describe what happened and what can change it (issue #81).

        The old message recommended ``--auto-retry`` even to a caller that had
        passed it, and named no attempt count.
        """
        hint = describe_retry_after(retry_after)
        spent = _attempt_count(attempts)
        when = f" Retry after {hint}." if hint else " Please retry after a while."
        if budget_spent:
            return (
                f"Rate limited after {spent}: the --auto-retry budget of "
                f"{cls._AUTO_RETRY_MAX_ATTEMPTS} rate-limit retries is "
                f"spent.{when}"
            )
        if auto_retry:
            return (
                f"Rate limited after {spent}; the requested wait is longer than "
                f"the {_MAX_AUTO_RETRY_WAIT_SECONDS:.0f}s that --auto-retry waits "
                f"through.{when}"
            )
        if wait is not None and wait > _MAX_AUTO_RETRY_WAIT_SECONDS:
            # Recommending a flag that cannot help here sent the user in a
            # circle: --auto-retry gives up past the same cap (#97).
            return (
                f"Rate limited after {spent}.{when} That wait is longer than the "
                f"{_MAX_AUTO_RETRY_WAIT_SECONDS:.0f}s --auto-retry waits through, so "
                "wait for the window before retrying."
            )
        return (
            f"Rate limited after {spent}.{when} "
            "Use --auto-retry to enable automatic backoff."
        )

    @overload
    def _execute(
        self,
        method: str,
        endpoint: str,
        *,
        auth: bool | str = True,
        return_raw: Literal[False],
        **kwargs: Any,
    ) -> dict[str, Any]: ...

    @overload
    def _execute(
        self,
        method: str,
        endpoint: str,
        *,
        auth: bool | str = True,
        return_raw: Literal[True],
        **kwargs: Any,
    ) -> httpx.Response: ...

    def _execute(
        self,
        method: str,
        endpoint: str,
        *,
        auth: bool | str = True,
        return_raw: bool = False,
        **kwargs: Any,
    ) -> dict[str, Any] | httpx.Response:
        """Execute an HTTP request with retries, timing, and error mapping.

        Shared helper used by both authenticated (_request) and public
        (public_get) requests to avoid duplicating retry and 429 logic.

        ``auth`` can be ``True`` (required), ``False`` (none), or
        ``"optional"`` (send if available, skip if missing).

        When ``return_raw`` is True, the raw ``httpx.Response`` is returned
        instead of parsing JSON. This is used by ``get_bytes`` and
        ``public_get_bytes``.
        """
        headers = kwargs.pop("headers", {})
        if auth is True:
            if not self.api_key:
                import warnings

                warnings.warn(
                    "No API key configured. Set TORBOX_API_KEY, use --api-key, "
                    "or add it to a .env/config file.",
                    UserWarning,
                    stacklevel=3,
                )
                raise AuthenticationError("No API key configured")
            headers = {**headers, "Authorization": f"Bearer {self.api_key}"}
        elif auth == "optional" and self.api_key:
            headers = {**headers, "Authorization": f"Bearer {self.api_key}"}

        # Every mutating request carries one idempotency key per logical
        # operation whenever a retry is possible (timeout retries follow
        # ``retries``, 429 backoff follows ``auto_retry``). The key is
        # generated once, before the retry loop, so a create/update/delete
        # that timed out after the server accepted it is de-duplicated on
        # every repeat instead of being applied again (issue #45).
        #
        # A GET that creates state counts as mutating here (#79): stream token
        # creation, device-auth start and confirmation codes are all GETs, and
        # a retried one without a key left the first token or code orphaned.
        if self._mutates(method, endpoint) and (self.retries > 0 or self.auto_retry):
            idempotency_key = str(uuid.uuid4())
            headers = {**headers, "X-Idempotency-Key": idempotency_key}
            if self.verbose:
                print(
                    f"[verbose] Idempotency-Key: {idempotency_key}",
                    file=sys.stderr,
                )

        start = time.perf_counter()
        last_exception: Exception | None = None
        resp: httpx.Response | None = None
        # Two independent budgets: transport retries follow ``TORBOX_RETRIES``
        # and 429 backoff follows ``--auto-retry``. Sharing one counter meant
        # ``TORBOX_RETRIES=0`` turned ``--auto-retry`` into a no-op while the
        # error still recommended the flag (issue #81).
        transport_attempts = 0
        rate_limit_attempts = 0
        total_attempts = 0
        while True:
            # Each attempt starts with no response: a 429 that is auto-retried
            # must not leave its response behind for the next attempt, or a
            # timeout after it would be reported as a rate limit (#55).
            resp = None
            total_attempts += 1
            if self.verbose:
                self._check_rate_limit_warning(method, endpoint)
            try:
                resp = self.client.request(method, endpoint, headers=headers, **kwargs)
                self._record_request(endpoint)
            except (
                httpx.ConnectTimeout,
                httpx.ReadTimeout,
                httpx.WriteTimeout,
                httpx.PoolTimeout,
                httpx.NetworkError,
                httpx.RemoteProtocolError,
            ) as exc:
                last_exception = exc
                if transport_attempts < self.retries:
                    if self.verbose:
                        print(
                            f"[{method}] {endpoint} -> timeout/network error "
                            f"(attempt {total_attempts}/{self.retries + 1})",
                            file=sys.stderr,
                        )
                    time.sleep(0.5 * (2**transport_attempts))  # exponential backoff
                    transport_attempts += 1
                    continue
                break

            if resp.status_code == 429:
                retry_after = resp.headers.get("Retry-After", "")
                wait = parse_retry_after(retry_after)
                # A date-valued header is the server naming the end of the
                # window; a wait past the cap is reported, never slept through
                # (issue #82).
                within_budget = rate_limit_attempts < self._AUTO_RETRY_MAX_ATTEMPTS
                if (
                    self.auto_retry
                    and within_budget
                    and (wait is None or wait <= _MAX_AUTO_RETRY_WAIT_SECONDS)
                ):
                    sleep_for = (
                        wait if wait is not None else float(2**rate_limit_attempts)
                    )
                    if self.verbose:
                        print(
                            f"[{method}] {endpoint} -> 429, auto-retrying in "
                            f"{sleep_for:.0f}s "
                            f"(rate-limit attempt {rate_limit_attempts + 1}"
                            f"/{self._AUTO_RETRY_MAX_ATTEMPTS})",
                            file=sys.stderr,
                        )
                    time.sleep(sleep_for)
                    rate_limit_attempts += 1
                    continue
                raise RateLimitError(
                    self._rate_limit_message(
                        retry_after=retry_after,
                        attempts=total_attempts,
                        auto_retry=self.auto_retry,
                        budget_spent=(
                            self.auto_retry
                            and not within_budget
                            and (wait is None or wait <= _MAX_AUTO_RETRY_WAIT_SECONDS)
                        ),
                        wait=wait,
                    )
                )

            break  # success or non-429 non-timeout status

        duration = (time.perf_counter() - start) * 1000
        self._last_request_duration_ms = duration
        self._last_request_method = method
        self._last_request_endpoint = endpoint
        if self.verbose:
            if resp is not None:
                print(
                    f"[{method}] {endpoint} -> {resp.status_code} ({duration:.1f}ms)",
                    file=sys.stderr,
                )
            elif last_exception is not None:
                print(
                    f"[{method}] {endpoint} -> {type(last_exception).__name__} "
                    f"({duration:.1f}ms)",
                    file=sys.stderr,
                )

        if resp is None and last_exception is not None:
            network_error = ClientError(
                f"Request failed after {total_attempts} attempts: "
                f"{method} {endpoint} -> {last_exception}"
            )
            network_error.endpoint = f"{method} {endpoint}"
            raise network_error

        assert resp is not None

        # Decision (issue #35): a non-2xx status is classified by HTTP status
        # alone. The API's own error code is only consulted for a 2xx body that
        # reports success=false. No plan-restriction response delivered with a
        # 4xx status has been observed, and treating every 4xx body as
        # authoritative would risk masking auth and not-found errors.
        if not resp.is_success:
            error = map_http_status(resp.status_code, _error_detail(resp))
            error.endpoint = f"{method} {endpoint}"
            raise error
        if return_raw:
            # Commands write a raw response straight to a file (`torrents
            # export`, `usenet export`, `user transaction-pdf`). An API error
            # delivered with HTTP 200 wrote its JSON document over the user's
            # file and reported success (#102).
            error_body = _json_error_in_raw(resp)
            if error_body is not None:
                raw_error = map_error_code(*error_body)
                raw_error.endpoint = f"{method} {endpoint}"
                raise raw_error
            return resp
        try:
            result: dict[str, Any] = resp.json()
        except ValueError as exc:
            # A 2xx with a body that is not JSON (an intercepted maintenance
            # page, a proxy error) surfaced as a bare JSONDecodeError with no
            # endpoint and no recovery (#99).
            error = ClientError(
                f"{method} {endpoint} returned HTTP {resp.status_code} with a "
                f"non-JSON body ({_content_type(resp)}): {_excerpt(resp)}"
            )
            error.endpoint = f"{method} {endpoint}"
            raise error from exc
        # A 2xx body that reports success=false is a failure, whatever method
        # carried it. Only ``_request`` checked this, so the public endpoints
        # (device-token, general status, hosters) printed the API's error as a
        # success and exited 0 (#98).
        if isinstance(result, dict) and result.get("success") is False:
            error = map_error_code(
                str(result.get("error", "UNKNOWN_ERROR")),
                str(result.get("detail", "")),
            )
            error.endpoint = f"{method} {endpoint}"
            raise error
        return result

    def _request(self, method: str, endpoint: str, **kwargs: Any) -> dict[str, Any]:
        """Perform authenticated request and map API-level errors.

        The ``success=false`` mapping lives in ``_execute`` so it covers the
        public and optional-auth paths too (#98).
        """
        return self._execute(method, endpoint, auth=True, return_raw=False, **kwargs)

    def get(self, endpoint: str, **kwargs: Any) -> dict[str, Any]:
        return self._request("GET", endpoint, **kwargs)

    def post(self, endpoint: str, **kwargs: Any) -> dict[str, Any]:
        return self._request("POST", endpoint, **kwargs)

    def put(self, endpoint: str, **kwargs: Any) -> dict[str, Any]:
        return self._request("PUT", endpoint, **kwargs)

    def patch(self, endpoint: str, **kwargs: Any) -> dict[str, Any]:
        return self._request("PATCH", endpoint, **kwargs)

    def delete(self, endpoint: str, **kwargs: Any) -> dict[str, Any]:
        return self._request("DELETE", endpoint, **kwargs)

    def public_get(self, endpoint: str, **kwargs: Any) -> dict[str, Any]:
        """Public GET without auth (for general endpoints)."""
        return self._execute("GET", endpoint, auth=False, return_raw=False, **kwargs)

    def public_post(self, endpoint: str, **kwargs: Any) -> dict[str, Any]:
        """Public POST without auth.

        Use for endpoints that must be reachable without an API key, e.g.
        ``POST /user/auth/device/token`` (the login half of the device
        authorization flow).
        """
        return self._execute("POST", endpoint, auth=False, return_raw=False, **kwargs)

    def optional_get(self, endpoint: str, **kwargs: Any) -> dict[str, Any]:
        """GET with optional auth: sends Bearer if key is available.

        Use for endpoints where auth is optional (e.g. /webdl/hosters).
        """
        return self._execute(
            "GET", endpoint, auth="optional", return_raw=False, **kwargs
        )

    def get_bytes(self, endpoint: str, **kwargs: Any) -> httpx.Response:
        """Perform authenticated GET and return raw response object.

        Useful for endpoints that return non-JSON data (e.g. PDFs, .torrent
        files). Delegates to ``_execute`` so retries, 429 handling, and
        verbose logging are preserved without duplication.
        """
        raw = self._execute("GET", endpoint, auth=True, return_raw=True, **kwargs)
        assert isinstance(raw, httpx.Response)
        return raw

    def post_bytes(self, endpoint: str, **kwargs: Any) -> httpx.Response:
        """Perform authenticated POST and return raw response object.

        Use for endpoints that return non-JSON data on POST (e.g.
        ``/torrents/magnettofile`` which returns raw .torrent bytes).
        """
        raw = self._execute("POST", endpoint, auth=True, return_raw=True, **kwargs)
        assert isinstance(raw, httpx.Response)
        return raw

    def public_get_absolute(self, url: str, **kwargs: Any) -> dict[str, Any]:
        """Public GET with an absolute URL (bypasses base_url).

        Use for endpoints that live outside the versioned API path
        (e.g. the root health check at ``https://api.torbox.app/``).
        """
        return self._execute("GET", url, auth=False, return_raw=False, **kwargs)

    def public_get_bytes(self, endpoint: str, **kwargs: Any) -> httpx.Response:
        """Public GET without auth, returning raw response object.

        Use for endpoints that return non-JSON data and require no
        authentication (e.g. ``/changelogs/rss``).
        """
        raw = self._execute("GET", endpoint, auth=False, return_raw=True, **kwargs)
        assert isinstance(raw, httpx.Response)
        return raw

    def _check_rate_limit_warning(self, method: str, endpoint: str) -> None:
        limit, window = self._RATE_LIMITS.get(
            (endpoint, method), (self._DEFAULT_RATE_LIMIT, self._DEFAULT_RATE_WINDOW)
        )
        log = self._request_log.get(endpoint, [])
        now = time.time()
        # Clean up old timestamps older than the window
        recent = [t for t in log if now - t < window]
        self._request_log[endpoint] = recent
        count = len(recent)
        if count >= limit * 0.8:
            print(
                f"[verbose] Approaching rate limit for {method} {endpoint} "
                f"({count}/{limit} in last {window}s)",
                file=sys.stderr,
            )

    def _request_window(self, endpoint: str) -> int:
        """Return the largest rate window configured for an endpoint.

        Used to trim ``_request_log`` without dropping timestamps that
        ``_check_rate_limit_warning`` (which uses the method-specific
        window) may still need.
        """
        windows = [
            window
            for (ep, _method), (_limit, window) in self._RATE_LIMITS.items()
            if ep == endpoint
        ]
        return max(windows, default=self._DEFAULT_RATE_WINDOW)

    def _record_request(self, endpoint: str) -> None:
        now = time.time()
        log = self._request_log.setdefault(endpoint, [])
        log.append(now)
        # Trim unconditionally so the log stays a sliding window even when
        # --verbose is off; otherwise long-lived processes (monitor TUI,
        # automation) grow the list without bound.
        window = self._request_window(endpoint)
        trimmed = [t for t in log if now - t < window]
        del trimmed[: -self._MAX_REQUEST_LOG_ENTRIES]
        self._request_log[endpoint] = trimmed

    def close(self) -> None:
        self.client.close()
