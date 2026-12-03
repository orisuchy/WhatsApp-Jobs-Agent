"""Frozen-app backend entry: bind address and port come from the environment."""
import desktop_entry


def test_port_from_env_and_loopback_host():
    assert desktop_entry.server_config({"PORT": "8123"}) == ("127.0.0.1", 8123)


def test_default_port_is_8000():
    assert desktop_entry.server_config({}) == ("127.0.0.1", 8000)


def test_empty_port_falls_back_to_8000():
    assert desktop_entry.server_config({"PORT": ""}) == ("127.0.0.1", 8000)
