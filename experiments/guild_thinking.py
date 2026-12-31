"""Demand-driven inference. Only the world owner may consume a result and act on it."""

from __future__ import annotations

import math
import threading
import time
from collections.abc import Callable
from concurrent.futures import Executor, Future
from typing import Any


class Bucket:
    """Optional request rate for one upstream route, shared by all its roles."""

    def __init__(
        self, per_minute: float, burst: int = 1, clock: Callable[[], float] = time.monotonic
    ):
        if not math.isfinite(per_minute) or per_minute <= 0 or burst < 1:
            raise ValueError("positive rate and burst required")
        self.rate = per_minute / 60
        self.capacity = burst
        self.tokens = float(burst)
        self.clock = clock
        self.last = clock()
        self.lock = threading.Lock()

    def reserve(self) -> float:
        with self.lock:
            now = self.clock()
            self.tokens = min(self.capacity, self.tokens + (now - self.last) * self.rate) - 1
            self.last = now
            return max(0.0, -self.tokens / self.rate)


class Answer(Future[Any]):
    ready: int = 0


class Decisions(Executor):
    """One short-lived worker per submitted request, with no table-sized worker pool.

    Continuous admits at most one outstanding request per participating role.
    Completion order, never character order, determines the next available result.
    """

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._active: set[threading.Thread] = set()
        self._closed = False
        self.peak = 0

    @property
    def active(self) -> int:
        with self._lock:
            return len(self._active)

    def submit(self, fn: Callable[..., Any], /, *args: Any, **kwargs: Any) -> Future[Any]:
        future = Answer()

        def perform() -> None:
            try:
                if not future.set_running_or_notify_cancel():
                    return
                try:
                    result = fn(*args, **kwargs)
                except BaseException as exc:
                    future.ready = time.monotonic_ns()
                    future.set_exception(exc)
                else:
                    future.ready = time.monotonic_ns()
                    future.set_result(result)
            finally:
                with self._lock:
                    self._active.discard(threading.current_thread())

        worker = threading.Thread(target=perform, name="guild-decision")
        with self._lock:
            if self._closed:
                raise RuntimeError("Decision executor closed")
            self._active.add(worker)
            try:
                worker.start()
            except BaseException:
                self._active.remove(worker)
                raise
            self.peak = max(self.peak, len(self._active))
        return future

    def shutdown(self, wait: bool = True, *, cancel_futures: bool = False) -> None:
        with self._lock:
            self._closed = True
            workers = tuple(self._active)
        if wait:
            for worker in workers:
                worker.join()


def completed(pending: dict[str, Future[Any]]) -> list[str]:
    return sorted(
        (name for name, f in pending.items() if f.done()),
        key=lambda n: getattr(pending[n], "ready", 0),
    )
