"""Tests for scripts/cronjobs/urlutils.py. urlopen is replaced by a fake."""
import email.message
import os
import time
import urllib.error

import pytest

import urlutils as uu
from conftest import FakeResp

LAST_MOD = 'Thu, 15 Nov 2012 16:38:51 GMT'
LAST_MOD_EPOCH = 1352997531


def http_error(code):
    return urllib.error.HTTPError('http://x', code, 'msg', email.message.Message(), None)


@pytest.fixture
def fake_urlopen(monkeypatch):
    """Install a fake urlopen. Returns a list that records each Request."""
    class Calls(list):
        pass

    calls = Calls()
    state = {'result': FakeResp(b'hello', {'Last-Modified': LAST_MOD})}

    def fake(req, timeout=None):
        calls.append(req)
        r = state['result']
        if isinstance(r, Exception):
            raise r
        return r

    monkeypatch.setattr(uu, 'urlopen', fake)
    calls.state = state
    return calls


# ---- small helpers -------------------------------------------------------

def test_mod_date_format():
    assert uu.mod_date(LAST_MOD_EPOCH) == LAST_MOD


def test_mod_date_negative_is_none():
    assert uu.mod_date(-1) is None


def test_is_http_not_found():
    assert uu.isHTTPNotFound(http_error(404))
    assert not uu.isHTTPNotFound(http_error(500))
    assert not uu.isHTTPNotFound(ValueError())


def test_touch_file_sets_mtime(tmp_path):
    f = tmp_path / 'f'
    f.write_text('x')
    uu.touchFile(str(f), 1000)
    assert os.path.getmtime(f) == 1000


def test_find_rel_path(tmp_path, monkeypatch):
    (tmp_path / 'a' / 'b').mkdir(parents=True)
    (tmp_path / 'data').mkdir()
    (tmp_path / 'a' / 'b').joinpath('x').mkdir()
    monkeypatch.chdir(tmp_path / 'a' / 'b')
    assert uu.findRelPath('x') == './x'
    # data/ is two levels up
    assert uu.findRelPath('data').replace('\\', '/') == '../../data'


