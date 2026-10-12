"""Source requests are spaced by start time (a rate cap), not by a fixed extra pause."""

import threading
import time

from backend.app.data import providers


def test_back_to_back_requests_are_spaced_by_the_interval(monkeypatch):
    monkeypatch.setattr(providers, "_LAST_START", [float("-inf")])
    started = time.perf_counter()
    for _ in range(4):
        providers.rate_limit(0.05)
    assert time.perf_counter() - started >= 0.15  # 3 gaps of 0.05 s


def test_slow_requests_are_not_slowed_further(monkeypatch):
    monkeypatch.setattr(providers, "_LAST_START", [float("-inf")])
    providers.rate_limit(0.05)
    time.sleep(0.08)  # the request itself took longer than the interval
    assert providers.rate_limit(0.05) == 0.0


def test_the_cap_is_shared_by_threads(monkeypatch):
    monkeypatch.setattr(providers, "_LAST_START", [float("-inf")])
    threads = [threading.Thread(target=providers.rate_limit, args=(0.05,)) for _ in range(5)]
    started = time.perf_counter()
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    # Five starts need four gaps whichever thread goes first: one cap for the process.
    assert time.perf_counter() - started >= 0.2
