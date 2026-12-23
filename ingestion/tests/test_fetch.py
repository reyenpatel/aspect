import io
import urllib.error
from email.message import Message

import pytest
from conditions_ingest.fetch import Fetcher, SourceError


def http_error(code, retry_after=None):
    h = Message()
    if retry_after:
        h["Retry-After"] = retry_after
    return urllib.error.HTTPError("https://x.test/a", code, "", h, io.BytesIO())


def scripted(*steps):
    calls = []

    def opener(url, timeout):
        calls.append(url)
        step = steps[min(len(calls), len(steps)) - 1]
        if isinstance(step, Exception):
            raise step
        return step

    return opener, calls


def test_retries_outages_then_succeeds():
    slept = []
    opener, calls = scripted(urllib.error.URLError("down"), http_error(503), b'{"a": 1}')
    assert Fetcher(opener, slept.append).json("https://x.test/a") == {"a": 1}
    assert len(calls) == 3
    assert slept


def test_honours_retry_after():
    slept = []
    opener, _ = scripted(http_error(429, "17"), b"ok")
    Fetcher(opener, slept.append).get("https://x.test/a")
    assert 17.0 in slept


def test_client_errors_are_not_retried():
    opener, calls = scripted(http_error(404))
    with pytest.raises(SourceError, match="404"):
        Fetcher(opener, lambda s: None).get("https://x.test/a")
    assert len(calls) == 1


def test_one_download_per_cycle_even_when_it_fails():
    opener, calls = scripted(b"x")
    f = Fetcher(opener, lambda s: None)
    f.get("https://x.test/a")
    f.get("https://x.test/a")
    assert len(calls) == 1
    opener, calls = scripted(TimeoutError("slow"))
    f = Fetcher(opener, lambda s: None, attempts=2)
    for _ in range(2):
        with pytest.raises(SourceError):
            f.get("https://x.test/a")
    assert len(calls) == 2


def test_bad_json_is_a_source_error():
    opener, _ = scripted(b"<html>maintenance</html>")
    with pytest.raises(SourceError, match="not valid JSON"):
        Fetcher(opener, lambda s: None).json("https://x.test/a")


def test_avalanche_org_requests_are_ten_seconds_apart():
    slept = []
    opener, _ = scripted(b"x")
    f = Fetcher(opener, slept.append)
    f.get("https://api.avalanche.org/a")
    f.get("https://api.avalanche.org/b")
    assert slept[0] == pytest.approx(10, abs=0.5)
