"""Tests for download retries and for which errors are caught.

time.sleep is replaced in conftest.py (the `sleeps` fixture), so these run instantly.
"""
import email.message
import json
import socket
import urllib.error
import urllib.request
from http.client import IncompleteRead

import pytest

import parsecatalog as pc
import urlutils as uu
from conftest import FakeResp


def http_error(code, retry_after=None):
    headers = email.message.Message()
    if retry_after is not None:
        headers['Retry-After'] = str(retry_after)
    return urllib.error.HTTPError('http://x', code, 'msg', headers, None)


class Flaky:
    """Callable that raises each item of `script` in turn, then returns 'ok'."""

    def __init__(self, *script):
        self.script = list(script)
        self.calls = 0

    def __call__(self):
        self.calls += 1
        if self.script:
            raise self.script.pop(0)
        return 'ok'


# ---- is_transient ---------------------------------------------------------

@pytest.mark.parametrize('err', [
    http_error(429), http_error(500), http_error(502), http_error(503), http_error(504),
    urllib.error.URLError('dns'), socket.timeout(), ConnectionResetError(), IncompleteRead(b''),
])
def test_transient_errors(err):
    assert uu.is_transient(err)


@pytest.mark.parametrize('err', [
    http_error(404), http_error(403), http_error(304), http_error(400),
    KeyError('x'), TypeError('bug'), RuntimeError('bug'),
])
def test_permanent_errors(err):
    assert not uu.is_transient(err)


# ---- with_retries ---------------------------------------------------------

def test_success_first_time_no_wait(sleeps):
    f = Flaky()
    assert uu.with_retries(f) == 'ok'
    assert f.calls == 1
    assert sleeps == []


def test_retries_then_succeeds_with_doubling_waits(sleeps):
    f = Flaky(http_error(503), socket.timeout(), http_error(429))
    assert uu.with_retries(f) == 'ok'
    assert f.calls == 4
    assert sleeps == [10, 20, 40]


def test_gives_up_after_retries_and_raises_last_error(sleeps):
    f = Flaky(*[http_error(503)] * 20)
    with pytest.raises(urllib.error.HTTPError) as e:
        uu.with_retries(f)
    assert e.value.code == 503
    assert f.calls == uu.RETRIES + 1
    assert len(sleeps) == uu.RETRIES


def test_custom_retries_and_delay(sleeps):
    f = Flaky(*[http_error(503)] * 20)
    with pytest.raises(urllib.error.HTTPError):
        uu.with_retries(f, retries=2, delay=1)
    assert f.calls == 3
    assert sleeps == [1, 2]


def test_zero_retries_means_one_attempt(sleeps):
    f = Flaky(http_error(503))
    with pytest.raises(urllib.error.HTTPError):
        uu.with_retries(f, retries=0)
    assert f.calls == 1
    assert sleeps == []


def test_not_found_is_not_retried(sleeps):
    f = Flaky(http_error(404))
    with pytest.raises(urllib.error.HTTPError):
        uu.with_retries(f)
    assert f.calls == 1
    assert sleeps == []


def test_programming_errors_are_not_retried(sleeps):
    f = Flaky(KeyError('oops'))
    with pytest.raises(KeyError):
        uu.with_retries(f)
    assert f.calls == 1


def test_retry_after_header_is_honoured(sleeps):
    f = Flaky(http_error(429, retry_after=7))
    uu.with_retries(f)
    assert sleeps == [7]


def test_retry_after_is_capped(sleeps):
    f = Flaky(http_error(429, retry_after=100000))
    uu.with_retries(f)
    assert sleeps == [uu.MAX_WAIT]


def test_unusable_retry_after_falls_back_to_backoff(sleeps):
    f = Flaky(http_error(429, retry_after='Wed, 21 Oct 2026 07:28:00 GMT'))
    uu.with_retries(f)
    assert sleeps == [10]


def test_custom_transient_predicate(sleeps):
    f = Flaky(ValueError('bad'))
    assert uu.with_retries(f, transient=lambda e: isinstance(e, ValueError)) == 'ok'
    assert f.calls == 2


def test_each_retry_is_logged(sleeps, capsys):
    uu.with_retries(Flaky(http_error(503)), label='http://x/y')
    out = capsys.readouterr().out
    assert 'http://x/y' in out and 'retry 1 of' in out


# ---- getIfNewer / URLexists use it ----------------------------------------

@pytest.fixture
def opener(monkeypatch):
    """urlutils.urlopen replaced by a scripted fake. .script holds results in order."""
    class Opener:
        script = []
        calls = 0

        def __call__(self, req, timeout=None):
            self.calls += 1
            r = self.script.pop(0) if self.script else FakeResp(b'ok')
            if isinstance(r, Exception):
                raise r
            return r
    o = Opener()
    o.script = []
    monkeypatch.setattr(uu, 'urlopen', o)
    return o


def test_get_if_newer_retries_server_error(opener, sleeps):
    opener.script = [http_error(503), http_error(502)]
    _, resp = uu.getIfNewer('http://x', silent=True)
    assert resp.read() == b'ok'
    assert opener.calls == 3
    assert len(sleeps) == 2


def test_get_if_newer_retries_timeout(opener, sleeps):
    opener.script = [socket.timeout('timed out')]
    _, resp = uu.getIfNewer('http://x', silent=True)
    assert resp.read() == b'ok'


def test_get_if_newer_404_not_retried(opener, sleeps):
    opener.script = [http_error(404)]
    with pytest.raises(urllib.error.HTTPError):
        uu.getIfNewer('http://x', silent=True)
    assert opener.calls == 1


