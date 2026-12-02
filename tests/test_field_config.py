"""Tests for field extraction and profile config."""

from __future__ import annotations

import json
import os
import re
import tempfile
from pathlib import Path
from typing import Any

import pytest

from torbox.config import (
    ConfigValidationError,
    _load_ini_profile,
    load_config,
)
from torbox.formatters import FieldMissingError, extract_field

# ---------------------------------------------------------------------------
# Field extraction tests (including verbose mode)
# ---------------------------------------------------------------------------


def test_extract_field_simple_key() -> None:
    data = {"name": "test", "id": 1}
    assert extract_field(data, "name") == "test"


def test_extract_field_nested() -> None:
    data = {"user": {"name": "alice"}}
    assert extract_field(data, "user.name") == "alice"


def test_extract_field_list_index() -> None:
    data = {"items": [{"id": 1}, {"id": 2}]}
    assert extract_field(data, "items.1.id") == 2


def test_extract_field_missing_key() -> None:
    data = {"a": 1}
    with pytest.raises(FieldMissingError, match="Key 'b' not found"):
        extract_field(data, "b")


def test_extract_field_index_out_of_range() -> None:
    data = [{"id": 1}]
    with pytest.raises(FieldMissingError, match="Index 5 out of range"):
        extract_field(data, "5")


def test_extract_field_cannot_traverse() -> None:
    data = {"a": "string"}
    with pytest.raises(FieldMissingError, match="Cannot traverse str"):
        extract_field(data, "a.b")


def test_extract_field_verbose_missing_key() -> None:
    data = {"a": 1}
    with pytest.raises(FieldMissingError) as exc_info:
        extract_field(data, "b", verbose=True)
    assert "traversed" in str(exc_info.value)


def test_extract_field_verbose_nested() -> None:
    data = {"x": {"y": 1}}
    with pytest.raises(FieldMissingError) as exc_info:
        extract_field(data, "x.z", verbose=True)
    assert "traversed" in str(exc_info.value)


def test_extract_field_available_keys() -> None:
    data = {"alpha": 1, "beta": 2}
    with pytest.raises(FieldMissingError) as exc_info:
        extract_field(data, "gamma")
    assert "available keys" in str(exc_info.value)


# ---------------------------------------------------------------------------
# Profile config tests
# ---------------------------------------------------------------------------


def _clear_torbox_env() -> None:
    """Remove TorBox-related keys from os.environ."""
    for key in list(os.environ.keys()):
        if key.startswith("TORBOX_"):
            del os.environ[key]


def test_load_ini_profile_from_file() -> None:
    _clear_torbox_env()
    with tempfile.NamedTemporaryFile(mode="w", suffix=".env", delete=False) as f:
        f.write("[default]\nTORBOX_API_KEY=key1\n")
        f.write("[work]\nTORBOX_API_KEY=key2\nTORBOX_TIMEOUT=60\n")
        path = Path(f.name)

    try:
        default = _load_ini_profile(path, "default")
        assert default.get("torbox_api_key") == "key1"

        work = _load_ini_profile(path, "work")
        assert work.get("torbox_api_key") == "key2"
        assert work.get("torbox_timeout") == "60"
    finally:
        path.unlink()
        _clear_torbox_env()


def test_load_ini_profile_missing_section() -> None:
    _clear_torbox_env()
    with tempfile.NamedTemporaryFile(mode="w", suffix=".env", delete=False) as f:
        f.write("[default]\nTORBOX_API_KEY=key1\n")
        path = Path(f.name)

    try:
        result = _load_ini_profile(path, "missing")
        assert result == {}
    finally:
        path.unlink()
        _clear_torbox_env()


def test_load_config_with_profile(monkeypatch: Any, tmp_path: Path) -> None:
    _clear_torbox_env()
    monkeypatch.chdir(tmp_path)  # Avoid CWD .env interference
    with tempfile.NamedTemporaryFile(mode="w", suffix=".env", delete=False) as f:
        f.write("[default]\nTORBOX_API_KEY=default-key\n")
        f.write("[work]\nTORBOX_API_KEY=work-key\nTORBOX_TIMEOUT=60\n")
        path = Path(f.name)

    try:
        cfg = load_config(config_path=str(path), profile="work")
        assert cfg["api_key"] == "work-key"
        assert cfg["timeout"] == 60
    finally:
        path.unlink()
        _clear_torbox_env()


