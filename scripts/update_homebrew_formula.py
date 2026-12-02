#!/usr/bin/env python3
"""Generate a Homebrew formula for torbox-cli.

The formula downloads the sdist from GitHub Releases. Two things made earlier
output unusable:

* The url was built from the PyPI-style hyphenated name (``torbox-cli-1.3.1.tar.gz``)
  while releases publish the normalized underscore name (``torbox_cli-1.3.1.tar.gz``),
  so the download 404d.
* Only ``typer`` was declared as a resource, with a placeholder checksum, so the
  resulting formula installed an environment the CLI cannot run in.

The url now comes from the published artifact name, the checksum is either given
with ``--sha256`` or computed by downloading the asset, and the resource blocks
are generated from the committed lockfile via PyPI metadata, which gives the full
transitive closure rather than only the direct dependencies.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
import urllib.request
from pathlib import Path
from typing import IO, Any

from packaging.markers import InvalidMarker, Marker
from packaging.version import InvalidVersion, Version

REPO_ROOT = Path(__file__).resolve().parent.parent
PROJECT = "SwordfishTrumpet/torbox-cli"
RELEASE_BASE_URL = f"https://github.com/{PROJECT}/releases/download"
PYPI_JSON_URL = "https://pypi.org/pypi/{name}/{version}/json"
LOCKFILE = REPO_ROOT / "uv.lock"
DEFAULT_PYTHON = "3.12"

FORMULA_TEMPLATE = """\
class TorboxCli < Formula
  include Language::Python::Virtualenv

  desc "CLI wrapper for the TorBox API"
  homepage "https://github.com/{project}"
  url "{url}"
  sha256 "{sha256}"
  license "MIT"

  depends_on "python@{python}"

{resources}
  def install
    virtualenv_install_with_resources
  end

  test do
    system bin/"torbox", "--version"
  end
end
"""

RESOURCE_TEMPLATE = """\
  resource "{name}" do
    url "{url}"
    sha256 "{sha256}"
  end
