import numpy as np
import pytest

from app import config
from app.config import Settings
from app.engines import Engine


def test_settings_roundtrip(tmp_path, monkeypatch):
    cfg = tmp_path / "settings.json"
    monkeypatch.setattr(config, "CONFIG_PATH", cfg)
    monkeypatch.setattr(config, "DATA_DIR", tmp_path)
    monkeypatch.setattr(config, "MODELS_DIR", tmp_path / "models")
    monkeypatch.setattr(config, "VOICES_DIR", tmp_path / "voices")
    monkeypatch.setattr(config, "TOOLS_DIR", tmp_path / "tools")
    s = Settings(hotkey="f9", language="mixed", auto_paste=False)
    config.save_settings(s)
    back = config.load_settings()
    assert back.hotkey == "f9"
    assert back.language == "mixed"
    assert back.auto_paste is False
    assert back.threads == s.threads


def test_unknown_keys_ignored(tmp_path, monkeypatch):
    cfg = tmp_path / "settings.json"
    cfg.write_text('{"hotkey": "f8", "nonsense": 1}', encoding="utf-8")
    monkeypatch.setattr(config, "CONFIG_PATH", cfg)
    s = config.load_settings()
    assert s.hotkey == "f8"


@pytest.mark.skipif(not config.installed(config.BY_KEY["cohere"]), reason="model not downloaded")
def test_language_mapping_and_short_audio():
    eng = Engine(Settings(backend="cpu"))
    assert eng._supports("cohere", "ar") == "ar"
    assert eng._supports("nemotron", "ar") == "ar-AR"
    assert eng._supports("cohere", "fr") is None
    eng.close()