def test_find_rel_path_missing(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    with pytest.raises(OSError):
        uu.findRelPath('nonexistent-dir')


# ---- getIfNewer / URLopen / URLexists -----------------------------------

def test_get_if_newer_returns_lastmod_and_response(fake_urlopen):
    last, resp = uu.getIfNewer('http://x', silent=True)
    assert last == LAST_MOD
    assert resp.read() == b'hello'


def test_get_if_newer_sends_if_modified_since(fake_urlopen):
    uu.getIfNewer('http://x', sinceTime=LAST_MOD, silent=True)
    assert fake_urlopen[0].get_header('If-modified-since') == LAST_MOD


def test_get_if_newer_no_header_when_no_sincetime(fake_urlopen):
    uu.getIfNewer('http://x', silent=True)
    assert not fake_urlopen[0].has_header('If-modified-since')


def test_get_if_newer_missing_lastmod_is_none(fake_urlopen):
    fake_urlopen.state['result'] = FakeResp(b'x', {})
    last, _ = uu.getIfNewer('http://x', silent=True)
    assert last is None


def test_get_if_newer_empty_lastmod_is_none(fake_urlopen):
    fake_urlopen.state['result'] = FakeResp(b'x', {'Last-Modified': ''})
    last, _ = uu.getIfNewer('http://x', silent=True)
    assert last is None


def test_get_if_newer_304_returns_no_response(fake_urlopen):
    fake_urlopen.state['result'] = http_error(304)
    last, resp = uu.getIfNewer('http://x', sinceTime=LAST_MOD, silent=True)
    assert resp is None
    assert last == LAST_MOD


def test_get_if_newer_404_raises(fake_urlopen):
    fake_urlopen.state['result'] = http_error(404)
    with pytest.raises(urllib.error.HTTPError):
        uu.getIfNewer('http://x', silent=True)


def test_get_if_newer_429_prints_then_raises(fake_urlopen, capsys):
    fake_urlopen.state['result'] = http_error(429)
    with pytest.raises(urllib.error.HTTPError):
        uu.getIfNewer('http://x', silent=True)
    assert '429' in capsys.readouterr().out


def test_get_if_newer_decodes_text(fake_urlopen):
    fake_urlopen.state['result'] = FakeResp('caf\u00e9'.encode('utf-8'), {})
    _, resp = uu.getIfNewer('http://x', encoding='utf-8', silent=True)
    assert resp.read() == 'caf\u00e9'


def test_urlopen_returns_response_only(fake_urlopen):
    assert uu.URLopen('http://x').read() == b'hello'


def test_url_exists_uses_head(fake_urlopen):
    assert uu.URLexists('http://x') is True
    assert fake_urlopen[0].get_method() == 'HEAD'


def test_url_exists_false_on_error(fake_urlopen):
    fake_urlopen.state['result'] = http_error(404)
    assert uu.URLexists('http://x') is False


# ---- UrlCache ------------------------------------------------------------

def test_cache_missing_dir_raises(tmp_path):
    with pytest.raises(OSError):
        uu.UrlCache(cachedir=str(tmp_path / 'nope'))


def test_cache_downloads_and_sets_mtime(tmp_path, fake_urlopen):
    c = uu.UrlCache(cachedir=str(tmp_path), silent=True)
    with c.get('http://x/f.txt', 'f.txt') as f:
        assert f.read() == b'hello'
    assert (tmp_path / 'f.txt').read_bytes() == b'hello'
    assert os.path.getmtime(tmp_path / 'f.txt') == LAST_MOD_EPOCH
    assert not (tmp_path / 'f.txt.tmp').exists()


def test_cache_text_mode(tmp_path, fake_urlopen):
    c = uu.UrlCache(cachedir=str(tmp_path), silent=True)
    with c.get('http://x/f.txt', 'f.txt', encoding='utf-8') as f:
        assert f.read() == 'hello'


def test_cache_recent_check_skips_network(tmp_path, fake_urlopen):
    c = uu.UrlCache(cachedir=str(tmp_path), interval=300, silent=True)
    c.get('http://x/f.txt', 'f.txt').close()
    assert len(fake_urlopen) == 1
    c.get('http://x/f.txt', 'f.txt').close()
    assert len(fake_urlopen) == 1


def test_cache_interval_zero_always_checks(tmp_path, fake_urlopen):
    c = uu.UrlCache(cachedir=str(tmp_path), interval=0, silent=True)
    c.get('http://x/f.txt', 'f.txt').close()
    c.get('http://x/f.txt', 'f.txt').close()
    assert len(fake_urlopen) == 2


def test_cache_interval_minus_one_downloads_once(tmp_path, fake_urlopen):
    c = uu.UrlCache(cachedir=str(tmp_path), interval=-1, silent=True)
    c.get('http://x/f.txt', 'f.txt').close()
    c.get('http://x/f.txt', 'f.txt').close()
    assert len(fake_urlopen) == 1


def test_cache_stale_marker_triggers_recheck(tmp_path, fake_urlopen):
    c = uu.UrlCache(cachedir=str(tmp_path), interval=300, silent=True)
    c.get('http://x/f.txt', 'f.txt').close()
    old = time.time() - 1000
    os.utime(tmp_path / '.f.txt', (old, old))
    c.get('http://x/f.txt', 'f.txt').close()
    assert len(fake_urlopen) == 2


def test_cache_304_keeps_existing_file(tmp_path, fake_urlopen):
    c = uu.UrlCache(cachedir=str(tmp_path), interval=0, silent=True)
    c.get('http://x/f.txt', 'f.txt').close()
    fake_urlopen.state['result'] = http_error(304)
    with c.get('http://x/f.txt', 'f.txt') as f:
        assert f.read() == b'hello'
    # the second request carried If-Modified-Since from the file's mtime
    assert fake_urlopen[1].get_header('If-modified-since') == LAST_MOD


def test_cache_error_propagates_and_keeps_old_file(tmp_path, fake_urlopen):
    c = uu.UrlCache(cachedir=str(tmp_path), interval=0, silent=True)
    c.get('http://x/f.txt', 'f.txt').close()
    fake_urlopen.state['result'] = http_error(500)
    with pytest.raises(urllib.error.HTTPError):
        c.get('http://x/f.txt', 'f.txt')
    assert (tmp_path / 'f.txt').read_bytes() == b'hello'


def test_cache_undated_response_gets_epoch_mtime(tmp_path, fake_urlopen):
    fake_urlopen.state['result'] = FakeResp(b'x', {})
    c = uu.UrlCache(cachedir=str(tmp_path), silent=True)
    c.get('http://x/f.txt', 'f.txt').close()
    assert os.path.getmtime(tmp_path / 'f.txt') == 0


def test_cache_name_none_uses_url_basename(tmp_path, fake_urlopen):
    c = uu.UrlCache(cachedir=str(tmp_path), silent=True)
    c.get('http://x/dir/data.json', None).close()
    assert (tmp_path / 'data.json').exists()


def test_cache_name_none_without_path_uses_sanitised_url(tmp_path, fake_urlopen):
    c = uu.UrlCache(cachedir=str(tmp_path), silent=True)
    c.get('http://x.example.org/', None).close()
    assert (tmp_path / 'http_x_example_org_').exists()


def test_cache_delete_file(tmp_path, fake_urlopen):
    c = uu.UrlCache(cachedir=str(tmp_path), silent=True)
    c.get('http://x/f.txt', 'f.txt').close()
    c._deleteCacheFile('f.txt')
    assert not (tmp_path / 'f.txt').exists()
    assert not (tmp_path / '.f.txt').exists()
    c._deleteCacheFile('f.txt')   # deleting twice is fine
