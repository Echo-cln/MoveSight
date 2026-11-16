"""Inject time and identifiers so tests never need real sleeps or audio."""
import time
import uuid
from typing import Protocol


class Clock(Protocol):
    def now_ns(self) -> int: ...


class IdFactory(Protocol):
    def new(self, kind: str) -> str: ...


class RealClock:
    def now_ns(self) -> int:
        return time.perf_counter_ns()


class FakeClock:
    """One shared, monotonically advancing test clock; no wall-clock meaning."""
    def __init__(self, ns: int = 0) -> None:
        if type(ns) is not int or ns < 0:
            raise ValueError("clock must start at a nonnegative integer")
        self._ns = ns

    def now_ns(self) -> int:
        return self._ns

    def set_ns(self, ns: int) -> None:
        if type(ns) is not int or ns < self._ns:
            raise ValueError("clock cannot move backwards")
        self._ns = ns

    def advance_ms(self, ms: int) -> None:
        if type(ms) is not int or ms < 0:
            raise ValueError("advance_ms needs nonnegative integer milliseconds")
        self._ns += ms * 1_000_000


class UUIDIds:
    def new(self, kind: str) -> str:
        return str(uuid.uuid4())


class SequentialIds:
    """Readable deterministic IDs for synthetic fixtures only."""
    def __init__(self, prefix: str = "demo") -> None:
        self.prefix, self._counter = prefix, 0

    def new(self, kind: str) -> str:
        self._counter += 1
        return f"{self.prefix}-{kind}-{self._counter:06d}"