def test_load_config_profile_lowest_priority(monkeypatch: Any, tmp_path: Path) -> None:
    """Env var should override profile settings."""
    _clear_torbox_env()
    monkeypatch.chdir(tmp_path)  # Avoid CWD .env interference
    with tempfile.NamedTemporaryFile(mode="w", suffix=".env", delete=False) as f:
        f.write("[work]\nTORBOX_API_KEY=file-key\n")
        path = Path(f.name)

    old_key = os.environ.get("TORBOX_API_KEY")
    try:
        os.environ["TORBOX_API_KEY"] = "env-key"
        cfg = load_config(config_path=str(path), profile="work")
        assert cfg["api_key"] == "env-key"
    finally:
        if old_key is None:
            os.environ.pop("TORBOX_API_KEY", None)
        else:
            os.environ["TORBOX_API_KEY"] = old_key
        path.unlink()
        _clear_torbox_env()


def test_load_config_profile_invalid_timeout(monkeypatch: Any, tmp_path: Path) -> None:
    _clear_torbox_env()
    monkeypatch.chdir(tmp_path)  # Avoid CWD .env interference
    with tempfile.NamedTemporaryFile(mode="w", suffix=".env", delete=False) as f:
        f.write("[bad]\nTORBOX_TIMEOUT=not-a-number\n")
        path = Path(f.name)

    try:
        with pytest.raises(
            ConfigValidationError, match="TORBOX_TIMEOUT must be an integer"
        ):
            load_config(config_path=str(path), profile="bad")
    finally:
        path.unlink()
        _clear_torbox_env()


def test_load_config_profile_invalid_retries(monkeypatch: Any, tmp_path: Path) -> None:
    _clear_torbox_env()
    monkeypatch.chdir(tmp_path)  # Avoid CWD .env interference
    with tempfile.NamedTemporaryFile(mode="w", suffix=".env", delete=False) as f:
        f.write("[bad]\nTORBOX_RETRIES=999\n")
        path = Path(f.name)

    try:
        with pytest.raises(
            ConfigValidationError, match="TORBOX_RETRIES must be between"
        ):
            load_config(config_path=str(path), profile="bad")
    finally:
        path.unlink()
        _clear_torbox_env()


# ---------------------------------------------------------------------------
# Config doctor with profile
# ---------------------------------------------------------------------------


def test_config_doctor_shows_profile() -> None:
    _clear_torbox_env()
    from typer.testing import CliRunner

    from torbox.cli import app

    runner = CliRunner()
    result = runner.invoke(app, ["--profile", "work", "config", "doctor", "--json"])
    assert result.exit_code == 0
    data = json.loads(result.output)
    assert data["data"]["effective"]["profile"] == "work"
    _clear_torbox_env()


def test_config_doctor_reports_the_cli_api_key(
    monkeypatch: Any, tmp_path: Path
) -> None:
    """A key supplied with --api-key must show as effective, not as null (#56).

    ``config doctor`` is the documented way to see which sign-in source is
    active, so the source list and the effective values must agree.
    """
    _clear_torbox_env()
    monkeypatch.chdir(tmp_path)  # no CWD .env
    monkeypatch.setenv("HOME", str(tmp_path))  # no home-directory config files

    from typer.testing import CliRunner

    from torbox.cli import app

    result = CliRunner().invoke(
        app, ["--api-key", "cli-key", "config", "doctor", "--json"]
    )
    assert result.exit_code == 0, result.output
    data = json.loads(result.output)
    assert data["data"]["sources"][0]["source"] == "CLI --api-key"
    assert data["data"]["sources"][0]["present"] is True
    assert data["data"]["effective"]["api_key"] == "***"
    _clear_torbox_env()


# ---------------------------------------------------------------------------
# CLI --api-key override: it wins for the key only (issue #38)
# ---------------------------------------------------------------------------


def test_api_key_override_keeps_env_settings(monkeypatch: Any, tmp_path: Path) -> None:
    """A CLI key must not discard the configured base url, timeout and retries."""
    _clear_torbox_env()
    monkeypatch.chdir(tmp_path)  # Avoid CWD .env interference
    monkeypatch.setenv("TORBOX_BASE_URL", "https://mirror.example/v1/api")
    monkeypatch.setenv("TORBOX_TIMEOUT", "99")
    monkeypatch.setenv("TORBOX_RETRIES", "7")

    cfg = load_config(api_key_override="cli-key")

    assert cfg["api_key"] == "cli-key"
    assert cfg["base_url"] == "https://mirror.example/v1/api"
    assert cfg["timeout"] == 99
    assert cfg["retries"] == 7
    _clear_torbox_env()


