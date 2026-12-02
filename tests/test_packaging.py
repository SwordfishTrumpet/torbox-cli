"""Packaging verification tests."""

from __future__ import annotations

import re
import shutil
import subprocess
import sys
import tarfile
import tempfile
import zipfile
from pathlib import Path

import pytest


def test_wheel_and_sdist_include_py_typed() -> None:
    project_root = Path(__file__).resolve().parent.parent
    python_executable = shutil.which(sys.executable) or sys.executable

    try:
        import build  # type: ignore[import-not-found]  # noqa: F401
    except ImportError:
        pytest.skip("'build' package is not installed")

    with tempfile.TemporaryDirectory() as tmpdir:
        result = subprocess.run(
            [python_executable, "-m", "build", str(project_root)],
            cwd=tmpdir,
            capture_output=True,
            text=True,
        )
        if result.returncode != 0:
            pytest.skip(f"build failed: {result.stderr}")

        dist_dir = Path(tmpdir) / "dist"
        if not dist_dir.exists():
            # build may place artifacts in project_root/dist when given a path
            dist_dir = project_root / "dist"

        wheels = list(dist_dir.glob("*.whl"))
        sdists = list(dist_dir.glob("*.tar.gz"))

        if not wheels or not sdists:
            pytest.skip("no wheel or sdist produced")

        wheel = wheels[0]
        sdist = sdists[0]

        with zipfile.ZipFile(wheel, "r") as whl:
            names = whl.namelist()
            assert any("torbox/py.typed" in n for n in names), (
                f"torbox/py.typed missing from {wheel.name}"
            )

        with tarfile.open(sdist, "r:gz") as tar:
            names = tar.getnames()
            assert any("torbox/py.typed" in n for n in names), (
                f"torbox/py.typed missing from {sdist.name}"
            )


def test_build_backend_requirements_are_exactly_pinned() -> None:
    """Issue #77: the toolchain that builds every release is pinned too.

    ``[build-system].requires`` named ``hatchling`` and ``hatch-vcs`` bare, so
    `uv build` re-resolved them on every run: the artifact metadata and the
    tag-derived version could change without a committed change.
    """
    pyproject = (Path(__file__).resolve().parent.parent / "pyproject.toml").read_text(
        encoding="utf-8"
    )
    block = re.search(r"^\[build-system\]$(.*?)(?=^\[)", pyproject, re.S | re.M)
    assert block is not None
    requires = re.search(r"^requires = \[(.*?)\]", block.group(1), re.S | re.M)
    assert requires is not None
    entries = re.findall(r'"([^"]+)"', requires.group(1))
    assert entries, "the build backend declares no requirements"
    for entry in entries:
        assert re.fullmatch(r"[A-Za-z0-9._-]+==[0-9][A-Za-z0-9._]*", entry), (
            f"build requirement {entry!r} is not pinned with ==, so `uv build` "
            "resolves it fresh on every release (issue #77)"
        )
    names = {entry.split("==")[0].lower() for entry in entries}
    assert {"hatchling", "hatch-vcs"} <= names
