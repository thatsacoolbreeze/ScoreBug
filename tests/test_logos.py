import queue
import threading
import time

import pytest

from scorebug import logos
from scorebug.logos import PNG_SIGNATURE, PNG_TRAILER, LogoStore

URL = "https://a.espncdn.com/i/teamlogos/nfl/500/buf.png"
PNG = PNG_SIGNATURE + b"data" + PNG_TRAILER


class Store:
    def __init__(self, tmp_path, answer=PNG):
        self.time, self.answer, self.calls = 0.0, answer, []
        self.ready = queue.Queue()
        self.store = LogoStore(tmp_path, lambda u, p: self.ready.put((u, p)),
                               downloader=self.download, clock=lambda: self.time)

    def download(self, url):
        self.calls.append(url)
        if isinstance(self.answer, Exception):
            raise self.answer
        return self.answer

    def settle(self):
        deadline = time.monotonic() + 2
        while self.store._pending:
            assert time.monotonic() < deadline
            time.sleep(0.001)


def test_download_then_cached(tmp_path):
    s = Store(tmp_path)
    assert s.store.get(URL) is None
    url, path = s.ready.get(timeout=2)
    assert url == URL and path.read_bytes() == PNG and len(path.stem) == 64
    assert s.store.get(URL) == path and s.calls == [URL]
    assert [p.name for p in tmp_path.iterdir()] == [path.name]
    other = Store(tmp_path)
    assert other.store.get(URL) == path and other.calls == []


def test_concurrent_requests_are_merged(tmp_path):
    s = Store(tmp_path)
    gate = threading.Event()
    s.store._download = lambda url: (s.calls.append(url), gate.wait(2), PNG)[2]
    for _ in range(5):
        assert s.store.get(URL) is None
    gate.set()
    s.ready.get(timeout=2)
    assert s.calls == [URL]


@pytest.mark.parametrize("answer", [OSError("offline"), b"<html>", PNG + bytes(logos.MAX_LOGO_BYTES)])
def test_failures_wait_ten_minutes(tmp_path, answer):
    s = Store(tmp_path, answer)
    s.store.get(URL)
    s.settle()
    s.time = 599
    s.store.get(URL)
    s.settle()
    assert len(s.calls) == 1 and list(tmp_path.iterdir()) == []
    s.time, s.answer = 600, PNG
    s.store.get(URL)
    assert s.ready.get(timeout=2)[0] == URL


@pytest.mark.parametrize("url", ["", None, "http://a.espncdn.com/x.png", "https://evil.com/x.png"])
def test_refused_urls(tmp_path, url):
    s = Store(tmp_path)
    assert s.store.get(url) is None and s.calls == []


def test_close(tmp_path):
    s = Store(tmp_path)
    s.store.close()
    assert s.store.get(URL) is None and s.calls == []


def test_redirect_off_the_list_is_refused():
    with pytest.raises(ValueError):
        logos._SafeRedirect().redirect_request(None, None, 302, "", {}, "https://evil.com/x.png")


class Response:
    def __init__(self, body, length):
        self.body, self.headers = [body, b""], {"Content-Length": str(length)}

    def read1(self, size):
        return self.body.pop(0)

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


def test_short_body_is_refused(monkeypatch):
    class Opener:
        length = len(PNG) + 1

        def open(self, request, timeout):
            return Response(PNG, self.length)

    monkeypatch.setattr(logos.urllib.request, "build_opener", lambda *a: Opener())
    with pytest.raises(ValueError, match="cut short"):
        logos.download(URL)
    Opener.length = len(PNG)
    assert logos.download(URL) == PNG


def test_truncated_download_is_not_cached(tmp_path):
    s = Store(tmp_path, PNG[:-3])
    s.store.get(URL)
    s.settle()
    assert list(tmp_path.iterdir()) == []


@pytest.mark.parametrize("content", [b"", PNG[:-1], b"junk" + PNG_TRAILER])
def test_bad_cached_file_counts_as_missing(tmp_path, content):
    s = Store(tmp_path)
    s.store.path_for(URL).write_bytes(content)
    assert s.store.get(URL) is None
    assert s.ready.get(timeout=2)[1].read_bytes() == PNG


def test_reject_deletes_and_waits(tmp_path):
    s = Store(tmp_path)
    s.store.get(URL)
    _, path = s.ready.get(timeout=2)
    s.store.reject(URL)
    assert not path.exists() and s.store.get(URL) is None and len(s.calls) == 1
    s.time = 600
    s.store.get(URL)
    s.ready.get(timeout=2)
    assert len(s.calls) == 2
    s.store.reject("https://evil.com/x.png")


@pytest.mark.parametrize("url", ["https://a.espncdn.com/\ud800.png", "https://a.espncdn.com/\u00e9.png", 5, []])
def test_get_never_raises(tmp_path, url):
    s = Store(tmp_path)
    assert s.store.get(url) is None and s.calls == []
    s.store.reject(url)
