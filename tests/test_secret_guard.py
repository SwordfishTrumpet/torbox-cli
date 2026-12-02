"""The pre-commit secret guard must see what a secret can hide in (#92, #93, #109).

`scripts/check_no_secrets.sh` is the last line of defence for this repository:
it runs as `.git/hooks/pre-commit` and again from `pre-commit`. These tests
build a throwaway git repository, stage the shapes the guard used to miss, and
run the real script against it.
"""

from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent
GUARD = REPO_ROOT / "scripts" / "check_no_secrets.sh"
# Assembled at run time so this file does not itself carry a token-shaped
# literal that the guard would flag.
FAKE_GITHUB_TOKEN = "ghp_" + "A1b2C3d4E5f6G7h8I9j0K1l2M3n4O5p6Q7r8"
FAKE_OPENAI_PROJECT_KEY = "sk-proj-" + "A1b2C3d4E5f6G7h8I9j0K1l2M3n4O5p6"


def _repo(tmp_path: Path) -> Path:
    """A fresh git repository holding a copy of the guard."""
    root = tmp_path / "repo"
    (root / "scripts").mkdir(parents=True)
    shutil.copy2(GUARD, root / "scripts" / "check_no_secrets.sh")
    for command in (
        ["git", "init", "-q", "-b", "main"],
        ["git", "config", "user.email", "guard@example.invalid"],
        ["git", "config", "user.name", "guard"],
    ):
        subprocess.run(command, cwd=root, check=True, capture_output=True)
    return root


def _run_guard(root: Path) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["bash", "scripts/check_no_secrets.sh"],
        cwd=root,
        capture_output=True,
        text=True,
        check=False,
    )


def _stage(root: Path, *paths: str) -> None:
    subprocess.run(
        ["git", "add", "-A", "-f", *paths], cwd=root, check=True, capture_output=True
    )


def test_a_staged_rename_to_a_secret_shaped_path_is_refused(tmp_path: Path) -> None:
    """Issue #92: the diff filter excluded rename status, so the new name hid.

    A rename appears as `R`, and `--diff-filter=ACM` dropped it: a file renamed
    to `.env` carrying a token was reported clean.
    """
    root = _repo(tmp_path)
    (root / "notes.txt").write_text(f"token {FAKE_GITHUB_TOKEN}\n", encoding="utf-8")
    _stage(root, "notes.txt")
    subprocess.run(
        ["git", "commit", "-q", "-m", "base", "--no-verify"],
        cwd=root,
        check=True,
        capture_output=True,
    )
    subprocess.run(
        ["git", "mv", "notes.txt", ".env"], cwd=root, check=True, capture_output=True
    )
    result = _run_guard(root)
    assert result.returncode == 1, result.stdout + result.stderr
    assert "REFUSING secret-shaped path: .env" in result.stderr


def test_a_current_openai_project_key_is_refused(tmp_path: Path) -> None:
    """Issue #109: the pattern allowed only an alphanumeric body."""
    root = _repo(tmp_path)
    (root / "notes.txt").write_text(
        f"key {FAKE_OPENAI_PROJECT_KEY}\n", encoding="utf-8"
    )
    _stage(root, "notes.txt")
    result = _run_guard(root)
    assert result.returncode == 1, result.stdout + result.stderr
    assert "OpenAI project key" in result.stderr


def test_a_token_in_a_utf16_file_is_refused(tmp_path: Path) -> None:
    """Issue #93: `grep -I` skipped the file as binary, so nothing was scanned."""
    root = _repo(tmp_path)
    (root / "notes.txt").write_bytes(
        f"token {FAKE_GITHUB_TOKEN}\n".encode("utf-16")
    )
    _stage(root, "notes.txt")
    result = _run_guard(root)
    assert result.returncode == 1, result.stdout + result.stderr
    assert "GitHub token" in result.stderr


@pytest.mark.parametrize(
    "content",
    [
        "TORBOX_API_KEY=tb-your-key\n",
        "see the README for the placeholder\n",
    ],
)
def test_ordinary_text_passes(tmp_path: Path, content: str) -> None:
    """The guard must not cry wolf on the documentation's placeholders."""
    root = _repo(tmp_path)
    (root / "notes.md").write_text(content, encoding="utf-8")
    _stage(root, "notes.md")
    result = _run_guard(root)
    assert result.returncode == 0, result.stdout + result.stderr
    assert "clean" in result.stdout