def test_api_key_override_still_reads_the_config_file_and_profile(
    monkeypatch: Any, tmp_path: Path
) -> None:
    """Supplying a key must not skip the file merge or the profile section."""
    _clear_torbox_env()
    monkeypatch.chdir(tmp_path)
    config_file = tmp_path / "config.env"
    config_file.write_text(
        "[work]\nTORBOX_API_KEY=profile-key\n"
        "TORBOX_BASE_URL=https://profile.example/v1/api\nTORBOX_TIMEOUT=45\n",
        encoding="utf-8",
    )

    cfg = load_config(
        api_key_override="cli-key", config_path=str(config_file), profile="work"
    )

    assert cfg["api_key"] == "cli-key"
    assert cfg["base_url"] == "https://profile.example/v1/api"
    assert cfg["timeout"] == 45
    _clear_torbox_env()


def test_api_key_override_wins_over_env_and_profile(
    monkeypatch: Any, tmp_path: Path
) -> None:
    """Precedence stays CLI flag > env var > .env/config file > profile."""
    _clear_torbox_env()
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("TORBOX_API_KEY", "env-key")
    config_file = tmp_path / "config.env"
    config_file.write_text("[work]\nTORBOX_API_KEY=profile-key\n", encoding="utf-8")

    cfg = load_config(
        api_key_override="cli-key", config_path=str(config_file), profile="work"
    )

    assert cfg["api_key"] == "cli-key"
    _clear_torbox_env()

    # Without the override, the env var still wins over the profile.
    monkeypatch.setenv("TORBOX_API_KEY", "env-key")
    cfg = load_config(config_path=str(config_file), profile="work")
    assert cfg["api_key"] == "env-key"
    _clear_torbox_env()


def test_cli_api_key_flag_uses_the_configured_base_url(
    monkeypatch: Any, tmp_path: Path, httpx_mock: Any
) -> None:
    """End-to-end: `--api-key` no longer redirects traffic to the default host."""
    _clear_torbox_env()
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("TORBOX_BASE_URL", "https://mirror.example/v1/api")
    httpx_mock.add_response(
        url=re.compile(r"https://mirror\.example/v1/api/torrents/mylist"),
        json={"success": True, "data": []},
    )

    from typer.testing import CliRunner

    from torbox.cli import app

    result = CliRunner().invoke(
        app, ["--api-key", "cli-key", "torrents", "list", "--json"], env={}
    )

    assert result.exit_code == 0, result.output
    request = httpx_mock.get_requests()[0]
    assert request.url.host == "mirror.example"
    assert request.url.path == "/v1/api/torrents/mylist"
    _clear_torbox_env()


# ---------------------------------------------------------------------------
# An INI profile file is never read as a flat dotenv file (issue #63)
# ---------------------------------------------------------------------------

_PROFILES = (
    "[default]\n"
    "TORBOX_API_KEY = probe-default-key\n"
    "TORBOX_BASE_URL = http://127.0.0.1:9/default\n"
    "[home]\n"
    "TORBOX_API_KEY = probe-home-key\n"
    "TORBOX_BASE_URL = http://127.0.0.1:9/home\n"
    "[work]\n"
    "TORBOX_API_KEY = probe-work-key\n"
    "TORBOX_BASE_URL = http://127.0.0.1:9/work\n"
)


def test_ini_file_is_not_merged_as_flat_dotenv(
    monkeypatch: Any, tmp_path: Path
) -> None:
    """Only the selected section supplies the key, never the file's last one."""
    _clear_torbox_env()
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("HOME", str(tmp_path))
    config_file = tmp_path / "profiles.env"
    config_file.write_text(_PROFILES, encoding="utf-8")
    config_file.chmod(0o600)

    cfg = load_config(config_path=str(config_file), profile="home")

    assert cfg["api_key"] == "probe-home-key"
    assert cfg["base_url"] == "http://127.0.0.1:9/home"
    _clear_torbox_env()


def test_no_profile_uses_the_documented_default_section(
    monkeypatch: Any, tmp_path: Path
) -> None:
    """Without --profile the [default] section applies, not the last section."""
    _clear_torbox_env()
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("HOME", str(tmp_path))
    config_file = tmp_path / "profiles.env"
    config_file.write_text(_PROFILES, encoding="utf-8")
    config_file.chmod(0o600)

    cfg = load_config(config_path=str(config_file))

    assert cfg["api_key"] == "probe-default-key"
    assert cfg["base_url"] == "http://127.0.0.1:9/default"
    _clear_torbox_env()


