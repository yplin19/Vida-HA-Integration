from datetime import datetime, timedelta, timezone

import gateway

SAMPLE = {"cpu": 4, "memory": 9, "storage": 14, "uptime": "23h 3m",
          "network": {"ip": "192.0.2.50", "interface": "eth0"},
          "mqtt": {"connected": True}}


def test_parse_uptime_hours_minutes():
    assert gateway.parse_uptime("23h 3m") == 23 * 3600 + 3 * 60
    assert gateway.parse_uptime("0h 19m") == 19 * 60


def test_parse_uptime_days_and_seconds():
    assert gateway.parse_uptime("1d 2h 3m 4s") == 86400 + 7200 + 180 + 4


def test_parse_uptime_garbage_is_none():
    assert gateway.parse_uptime("") is None
    assert gateway.parse_uptime(None) is None
    assert gateway.parse_uptime("soon") is None


def test_parse_system_sample():
    s = gateway.parse_system(SAMPLE)
    assert (s.cpu, s.memory, s.storage) == (4, 9, 14)
    assert s.uptime_seconds == 82980
    assert (s.ip, s.interface) == ("192.0.2.50", "eth0")
    assert s.cloud_connected is True


def test_parse_system_missing_fields_are_none():
    s = gateway.parse_system({"cpu": 7})
    assert s.cpu == 7
    assert s.memory is None and s.uptime_seconds is None
    assert s.ip is None and s.cloud_connected is None


def test_parse_system_non_dict_is_none():
    assert gateway.parse_system(None) is None
    assert gateway.parse_system([]) is None


NOW = datetime(2026, 11, 28, 12, 0, tzinfo=timezone.utc)


def test_boot_time_from_uptime():
    assert gateway.boot_time(NOW, 3600, None) == NOW - timedelta(hours=1)


def test_boot_time_keeps_previous_within_tolerance():
    prev = NOW - timedelta(hours=1)
    # minute-resolution uptime makes the computed value jitter; keep it stable
    assert gateway.boot_time(NOW + timedelta(seconds=50), 3600, prev) == prev


def test_boot_time_moves_after_reboot():
    prev = NOW - timedelta(hours=5)
    assert gateway.boot_time(NOW, 60, prev) == NOW - timedelta(seconds=60)


def test_boot_time_unknown_uptime_keeps_previous():
    prev = NOW - timedelta(hours=1)
    assert gateway.boot_time(NOW, None, prev) == prev
