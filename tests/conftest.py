"""Shared test setup.

The older tests check the Windows and Linux program layouts (the .exe, _internal, ~/.cache). CI also
runs every test on a Mac, where the app uses its own .app-bundle rules instead, so those tests see
the non-Mac rules there too. The macOS rules are tested on their own in test_macos.py."""
import pytest


@pytest.fixture(autouse=True)
def _non_mac_layout_by_default(monkeypatch):
    from ducker import uninstall, updater
    monkeypatch.setattr(uninstall, "IS_MAC", False)
    monkeypatch.setattr(updater, "IS_MAC", False)
