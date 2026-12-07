"""The test sound must never block the app: it plays in a separate, short-lived process."""
import io
import os
import subprocess
import sys
import time
import wave

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from ducker import testsound

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def wait_idle(timeout=10):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        if testsound._busy.acquire(blocking=False):
            testsound._busy.release()
            return True
        time.sleep(0.02)
    return False


def test_play_returns_at_once_and_blocks_a_second_test():
    slow = [sys.executable, "-c", "import time; time.sleep(1.0)"]
    t0 = time.monotonic()
    assert testsound.play(command=slow) is True
    assert time.monotonic() - t0 < 0.5          # the caller (the settings window) never waits
    assert testsound.play(command=slow) is False  # "A test is already playing."
    assert wait_idle()
    assert testsound.play(command=[sys.executable, "-c", "pass"]) is True
    assert wait_idle()


def test_stuck_player_is_stopped():
    stuck = [sys.executable, "-c", "import time; time.sleep(60)"]
    t0 = time.monotonic()
    assert testsound.play(command=stuck, timeout_s=0.5) is True
    assert wait_idle(timeout=8)
    assert time.monotonic() - t0 < 6


def test_wav_is_valid_and_length_is_capped():
    data = testsound.make_wav(0.5)
    with wave.open(io.BytesIO(data)) as w:
        assert w.getframerate() == testsound.RATE and w.getnframes() == int(testsound.RATE * 0.5)
    with wave.open(io.BytesIO(testsound.make_wav(1e9))) as w:
        assert w.getnframes() <= testsound.RATE * testsound.MAX_SECONDS


def test_child_command_from_source_runs_the_package():
    cmd = testsound.child_command(4.0)
    assert cmd[-2:] == [testsound.FLAG, "4"]
    if not getattr(sys, "frozen", False):
        assert cmd[1:3] == ["-m", "ducker"]


def test_child_process_plays_and_exits_without_loading_the_ui(tmp_path):
    """Runs the real child entry point, with the system player swapped for one that saves the file."""
    out = tmp_path / "played.wav"
    script = (
        "import sys, ducker.osal as o\n"
        f"o.play_wav_bytes = lambda data, **kw: open({str(out)!r}, 'wb').write(data)\n"
        "sys.argv = ['ducker', '--play-test-sound', '0.3']\n"
        "import runpy\n"
        "try:\n"
        "    runpy.run_module('ducker', run_name='__main__')\n"
        "except SystemExit as e:\n"
        "    assert not e.code, e.code\n"
        "assert 'customtkinter' not in sys.modules and 'pystray' not in sys.modules and 'ducker.engine' not in sys.modules\n"
    )
    env = dict(os.environ, PYTHONPATH=ROOT, APPDATA=str(tmp_path), XDG_CONFIG_HOME=str(tmp_path))
    r = subprocess.run([sys.executable, "-c", script], cwd=str(tmp_path), env=env, capture_output=True, text=True,
                       timeout=60)
    assert r.returncode == 0, r.stderr
    with wave.open(str(out)) as w:
        assert w.getnframes() == int(testsound.RATE * 0.3)


@pytest.mark.skipif(not sys.platform.startswith("linux"), reason="process groups and /proc are Linux")
def test_stuck_copy_is_stopped_with_the_player_it_started(tmp_path):
    """A stuck copy and the player it started are stopped together; nothing is left running."""
    marker = tmp_path / "grandchild.pid"
    stuck = [sys.executable, "-c",
             "import subprocess, sys, time\n"
             "p = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(60)'])\n"
             f"open({str(marker)!r}, 'w').write(str(p.pid))\n"
             "time.sleep(60)\n"]
    assert testsound.play(command=stuck, timeout_s=1.0) is True
    assert wait_idle(timeout=8)
    pid = int(marker.read_text())
    time.sleep(0.2)
    assert not _running(pid)   # the "player" is gone too


def _running(pid: int) -> bool:
    try:
        with open(f"/proc/{pid}/stat") as f:
            return f.read().rsplit(")", 1)[1].split()[0] not in ("Z", "X")   # a zombie isn't running
    except FileNotFoundError:
        return False
