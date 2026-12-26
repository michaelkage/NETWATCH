import json

from netwatch.core.config import Settings


def test_settings_round_trip_and_unknown_keys(tmp_path):
    path = tmp_path / "settings.json"
    settings = Settings(path)
    settings.set("probe_interval", 2.5)
    data = json.loads(path.read_text())
    data["unknown_future_key"] = True
    path.write_text(json.dumps(data))
    loaded = Settings(path)
    assert loaded.get("probe_interval") == 2.5
    assert "unknown_future_key" not in loaded.values


def test_settings_clamp_invalid_ranges(tmp_path):
    path = tmp_path / "settings.json"
    path.write_text(json.dumps({"probe_interval": 99999, "max_concurrent_probes": 0}))
    settings = Settings(path)
    assert settings.get("probe_interval") == 3600
    assert settings.get("max_concurrent_probes") == 1



def test_malformed_values_fall_back_to_safe_defaults(tmp_path):
    path = tmp_path / "settings.json"
    path.write_text(json.dumps({
        "probe_interval": float("nan"),
        "probe_timeout": "not-a-number",
        "history_retention_days": None,
        "max_concurrent_probes": True,
        "minimize_to_tray": "yes",
        "selected_interface": 42,
        "theme": ["dark"],
    }))
    settings = Settings(path)
    assert settings.get("probe_interval") == 1.0
    assert settings.get("probe_timeout") == 2.0
    assert settings.get("history_retention_days") == 30
    assert settings.get("max_concurrent_probes") == 8
    assert settings.get("minimize_to_tray") is False
    assert settings.get("selected_interface") is None
    assert settings.get("theme") == "system"



def test_update_settings_defaults_and_round_trip(tmp_path):
    settings = Settings(tmp_path / "settings.json")
    assert settings.get("check_for_updates") is True
    assert settings.get("last_update_check") == 0.0
    settings.set("check_for_updates", False)
    settings.set("last_update_check", 1234.5)
    loaded = Settings(settings.path)
    assert loaded.get("check_for_updates") is False
    assert loaded.get("last_update_check") == 1234.5


def test_invalid_update_settings_fall_back_to_defaults(tmp_path):
    path = tmp_path / "settings.json"
    path.write_text(json.dumps({
        "check_for_updates": "yes",
        "last_update_check": float("nan"),
    }))
    settings = Settings(path)
    assert settings.get("check_for_updates") is True
    assert settings.get("last_update_check") == 0.0



def test_monitoring_profile_defaults_and_validation(tmp_path):
    path = tmp_path / "settings.json"
    settings = Settings(path)
    assert settings.get("monitoring_profile") == "balanced"
    settings.set("monitoring_profile", "live")
    loaded = Settings(path)
    assert loaded.get("monitoring_profile") == "live"
    path.write_text(json.dumps({"monitoring_profile": "turbo"}))
    assert Settings(path).get("monitoring_profile") == "balanced"
