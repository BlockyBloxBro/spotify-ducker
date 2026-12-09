"""The hash-pinned lock files in locks/ must match the versions in requirements*.txt.
(If this fails, run tools/update-locks.sh.)"""
import os
import re

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _norm(name):
    return re.sub(r"[-_.]+", "-", name).lower()


def _pins(path, platform=None):
    pins = {}
    with open(os.path.join(ROOT, path), encoding="utf-8") as f:
        for line in f:
            line = line.split("#", 1)[0].strip()
            if line.startswith("-r "):
                pins.update(_pins(line[3:].strip(), platform))
                continue
            m = re.match(r"([A-Za-z0-9_.-]+)==([^\s;\\]+)\s*(?:;\s*sys_platform\s*==\s*\"(\w+)\")?", line)
            if m and (m.group(3) is None or platform is None or m.group(3) == platform):
                pins[_norm(m.group(1))] = m.group(2)
    return pins


def _locked(path):
    return _pins(os.path.join("locks", path))


@pytest.mark.parametrize("platform,lock", [("win32", "build-windows.txt"), ("linux", "build-linux.txt"),
                                           ("win32", "test-windows.txt"), ("linux", "test-linux.txt"),
                                           ("darwin", "build-macos.txt"), ("darwin", "test-macos.txt")])
def test_build_locks_match_requirements(platform, lock):
    locked = _locked(lock)
    for name, version in _pins("requirements-build.txt", platform).items():
        assert locked.get(name) == version, f"{name}: requirements say {version}, {lock} has {locked.get(name)}"


@pytest.mark.parametrize("lock", ["test-windows.txt", "test-linux.txt", "test-macos.txt", "dev-linux.txt"])
def test_tool_locks_match_requirements(lock):
    locked = _locked(lock)
    for name, version in _pins("requirements-dev.txt").items():
        assert locked.get(name) == version, f"{name}: requirements say {version}, {lock} has {locked.get(name)}"


def test_every_locked_package_has_a_hash():
    for lock in os.listdir(os.path.join(ROOT, "locks")):
        with open(os.path.join(ROOT, "locks", lock), encoding="utf-8") as f:
            text = f.read()
        for block in re.split(r"\n(?=[a-z0-9])", text):
            if "==" in block.split("\n")[0]:
                assert "--hash=sha256:" in block, f"{lock}: {block.splitlines()[0]} has no hash"