def test_plain_dotenv_file_still_supplies_the_key(
    monkeypatch: Any, tmp_path: Path
) -> None:
    """The section detection must not stop plain .env files being read."""
    _clear_torbox_env()
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("HOME", str(tmp_path))
    config_file = tmp_path / "plain.env"
    config_file.write_text("TORBOX_API_KEY=plain-key\n", encoding="utf-8")
    config_file.chmod(0o600)

    cfg = load_config(config_path=str(config_file))

    assert cfg["api_key"] == "plain-key"
    _clear_torbox_env()


# ---------------------------------------------------------------------------
# A profile is the lowest-priority source for every setting (issue #70)
# ---------------------------------------------------------------------------


def test_environment_settings_win_over_a_profile(
    monkeypatch: Any, tmp_path: Path
) -> None:
    """Exported TORBOX_* values must survive --profile, not be replaced by it."""
    _clear_torbox_env()
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("HOME", str(tmp_path))
    config_file = tmp_path / "config.env"
    config_file.write_text(
        "[work]\n"
        "TORBOX_API_KEY=profile-key\n"
        "TORBOX_BASE_URL=https://profile.example/v1/api\n"
        "TORBOX_TIMEOUT=45\n"
        "TORBOX_RETRIES=9\n",
        encoding="utf-8",
    )
    config_file.chmod(0o600)
    monkeypatch.setenv("TORBOX_BASE_URL", "https://env.example/v1/api")
    monkeypatch.setenv("TORBOX_TIMEOUT", "77")
    monkeypatch.setenv("TORBOX_RETRIES", "2")

    cfg = load_config(config_path=str(config_file), profile="work")

    assert cfg["base_url"] == "https://env.example/v1/api"
    assert cfg["timeout"] == 77
    assert cfg["retries"] == 2
    _clear_torbox_env()


def test_profile_still_supplies_settings_the_environment_leaves_unset(
    monkeypatch: Any, tmp_path: Path
) -> None:
    _clear_torbox_env()
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("HOME", str(tmp_path))
    config_file = tmp_path / "config.env"
    config_file.write_text(
        "[work]\nTORBOX_BASE_URL=https://profile.example/v1/api\n"
        "TORBOX_TIMEOUT=45\nTORBOX_RETRIES=9\n",
        encoding="utf-8",
    )
    config_file.chmod(0o600)

    cfg = load_config(config_path=str(config_file), profile="work")

    assert cfg["base_url"] == "https://profile.example/v1/api"
    assert cfg["timeout"] == 45
    assert cfg["retries"] == 9
    _clear_torbox_env()


def test_flat_keys_before_the_first_section_still_apply(
    monkeypatch: Any, tmp_path: Path
) -> None:
    """A file that mixes flat keys with profiles keeps its flat keys (#63)."""
    _clear_torbox_env()
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("HOME", str(tmp_path))
    config_file = tmp_path / "mixed.env"
    config_file.write_text(
        "TORBOX_API_KEY = top-level\n[work]\nTORBOX_API_KEY = work-key\n",
        encoding="utf-8",
    )
    config_file.chmod(0o600)

    assert load_config(config_path=str(config_file))["api_key"] == "top-level"
    assert (
        load_config(config_path=str(config_file), profile="work")["api_key"]
        == "work-key"
    )
    _clear_torbox_env()


def test_a_section_header_with_a_trailing_comment_is_still_a_section(
    tmp_path: Any, monkeypatch: Any
) -> None:
    """Issue #90: one commented header made the whole file read as flat dotenv.

    The section detector required nothing but whitespace after `]`, while
    configparser accepts `[work]  # work account`. A file whose only header
    carried a comment was therefore read with python-dotenv, which ignores
    headers and keeps the last duplicate key: every profile collapsed onto the
    last one's API key.
    """
    for name in ("TORBOX_API_KEY", "TORBOX_PROFILE"):
        monkeypatch.delenv(name, raising=False)
    config_file = tmp_path / "commented.env"
    config_file.write_text(
        "[work]  # work account\n"
        "TORBOX_API_KEY=work-key\n"
        "[home]  # home account\n"
        "TORBOX_API_KEY=home-key\n",
        encoding="utf-8",
    )
    config_file.chmod(0o600)
    cfg = load_config(config_path=str(config_file), profile="work")
    assert cfg["api_key"] == "work-key"


