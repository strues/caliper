"""Config resolution: env, file, precedence, and the missing-URL message."""

from __future__ import annotations

import pytest

from caliper import config


def test_env_wins_and_strips_trailing_slash(monkeypatch, tmp_path):
    monkeypatch.setenv("CALIPER_URL", "https://host.test/")
    monkeypatch.setenv("CALIPER_TOKEN", "tok-env")
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    cfg = config.resolve()
    assert cfg.url == "https://host.test"
    assert cfg.token == "tok-env"


def test_file_used_when_env_absent(monkeypatch, tmp_path):
    monkeypatch.delenv("CALIPER_URL", raising=False)
    monkeypatch.delenv("CALIPER_TOKEN", raising=False)
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    cfgdir = tmp_path / "caliper"
    cfgdir.mkdir()
    (cfgdir / "config.toml").write_text(
        '[caliper]\nurl = "https://file.test"\ntoken = "tok-file"\n'
        "cadence_seconds = 15\nstale_after_seconds = 45\n")
    cfg = config.resolve()
    assert cfg.url == "https://file.test"
    assert cfg.token == "tok-file"
    assert cfg.cadence_s == 15.0
    assert cfg.stale_after_s == 45


def test_url_flag_beats_env(monkeypatch, tmp_path):
    monkeypatch.setenv("CALIPER_URL", "https://env.test")
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    cfg = config.resolve(url_flag="https://flag.test")
    assert cfg.url == "https://flag.test"


def test_missing_url_raises_actionable(monkeypatch, tmp_path):
    monkeypatch.delenv("CALIPER_URL", raising=False)
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    with pytest.raises(config.ConfigError, match="no server URL"):
        config.resolve()
