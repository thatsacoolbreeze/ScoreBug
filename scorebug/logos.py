"""Download team logos once and keep them on disk.

The screen asks with get() while painting, so it never waits: it gets the cached
file or None, and on_ready says when to repaint.
"""
from __future__ import annotations

import hashlib
import logging
import queue
import threading
import time
import urllib.request
from pathlib import Path
from typing import Callable

from .espn import USER_AGENT, allowed_logo_url
from .settings import atomic_write

log = logging.getLogger(__name__)

MAX_LOGO_BYTES = 2 * 1024 * 1024
RETRY_SECONDS = 600
PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"
PNG_TRAILER = b"\x00\x00\x00\x00IEND\xaeB`\x82"   # the empty closing chunk
WORKERS = 3


def _whole_png(data: bytes) -> bool:
    return data.startswith(PNG_SIGNATURE) and data.endswith(PNG_TRAILER)


class _SafeRedirect(urllib.request.HTTPRedirectHandler):
    """A redirect must not lead where a direct request would be refused."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if not allowed_logo_url(newurl):
            raise ValueError("logo redirected off the allow-list")
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def download(url: str, timeout: float = 10) -> bytes:
    opener = urllib.request.build_opener(_SafeRedirect)
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    deadline = time.monotonic() + timeout * 2
    chunks, size = [], 0
    with opener.open(request, timeout=timeout) as response:
        while chunk := response.read1(65536):
            size += len(chunk)
            if size > MAX_LOGO_BYTES or time.monotonic() > deadline:
                raise ValueError("logo too large or too slow")
            chunks.append(chunk)
        length = response.headers.get("Content-Length")
    # read1 reports a dropped connection as a normal end, so count the bytes.
    if length is not None and int(length) != size:
        raise ValueError("logo cut short")
    return b"".join(chunks)


class LogoStore:
    def __init__(self, cache_dir: Path, on_ready: Callable[[str, Path], None], *,
                 downloader: Callable[[str], bytes] = download,
                 clock: Callable[[], float] = time.monotonic):
        self._dir = Path(cache_dir)
        self._on_ready = on_ready
        self._download = downloader
        self._clock = clock
        self._lock = threading.Lock()
        self._ready: dict[str, Path] = {}     # verified this run
        self._pending: set[str] = set()
        self._failed: dict[str, float] = {}   # url -> earliest retry
        self._closed = False
        # Own daemon threads: an executor would hold up exit until downloads end.
        self._jobs: queue.SimpleQueue = queue.SimpleQueue()
        self._workers = 0

    def path_for(self, url: str) -> Path:
        return self._dir / (hashlib.sha256(url.encode("utf-8")).hexdigest() + ".png")

    def get(self, url: str) -> Path | None:
        """The cached file now, else None and a download starts. Never raises."""
        try:
            return self._lookup(url)
        except Exception:  # called while painting: a logo is never worth a crash
            log.exception("logo lookup failed")
            return None

    def _lookup(self, url: str) -> Path | None:
        if not allowed_logo_url(url):
            return None
        with self._lock:
            if path := self._ready.get(url):
                return path
            if self._closed or url in self._pending:
                return None
        path = self.path_for(url)
        try:
            with open(path, "rb") as stream:
                cached = _whole_png(stream.read(MAX_LOGO_BYTES + 1))
        except OSError:
            cached = False
        with self._lock:
            waiting = self._clock() < self._failed.get(url, float("-inf"))
            if cached and not waiting:
                self._ready[url] = path
                return path
            if self._closed or url in self._pending or waiting:
                return None
            if self._workers < WORKERS:
                threading.Thread(target=self._serve, name="logo", daemon=True).start()
                self._workers += 1
            self._pending.add(url)
            self._jobs.put(url)
        return None

    def reject(self, url: str) -> None:
        """The screen could not decode this file: drop it and retry later."""
        if not allowed_logo_url(url):
            return
        with self._lock:
            self._ready.pop(url, None)
            self._failed[url] = self._clock() + RETRY_SECONDS
        try:
            self.path_for(url).unlink(missing_ok=True)
        except OSError:
            log.warning("could not delete a bad logo", exc_info=True)

    def _serve(self) -> None:
        while (url := self._jobs.get()) is not None and not self._closed:
            self._work(url)

    def _work(self, url: str) -> None:
        path = self.path_for(url)
        try:
            data = self._download(url)
            if len(data) > MAX_LOGO_BYTES or not _whole_png(data):
                raise ValueError("not a small, whole PNG")
            atomic_write(path, data)
        except Exception as exc:
            log.info("logo failed: %s", exc)
            with self._lock:
                self._failed[url] = self._clock() + RETRY_SECONDS
                self._pending.discard(url)
            return
        with self._lock:
            self._ready[url] = path
            self._pending.discard(url)
            self._failed.pop(url, None)
            if self._closed:
                return
        try:
            self._on_ready(url, path)
        except Exception:
            log.exception("on_ready failed")

    def close(self) -> None:
        """Stop starting downloads; does not wait for those in progress."""
        with self._lock:
            self._closed = True
            for _ in range(self._workers):
                self._jobs.put(None)