def test_a_key_containing_a_percent_sign_is_opaque(
    tmp_path: Any, monkeypatch: Any
) -> None:
    """Issue #108: configparser interpolation turned the key into a template.

    A profile value holding `%` raised a substitution error whose message
    quoted the raw key, so a configuration failure printed the credential into
    stderr, a CI log, or a pasted bug report.
    """
    for name in ("TORBOX_API_KEY", "TORBOX_PROFILE"):
        monkeypatch.delenv(name, raising=False)
    config_file = tmp_path / "percent.env"
    config_file.write_text(
        "[work]\nTORBOX_API_KEY=tb_percent%(value)s\n", encoding="utf-8"
    )
    config_file.chmod(0o600)
    cfg = load_config(config_path=str(config_file), profile="work")
    assert cfg["api_key"] == "tb_percent%(value)s"


def test_a_bad_config_error_does_not_quote_a_key_value(
    tmp_path: Any, monkeypatch: Any
) -> None:
    """Whatever the failure, the configuration error text carries no key value."""
    for name in ("TORBOX_API_KEY", "TORBOX_PROFILE"):
        monkeypatch.delenv(name, raising=False)
    config_file = tmp_path / "bad.env"
    config_file.write_text(
        "[work]\nTORBOX_API_KEY=tb_marker_value\nTORBOX_TIMEOUT=not_a_number\n",
        encoding="utf-8",
    )
    config_file.chmod(0o600)
    with pytest.raises(Exception) as excinfo:
        load_config(config_path=str(config_file), profile="work")
    assert "tb_marker_value" not in str(excinfo.value)


def test_config_doctor_survives_the_error_it_is_asked_to_diagnose(
    monkeypatch: Any, tmp_path: Path
) -> None:
    """Issue #96: doctor died with the same error it tells users to diagnose.

    Every command's advice for a configuration failure is `torbox config
    doctor`, so doctor failing on the same bad value left no way to see which
    source supplied it.
    """
    _clear_torbox_env()
    monkeypatch.chdir(tmp_path)
    bad = tmp_path / "bad.env"
    bad.write_text("TORBOX_TIMEOUT=not_a_number\n", encoding="utf-8")
    bad.chmod(0o600)

    from typer.testing import CliRunner

    from torbox.cli import app

    result = CliRunner().invoke(app, ["--config", str(bad), "config", "doctor"])
    assert result.exit_code == 1
    text = result.output
    assert "Config Resolution Order" in text, "doctor printed no diagnostic"
    assert "Custom --config" in text
    assert "TORBOX_TIMEOUT must be an integer" in text
    assert "config doctor" in text


def test_config_doctor_reports_a_config_failure_as_json(
    monkeypatch: Any, tmp_path: Path
) -> None:
    """A command that exits 1 must not claim success in its envelope (#96)."""
    _clear_torbox_env()
    monkeypatch.chdir(tmp_path)
    bad = tmp_path / "bad.env"
    bad.write_text("TORBOX_RETRIES=99\n", encoding="utf-8")
    bad.chmod(0o600)

    from typer.testing import CliRunner

    from torbox.cli import app

    result = CliRunner().invoke(
        app, ["--config", str(bad), "config", "doctor", "--json"]
    )
    assert result.exit_code == 1
    # An error envelope goes to stderr, like every other failure in this CLI.
    payload = json.loads(result.stderr)
    assert payload["success"] is False
    assert payload["command"] == "config doctor"
    assert payload["error"] == "ConfigValidationError"
    assert "TORBOX_RETRIES" in payload["detail"]
    assert payload["data"]["sources"][3]["source"].startswith("Custom --config")


def test_config_doctor_field_prints_only_the_field(
    monkeypatch: Any, tmp_path: Path
) -> None:
    """Issue #101: `--field` is a machine extraction, and doctor ignored it.

    Every other command returns after printing the extracted value; doctor
    printed the value and then the human report on the same stream.
    """
    _clear_torbox_env()
    monkeypatch.chdir(tmp_path)

    from typer.testing import CliRunner

    from torbox.cli import app

    result = CliRunner().invoke(
        app, ["--field", "data.effective.timeout", "config", "doctor"]
    )
    assert result.exit_code == 0, result.output
    assert result.output.strip() == "30"