"""


def sdist_filename(version: str) -> str:
    """The release artifact name, normalized to underscores by the build backend."""
    return f"torbox_cli-{version}.tar.gz"


def sdist_url(version: str) -> str:
    """Absolute url of the sdist attached to the ``v{version}`` release."""
    return f"{RELEASE_BASE_URL}/v{version}/{sdist_filename(version)}"


def _open(url: str) -> IO[bytes]:
    request = urllib.request.Request(
        url, headers={"User-Agent": "torbox-cli-homebrew-helper"}
    )
    return urllib.request.urlopen(request, timeout=60)  # noqa: S310 - https literals


def fetch_json(url: str) -> dict[str, Any]:
    """Fetch and decode a JSON document. Replaced in tests."""
    with _open(url) as response:
        return json.load(response)  # type: ignore[no-any-return]


def sha256_of_url(url: str) -> str:
    """Stream a url and return the hex sha256 of its bytes.

    Also the check that the url exists: a missing release asset fails here rather
    than in the generated formula.
    """
    digest = hashlib.sha256()
    with _open(url) as response:
        for chunk in iter(lambda: response.read(65536), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _parse_version(version: str) -> Version:
    """Parse a locked version with PEP 440 ordering (issue #73).

    A digit-only key turned every suffix into 0 and dropped the epoch, so
    ``1.0.0.dev1`` and ``1.0.0rc1`` tied with ``1.0.0`` and ``1!1.0`` lost to
    ``2.0``. ``packaging`` is the locked implementation of that ordering.
    """
    try:
        return Version(version)
    except InvalidVersion as exc:
        raise SystemExit(
            f"error: {version!r} is not a PEP 440 version; cannot pick the newest "
            "locked version of a package"
        ) from exc


def _python_environment(python: str) -> dict[str, str]:
    """Return the marker environment for a Homebrew ``python@<major>.<minor>``."""
    parts = python.split(".")
    full = python if len(parts) >= 3 else f"{python}.0"
    return {
        "implementation_name": "cpython",
        "implementation_version": full,
        "os_name": "posix",
        "platform_machine": "x86_64",
        "platform_python_implementation": "CPython",
        "platform_release": "",
        "platform_system": "Linux",
        "platform_version": "",
        "python_full_version": full,
        "python_version": ".".join(parts[:2]),
        "sys_platform": "linux",
    }


def _resolution_markers(block: str) -> list[str]:
    """Return the ``resolution-markers`` expressions of one lockfile block."""
    match = re.search(
        r"^resolution-markers = \[(.*?)\]", block, re.MULTILINE | re.DOTALL
    )
    if match is None:
        return []
    return re.findall(r'"([^"]+)"', match.group(1))


def _applies_to(markers: list[str], environment: dict[str, str]) -> bool:
    """True when the block is locked for the interpreter the formula targets."""
    if not markers:
        return True
    for expression in markers:
        try:
            if Marker(expression).evaluate(environment):
                return True
        except (InvalidMarker, ValueError) as exc:
            raise SystemExit(
                f"error: cannot evaluate resolution marker {expression!r}: {exc}"
            ) from exc
    return False


def parse_locked_packages(
    lock_text: str, python: str = DEFAULT_PYTHON
) -> list[tuple[str, str]]:
    """Return ``(name, version)`` for every locked package, newest version per name.

    The root project is skipped (it is the formula's subject, not a resource) and
    a dependency locked at several versions for different resolution markers
    collapses to the version whose markers admit the formula's ``python@``
    dependency (issue #74) — the highest of those when several still apply.
    """
    environment = _python_environment(python)
    found: dict[str, list[tuple[Version, str, list[str]]]] = {}
    for block in lock_text.split("[[package]]")[1:]:
        if 'source = { editable = "." }' in block:
            continue
        name_match = re.search(r'^name = "([^"]+)"', block, re.MULTILINE)
        version_match = re.search(r'^version = "([^"]+)"', block, re.MULTILINE)
        if name_match is None or version_match is None:
            continue
        found.setdefault(name_match.group(1), []).append(
            (
                _parse_version(version_match.group(1)),
                version_match.group(1),
                _resolution_markers(block),
            )
        )

    selected: list[tuple[str, str]] = []
    for name, entries in found.items():
        applicable = [entry for entry in entries if _applies_to(entry[2], environment)]
        if not applicable:
            markers = "; ".join(sorted({m for entry in entries for m in entry[2]}))
            raise SystemExit(
                f"error: no locked version of {name} applies to python {python} "
                f"(resolution markers: {markers})"
            )
        selected.append((name, max(applicable, key=lambda e: e[0])[1]))
    return sorted(selected)


def resource_for(name: str, version: str) -> tuple[str, str]:
    """Return ``(url, sha256)`` of a package's sdist, from PyPI metadata."""
    metadata = fetch_json(PYPI_JSON_URL.format(name=name, version=version))
    for file_info in metadata.get("urls") or []:
        if file_info.get("packagetype") == "sdist":
            return str(file_info["url"]), str(file_info["digests"]["sha256"])
    raise SystemExit(f"error: no sdist published for {name} {version}")


def _ruby_safe(value: str, field: str) -> str:
    """Refuse a value that could end a Ruby string or start an interpolation.

    Every value lands inside a double-quoted Ruby literal in the formula, so a
    stray quote, a newline or ``#{`` would end the string and be evaluated as
    Ruby when Homebrew loads the formula (issue #75).
    """
    if any(bad in value for bad in ('"', "\n", "\r", "#{", "\\")):
        raise SystemExit(
            f"error: {field} contains a character unsafe in a formula: {value!r}"
        )
    return value


def parse_version_argument(value: str) -> str:
    """Validate ``--version`` as a final PEP 440 release and normalize it."""
    try:
        version = Version(value)
    except InvalidVersion as exc:
        raise argparse.ArgumentTypeError(f"not a PEP 440 version: {value!r}") from exc
    # `dev`, `post` and `pre` are 0/None-valued tuples: `if version.dev` is
    # False for `1.6.0.dev0`, so the check must compare with None (#94).
    if (
        any(
            part is not None
            for part in (version.pre, version.dev, version.post, version.local)
        )
        or version.epoch
    ):
        raise argparse.ArgumentTypeError(
            f"not a final release version: {value!r} (a release artifact is "
            "published for X.Y.Z only)"
        )
    return str(version)


def parse_sha256_argument(value: str) -> str:
    """Validate ``--sha256`` as a hex digest of the sdist."""
    if re.fullmatch(r"[0-9a-fA-F]{64}", value) is None:
        raise argparse.ArgumentTypeError(
            f"not a sha256 hex digest (64 hex characters): {value!r}"
        )
    return value.lower()


def _is_major_minor(value: str) -> bool:
    # A leading zero is not a version Homebrew publishes: `3.012` would become
    # `depends_on "python@3.012"`, which resolves to no formula (#95).
    return re.fullmatch(r"(?:0|[1-9][0-9]*)\.(?:0|[1-9][0-9]*)", value) is not None


def parse_python_argument(value: str) -> str:
    """Validate ``--python`` as a Homebrew ``python@<major>.<minor>`` version."""
    if not _is_major_minor(value):
        raise argparse.ArgumentTypeError(
            f"not a major.minor Python version (e.g. 3.12): {value!r}"
        )
    return value


def render_formula(
    version: str,
    checksum: str,
    resources: list[tuple[str, str, str]],
    python: str = DEFAULT_PYTHON,
) -> str:
    """Render the formula text for a release."""
    resource_blocks = "\n".join(
        RESOURCE_TEMPLATE.format(
            name=_ruby_safe(name, f"resource name for {name}"),
            url=_ruby_safe(url, f"resource url for {name}"),
            sha256=_ruby_safe(sha, f"resource checksum for {name}"),
        )
        for name, url, sha in sorted(resources)
    )
    if not _is_major_minor(python):
        raise SystemExit(
            f"error: --python must be a major.minor version (e.g. 3.12): {python!r}"
        )
    return FORMULA_TEMPLATE.format(
        project=PROJECT,
        url=_ruby_safe(sdist_url(version), "sdist url"),
        sha256=_ruby_safe(checksum, "--sha256"),
        python=_ruby_safe(python, "--python"),
        resources=resource_blocks,
    )


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Generate a Homebrew formula for torbox-cli",
        epilog=(
            "The sdist is published as torbox_cli-<version>.tar.gz; when --sha256 "
            "is omitted the asset is downloaded so its checksum is real and its "
            "url is known to exist."
        ),
    )
    parser.add_argument(
        "--version",
        required=True,
        type=parse_version_argument,
        help="Package version (e.g. 1.3.1)",
    )
    parser.add_argument(
        "--sha256",
        default=None,
        type=parse_sha256_argument,
        help="SHA256 of the release sdist (default: download the asset and compute it)",
    )
    parser.add_argument(
        "--lock",
        type=Path,
        default=LOCKFILE,
        help=f"Lockfile the resource list is generated from (default: {LOCKFILE.name})",
    )
    parser.add_argument(
        "--python",
        default=DEFAULT_PYTHON,
        type=parse_python_argument,
        help=f"Homebrew python formula version (default: {DEFAULT_PYTHON})",
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=None,
        help="Path to write formula (default: stdout)",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)

    url = sdist_url(args.version)
    checksum = args.sha256 or sha256_of_url(url)
    locked = parse_locked_packages(args.lock.read_text(encoding="utf-8"), args.python)
    if not locked:
        print(f"error: no packages found in {args.lock}", file=sys.stderr)
        return 1
    resources = []
    for name, version in locked:
        resource_url, resource_sha = resource_for(name, version)
        resources.append((name, resource_url, resource_sha))
    formula = render_formula(args.version, checksum, resources, args.python)

    if args.output:
        args.output.write_text(formula, encoding="utf-8")
        print(f"Formula written to {args.output}", file=sys.stderr)
    else:
        print(formula)
    return 0


if __name__ == "__main__":
    sys.exit(main())
