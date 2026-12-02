"""The release job must run the artifact it ships, before it ships it (#65).

``uv build`` plus an asset-name check proved nothing about whether the wheel
starts, so a revision that CI's smoke test would reject could be published and
become ``releases/latest``. The workflow now installs and runs the built wheel
before the publish step, and deletes the release it created when the asset
check fails. The executable proof is the audited reproduction replayed by hand
(a renamed console-script target must stop the job before upload); this is the
cheap structural guard against deleting those steps.
"""

from __future__ import annotations

from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
RELEASE_WORKFLOW = REPO_ROOT / ".github" / "workflows" / "release.yml"


def _text() -> str:
    return RELEASE_WORKFLOW.read_text(encoding="utf-8")


def test_the_wheel_is_installed_and_run_before_the_release_is_created() -> None:
    text = _text()
    publish_at = text.index("action-gh-release")
    before = text[:publish_at]
    assert "dist/torbox_cli-*.whl" in before, (
        "release.yml publishes without installing the wheel it builds, so a "
        "wheel whose console script cannot start ships green (issue #65)"
    )
    assert "torbox --version" in before, (
        "release.yml installs the wheel but never runs it, so a broken "
        "console entry point is still published (issue #65)"
    )


def test_the_pin_asset_is_not_an_editable_install() -> None:
    """Issue #76: the published pin file must stand on its own.

    ``uv export`` emits ``-e .`` for the project and the dev toolchain by
    default, so the asset could not be installed outside a source checkout and
    hash-checked installers refused it.
    """
    text = _text()
    export_at = text.index("uv export")
    command = text[export_at : text.index("\n", export_at)]
    assert "--no-emit-project" in command, (
        "requirements.lock.txt still carries the editable project entry, so it "
        "cannot be installed outside a checkout (issue #76)"
    )
    assert "--no-dev" in command, (
        "requirements.lock.txt ships the dev toolchain (build, mypy, pytest), "
        "which is not what the release ran (issue #76)"
    )


def test_the_pin_asset_is_installed_outside_a_checkout() -> None:
    """The asset is exercised in an empty directory before it is published."""
    text = _text()
    assert "--require-hashes" in text and "GITHUB_WORKSPACE" in text, (
        "nothing installs requirements.lock.txt with hash checking, so a file "
        "that cannot be consumed is only discovered by a user (issue #76)"
    )
    install_at = text.index("--require-hashes")
    assert "cd /tmp" in text[:install_at], (
        "the pin file is installed from the checkout, where the project is "
        "importable, so the check proves nothing (issue #76)"
    )
    assert text.index("--require-hashes") < text.index("action-gh-release"), (
        "the pin file is only checked after the release is published (issue #76)"
    )


def test_a_failed_asset_check_deletes_the_release() -> None:
    text = _text()
    check_at = text.index("scripts/check_release_assets.sh")
    after = text[check_at:]
    assert "gh release delete" in after, (
        "a failed asset check leaves the release page live (issue #65)"
    )


def test_a_tag_is_not_published_without_a_green_ci_run() -> None:
    """Issue #104: the release job had no ancestry or status gate.

    `release.yml` published any `v*` tag, and CI does not trigger on tags, so a
    tag on an untested branch — or on a commit that is not on master at all —
    reached every user as `releases/latest`.
    """
    text = _text()
    publish_at = text.index("action-gh-release")
    gate_at = text.index("Require a green CI run")
    assert gate_at < publish_at, "the CI gate runs after the release is created"
    gate = text[gate_at:publish_at]
    assert "merge-base --is-ancestor" in gate, (
        "nothing checks that the tagged commit is on master (issue #104)"
    )
    assert "check-runs" in gate, (
        "nothing checks that CI passed for the tagged commit (issue #104)"
    )
    assert "jq -e 'any(. != \"success\")'" in gate, (
        "a failed or skipped CI run does not stop the release (issue #104)"
    )