def test_get_if_newer_304_not_retried_and_still_means_unchanged(opener, sleeps):
    opener.script = [http_error(304)]
    last, resp = uu.getIfNewer('http://x', sinceTime='T', silent=True)
    assert (last, resp) == ('T', None)
    assert opener.calls == 1


def test_get_if_newer_429_retried_then_raised(opener, sleeps, capsys):
    opener.script = [http_error(429)] * 20
    with pytest.raises(urllib.error.HTTPError):
        uu.getIfNewer('http://x', silent=True)
    assert opener.calls == uu.RETRIES + 1
    assert '429' in capsys.readouterr().out


def test_url_exists_false_after_timeouts(opener, sleeps):
    opener.script = [socket.timeout()] * 20
    assert uu.URLexists('http://x') is False


def test_url_exists_false_for_malformed_url(opener):
    opener.script = [ValueError('unknown url type')]
    assert uu.URLexists('nonsense') is False


def test_url_exists_does_not_hide_bugs(opener):
    opener.script = [TypeError('bug in our code')]
    with pytest.raises(TypeError):
        uu.URLexists('http://x')


# ---- parsecatalog.fetch_catalog ------------------------------------------

def catalog_body(n=150):
    return json.dumps({'p%d' % i: {} for i in range(n)}).encode()


class FakeUrlResponse(FakeResp):
    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


def script_urlopen(monkeypatch, *results):
    calls = []
    results = list(results)

    def fake(req, timeout=0):
        calls.append(req.full_url)
        r = results.pop(0)
        if isinstance(r, Exception):
            raise r
        return FakeUrlResponse(r)
    monkeypatch.setattr(urllib.request, 'urlopen', fake)
    return calls


def test_fetch_catalog_retries_then_succeeds(tmp_path, monkeypatch, sleeps):
    calls = script_urlopen(monkeypatch, http_error(503), socket.timeout(), catalog_body())
    data = pc.fetch_catalog(url='http://x', cache=str(tmp_path / 'c.json'))
    assert len(data) == 150
    assert len(calls) == 3
    assert sleeps == [10, 20]


def test_fetch_catalog_retries_truncated_download(tmp_path, monkeypatch, sleeps):
    calls = script_urlopen(monkeypatch, b'{"a": {}}', b'{"a": ', catalog_body())
    assert len(pc.fetch_catalog(url='http://x', cache=str(tmp_path / 'c.json'))) == 150
    assert len(calls) == 3


def test_fetch_catalog_falls_back_to_cache_after_all_retries(tmp_path, monkeypatch, sleeps):
    cache = tmp_path / 'c.json'
    cache.write_text('{"old": {}}')
    calls = script_urlopen(monkeypatch, *[http_error(503)] * (uu.RETRIES + 1))
    assert pc.fetch_catalog(url='http://x', cache=str(cache)) == {'old': {}}
    assert len(calls) == uu.RETRIES + 1


def test_fetch_catalog_404_goes_straight_to_cache(tmp_path, monkeypatch, sleeps):
    cache = tmp_path / 'c.json'
    cache.write_text('{"old": {}}')
    calls = script_urlopen(monkeypatch, http_error(404))
    assert pc.fetch_catalog(url='http://x', cache=str(cache)) == {'old': {}}
    assert len(calls) == 1


def test_fetch_catalog_does_not_hide_bugs(tmp_path, monkeypatch):
    script_urlopen(monkeypatch, RuntimeError('bug'))
    with pytest.raises(RuntimeError):
        pc.fetch_catalog(url='http://x', cache=str(tmp_path / 'c.json'))


# ---- generaterepos ----------------------------------------------------------

def test_generaterepos_retries_server_errors(monkeypatch, sleeps):
    requests = pytest.importorskip('requests')
    import generaterepos as gr

    class Resp:
        def __init__(self, status):
            self.status_code = status
            self.content = b'ok'

        def raise_for_status(self):
            if self.status_code >= 400:
                raise requests.exceptions.HTTPError('boom', response=self)

    codes = [503, 429, 200]
    seen = []

    def get(url, timeout=None):
        seen.append(url)
        return Resp(codes.pop(0))
    monkeypatch.setattr(requests, 'get', get)
    assert gr.fetch('http://x').content == b'ok'
    assert len(seen) == 3
    assert sleeps == [10, 20]


def test_generaterepos_does_not_retry_404(monkeypatch, sleeps):
    requests = pytest.importorskip('requests')
    import generaterepos as gr

    class Resp:
        status_code = 404

        def raise_for_status(self):
            raise requests.exceptions.HTTPError('nf', response=self)

    seen = []
    monkeypatch.setattr(requests, 'get', lambda url, timeout=None: seen.append(url) or Resp())
    with pytest.raises(requests.exceptions.HTTPError):
        gr.fetch('http://x')
    assert len(seen) == 1


def test_generaterepos_retries_connection_errors(monkeypatch, sleeps):
    requests = pytest.importorskip('requests')
    import generaterepos as gr

    class Ok:
        content = b'ok'

        def raise_for_status(self):
            pass

    results = [requests.exceptions.ConnectionError('reset'), requests.exceptions.Timeout('slow'), Ok()]

    def get(url, timeout=None):
        r = results.pop(0)
        if isinstance(r, Exception):
            raise r
        return r
    monkeypatch.setattr(requests, 'get', get)
    assert gr.fetch('http://x').content == b'ok'
