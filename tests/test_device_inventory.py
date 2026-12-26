from datetime import UTC, datetime

from netwatch.core.engine import ProbeKind, ProbeResult
from netwatch.core.storage import HistoryStore


def test_network_profiles_and_device_names_persist(tmp_path):
    path = tmp_path / "history.sqlite3"
    store = HistoryStore(path)
    network_id = store.upsert_network_profile("Home Wi-Fi")
    device_key = store.upsert_device(
        network_id,
        "192.168.1.12",
        "AA:BB:CC:DD:EE:FF",
        "Recently reachable",
        "wlan0",
    )
    store.rename_device(device_key, "Living room TV")
    store.close()

    reopened = HistoryStore(path)
    devices = reopened.devices_for_network(network_id)
    assert len(devices) == 1
    assert devices[0]["display_name"] == "Living room TV"
    assert devices[0]["address"] == "192.168.1.12"
    assert devices[0]["last_state"] == "Recently reachable"
    reopened.close()


def test_devices_are_isolated_between_network_profiles(tmp_path):
    store = HistoryStore(tmp_path / "history.sqlite3")
    home = store.upsert_network_profile("Home Wi-Fi")
    office = store.upsert_network_profile("Office Wi-Fi")
    store.upsert_device(home, "192.168.1.20", "00:11:22:33:44:55", "Cached")

    assert len(store.devices_for_network(home)) == 1
    assert store.devices_for_network(office) == []
    store.close()


def test_device_name_validation_and_unknown_device(tmp_path):
    store = HistoryStore(tmp_path / "history.sqlite3")
    network = store.upsert_network_profile("Test")
    key = store.upsert_device(network, "10.0.0.2", "00:00:00:00:00:01", "Cached")
    try:
        store.rename_device(key, "x" * 65)
    except ValueError:
        pass
    else:
        raise AssertionError("Overlong device names must be rejected.")
    try:
        store.rename_device("missing", "Unknown")
    except KeyError:
        pass
    else:
        raise AssertionError("Unknown device IDs must be rejected.")
    store.close()


def test_same_device_is_remembered_separately_on_each_network(tmp_path):
    store = HistoryStore(tmp_path / "history.sqlite3")
    home = store.upsert_network_profile("Home")
    office = store.upsert_network_profile("Office")
    store.upsert_device(home, "192.168.1.20", "AA:BB:CC:DD:EE:FF", "Cached")
    store.upsert_device(office, "10.0.0.20", "AA:BB:CC:DD:EE:FF", "Recently reachable")

    assert len(store.devices_for_network(home)) == 1
    assert len(store.devices_for_network(office)) == 1
    assert store.devices_for_network(home)[0]["address"] == "192.168.1.20"
    assert store.devices_for_network(office)[0]["address"] == "10.0.0.20"
    store.close()


def test_network_profile_names_are_case_sensitive(tmp_path):
    store = HistoryStore(tmp_path / "history.sqlite3")
    upper = store.upsert_network_profile("Home")
    lower = store.upsert_network_profile("home")
    assert upper != lower
    store.close()



def test_samples_and_events_are_scoped_to_the_active_network(tmp_path):
    store = HistoryStore(tmp_path / "history.sqlite3")
    home = store.upsert_network_profile("Home")
    office = store.upsert_network_profile("Office")
    sample = ProbeResult(
        "target-1",
        "https://example.com",
        ProbeKind.HTTP,
        datetime.now(UTC),
        True,
        12.5,
    )

    store.set_active_network(home)
    store.add_sample(sample)
    store.add_event("info", "internet_check", "Home restored")

    store.set_active_network(office)
    store.add_sample(sample)
    store.add_event("warning", "internet_check", "Office check failed")

    assert len(store.history("target-1", network_id=home)) == 1
    assert len(store.history("target-1", network_id=office)) == 1
    assert [event["message"] for event in store.events(network_id=home)] == ["Home restored"]
    assert [event["message"] for event in store.events(network_id=office)] == ["Office check failed"]
    store.close()


def test_same_ssid_on_different_access_points_gets_separate_profiles(tmp_path):
    store = HistoryStore(tmp_path / "history.sqlite3")
    first = store.upsert_network_profile("Campus Wi-Fi", "AA:BB:CC:DD:EE:01")
    second = store.upsert_network_profile("Campus Wi-Fi", "AA:BB:CC:DD:EE:02")
    assert first != second
    store.upsert_device(first, "192.168.1.10", "00:11:22:33:44:55", "Cached")
    assert len(store.devices_for_network(first)) == 1
    assert store.devices_for_network(second) == []
    store.close()

def test_first_bssid_reuses_existing_ssid_only_profile(tmp_path):
    store = HistoryStore(tmp_path / "history.sqlite3")
    legacy = store.upsert_network_profile("Home Wi-Fi")
    identified = store.upsert_network_profile("Home Wi-Fi", "AA:BB:CC:DD:EE:FF")
    assert identified == legacy
    assert store.upsert_network_profile("Home Wi-Fi", "AA:BB:CC:DD:EE:FF") == legacy
    store.close()


def test_missing_bssid_reuses_only_unambiguous_known_access_point(tmp_path):
    store = HistoryStore(tmp_path / "history.sqlite3")
    identified = store.upsert_network_profile("Home Wi-Fi", "AA:BB:CC:DD:EE:FF")
    assert store.upsert_network_profile("Home Wi-Fi") == identified
    store.close()
