"""Ask for something slow in the background, a few at a time, once each. No Qt."""
from __future__ import annotations

import logging
import threading
from typing import Callable

log = logging.getLogger(__name__)
AT_ONCE = 3


class Lookup:
    """``answer(key, value)`` is called from a background thread; None means it failed."""

    def __init__(self, answer: Callable[[object, object], None]):
        self._answer = answer
        self._busy: set = set()
        self._lock = threading.Lock()
        self._room = threading.Semaphore(AT_ONCE)
        self._closed = False

    def ask(self, key, work: Callable[[], object]) -> bool:
        with self._lock:
            if self._closed or key in self._busy:
                return False
            self._busy.add(key)
        # daemon, so a hung download never keeps the program open after Quit
        threading.Thread(target=self._run, args=(key, work), name=f"ask-{key}",
                         daemon=True).start()
        return True

    def is_busy(self, key) -> bool:
        with self._lock:
            return key in self._busy

    def busy(self) -> bool:
        with self._lock:
            return bool(self._busy)

    def close(self) -> None:
        self._closed = True

    def _run(self, key, work) -> None:
        value = None
        with self._room:
            if not self._closed:
                try:
                    value = work()
                except Exception as exc:        # offline, or an answer that makes no sense
                    log.info("could not look up %s: %s", key, exc)
        with self._lock:
            self._busy.discard(key)
        if not self._closed:
            self._answer(key, value)
