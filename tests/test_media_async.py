"""Media calls that are slow, hang or answer late must not freeze the engine or strand the music."""
import concurrent.futures
import os
import sys
import threading
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from test_engine import make, run

from ducker.engine import ENGAGED, IDLE
from ducker.media_worker import BackgroundMedia
from ducker.settings import PAUSE


class ManualMedia:
    """submit() hands back futures that the test completes by hand, whenever it likes."""

    def __init__(self):
        self.calls = []

    def submit(self, kind, player):
        fut = concurrent.futures.Future()
        self.calls.append((kind, player, fut))
        return fut

    def pending(self, kind):
        return [c for c in self.calls if c[0] == kind and not c[2].done()]

    def play(self, player):
        return True


def test_fades_keep_running_while_pause_is_slow_then_fallback_lowers():
    media = ManualMedia()
    eng, clock, spotify, chrome, _ = make(mode=PAUSE, media=media)
    run(eng, clock, 1)
    chrome.level = 0.2
    run(eng, clock, 1.5)
    assert eng.state == ENGAGED and media.pending("pause")   # engaged while the pause is on its way
    run(eng, clock, 4)                                       # never answers: lower instead
    assert spotify.volume < 0.2
    chrome.level = 0.0
    run(eng, clock, 6)
    assert eng.state == IDLE and abs(spotify.volume - 0.8) < 0.001


def test_late_pause_is_undone():
    media = ManualMedia()
    eng, clock, spotify, chrome, _ = make(mode=PAUSE, media=media)
    run(eng, clock, 1)
    chrome.level = 0.2
    run(eng, clock, 5)
    media.pending("pause")[0][2].set_result(True)   # the pause finally went through
    run(eng, clock, 0.2)
    assert any(k == "play" for k, _, _ in media.calls)


def test_pause_answer_after_audio_stopped_is_undone():
    media = ManualMedia()
    eng, clock, spotify, chrome, _ = make(mode=PAUSE, media=media, restore_delay_s=1.0)
    run(eng, clock, 1)
    chrome.level = 0.2
    run(eng, clock, 0.7)
    chrome.level = 0.0
    run(eng, clock, 1.5)           # released before the pause answered
    assert eng.state == IDLE
    media.pending("pause")[0][2].set_result(True)
    run(eng, clock, 0.2)
    assert any(k == "play" for k, _, _ in media.calls) and eng.state == IDLE


def test_hanging_status_does_not_block_ticks():
    release = threading.Event()

    class Hangs:
        def pause(self, n):
            return True

        def play(self, n):
            return True

        def status(self, n):
            release.wait(10)
            return "paused"

    eng, clock, spotify, chrome, _ = make(mode=PAUSE, media=BackgroundMedia(Hangs()))
    run(eng, clock, 1)
    chrome.level = 0.2
    run(eng, clock, 1)
    spotify.level = 0.0
    t = time.monotonic()
    run(eng, clock, 5)              # ~100 ticks, several status checks while one hangs
    release.set()
    assert time.monotonic() - t < 1.0
    assert eng.state == ENGAGED


def test_stuck_worker_is_replaced():
    gate = threading.Event()
    now = [0.0]

    class Stuck:
        def play(self, n):
            if n == "stuck":
                gate.wait(10)
            return True

    bm = BackgroundMedia(Stuck(), clock=lambda: now[0])
    first = bm.submit("play", "stuck")
    time.sleep(0.1)
    queued = bm.submit("play", "x")          # waits behind the stuck call
    now[0] = 10.0                            # long past the timeout
    fresh = bm.submit("play", "y")           # gets a new worker
    assert fresh.result(timeout=2) is True
    assert queued.cancelled()
    gate.set()
    assert first.result(timeout=2) is True


def test_stuck_call_does_not_keep_the_process_alive():
    """Python joins ThreadPoolExecutor threads at exit; our workers are daemons, so a hung call
    can't stop the app from quitting (or an update from replacing it)."""
    import subprocess
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    script = (
        "import sys, threading, time\n"
        f"sys.path.insert(0, {root!r})\n"
        "from ducker.media_worker import BackgroundMedia\n"
        "class Hang:\n"
        "    def pause(self, n):\n"
        "        threading.Event().wait()\n"
        "bm = BackgroundMedia(Hang())\n"
        "bm.submit('pause', 'x')\n"
        "time.sleep(0.2)\n"
    )
    t = time.monotonic()
    r = subprocess.run([sys.executable, "-c", script], timeout=20)
    assert r.returncode == 0 and time.monotonic() - t < 10
