"""Tests for scripts/cronjobs/parsecatalog.py. No network access."""
import json
import sys
import urllib.request

import pytest

import parsecatalog as pc


def write(path, obj):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(obj), encoding='utf-8')


# ---- small helpers -------------------------------------------------------

def test_as_list():
    assert pc.as_list(None) == []
    assert pc.as_list('a') == ['a']
    assert pc.as_list(['a', 'b']) == ['a', 'b']


def test_canonical_splits_and_dedups():
    valid = {'java': 'Java', 'python': 'Python'}
    assert pc.canonical('java, python,java', valid) == ['Java', 'Python']


def test_canonical_drops_placeholders():
    assert pc.canonical(['new_category', 'no-tlp-doap', ''], {}) == []


def test_canonical_strips_category_url_and_fixes_case():
    valid = {'big-data': 'big-data'}
    url = 'https://projects.apache.org/category/BIG-DATA'
    assert pc.canonical(url, valid) == ['big-data']


def test_canonical_keeps_unknown_values():
    assert pc.canonical('Brainfuck', {}) == ['Brainfuck']


def test_load_json_missing_and_bad(tmp_path):
    assert pc.load_json(tmp_path / 'nope.json', 'dflt') == 'dflt'
    bad = tmp_path / 'bad.json'
    bad.write_text('{not json')
    assert pc.load_json(bad, 'dflt') == 'dflt'


def test_load_json_ok(tmp_path):
    write(tmp_path / 'a.json', {'x': 1})
    assert pc.load_json(tmp_path / 'a.json') == {'x': 1}


# ---- fetch_catalog -------------------------------------------------------

class FakeResponse:
    def __init__(self, body):
        self.body = body

    def read(self):
        return self.body

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


def big_catalog(n=150):
    return {'p%d' % i: {'name': 'P%d' % i} for i in range(n)}


def test_fetch_catalog_local_file(tmp_path):
    f = tmp_path / 'c.json'
    write(f, {'a': {}})
    assert pc.fetch_catalog(str(f)) == {'a': {}}


def test_fetch_catalog_success_writes_cache(tmp_path, monkeypatch):
    data = big_catalog()
    monkeypatch.setattr(urllib.request, 'urlopen',
                        lambda req, timeout=0: FakeResponse(json.dumps(data).encode()))
    cache = tmp_path / 'sub' / 'cache.json'
    assert pc.fetch_catalog(url='http://x', cache=str(cache)) == data
    assert json.loads(cache.read_text()) == data


def test_fetch_catalog_network_error_uses_cache(tmp_path, monkeypatch):
    def boom(req, timeout=0):
        raise OSError('down')
    monkeypatch.setattr(urllib.request, 'urlopen', boom)
    cache = tmp_path / 'cache.json'
    write(cache, {'old': {}})
    assert pc.fetch_catalog(url='http://x', cache=str(cache)) == {'old': {}}


def test_fetch_catalog_truncated_response_uses_cache(tmp_path, monkeypatch):
    monkeypatch.setattr(urllib.request, 'urlopen',
                        lambda req, timeout=0: FakeResponse(b'{"a": {}}'))
    cache = tmp_path / 'cache.json'
    write(cache, {'old': {}})
    assert pc.fetch_catalog(url='http://x', cache=str(cache)) == {'old': {}}
    # the bad download must not overwrite the good cache
    assert json.loads(cache.read_text()) == {'old': {}}


def test_fetch_catalog_no_cache_exits(tmp_path, monkeypatch):
    def boom(req, timeout=0):
        raise OSError('down')
    monkeypatch.setattr(urllib.request, 'urlopen', boom)
    with pytest.raises(SystemExit):
        pc.fetch_catalog(url=pc.CATALOG_URL, cache=str(tmp_path / 'none.json'))


def test_fetch_catalog_optional_without_cache_returns_empty(tmp_path, monkeypatch):
    def boom(req, timeout=0):
        raise OSError('down')
    monkeypatch.setattr(urllib.request, 'urlopen', boom)
    assert pc.fetch_catalog(url='http://x', cache=str(tmp_path / 'none.json'), required=False) == {}


def test_fetch_catalog_uses_the_url_it_is_given(tmp_path, monkeypatch):
    seen = []

    def fake(req, timeout=0):
        seen.append(req.full_url)
        return FakeResponse(json.dumps(big_catalog()).encode())
    monkeypatch.setattr(urllib.request, 'urlopen', fake)
    pc.fetch_catalog(url='http://example.org/a.json', cache=str(tmp_path / 'c.json'))
    pc.fetch_catalog(url='http://example.org/b.json', cache=str(tmp_path / 'd.json'))
    assert seen == ['http://example.org/a.json', 'http://example.org/b.json']
    assert pc.CATALOG_URL == 'https://release-catalog.apache.org/project_releases.json'


# ---- main(): whole transformation ---------------------------------------

@pytest.fixture
def site(tmp_path, monkeypatch):
    """Point the module at a throwaway site tree."""
    foundation = tmp_path / 'site' / 'json' / 'foundation'
    projects_dir = tmp_path / 'site' / 'json' / 'projects'
    foundation.mkdir(parents=True)
    projects_dir.mkdir(parents=True)
    monkeypatch.setattr(pc, 'SITE', str(tmp_path / 'site'))
    monkeypatch.setattr(pc, 'FOUNDATION', str(foundation))
    monkeypatch.setattr(pc, 'PROJECTS_DIR', str(projects_dir))
    write(tmp_path / 'site' / 'validation.json',
          {'categories': {'big-data': {}, 'library': {}}, 'languages': {'Java': {}, 'Python': {}}})
    write(foundation / 'committees.json', [{'id': 'foo', 'name': 'Foo'}, {'id': 'bar', 'name': 'Bar'}])
    write(foundation / 'committees-retired.json', [{'id': 'gone'}])
    write(foundation / 'podlings.json', {})
    return tmp_path


def run_main(site, catalog, monkeypatch, *extra):
    cat = site / 'catalog.json'
    write(cat, catalog)
    monkeypatch.setattr(sys, 'argv', ['parsecatalog.py', '--file', str(cat)] + list(extra))
    pc.main()
    found = site / 'site' / 'json' / 'foundation'
    return (json.loads((found / 'projects.json').read_text()),
            json.loads((found / 'releases.json').read_text()),
            json.loads((found / 'catalog-report.json').read_text()))


CATALOG = {
    'foo': {
        'name': 'Apache Foo', 'pmc': 'foo', 'category': 'BIG-DATA, new_category',
        'programming-language': 'java',
        'release': [
            {'name': 'Apache Foo', 'revision': '1.0', 'created': '2020-01-01T00:00:00Z'},
            {'name': 'Apache Foo', 'revision': '2.0', 'created': '2022-05-06T00:00:00Z'},
        ],
    },
    'gone-thing': {'name': 'Apache Gone', 'pmc': 'gone'},
    'unknownpmc-x': {'name': 'Apache Old', 'pmc': 'unknownpmc'},
}


def test_main_writes_files(site, monkeypatch):
    projects, releases, report = run_main(site, CATALOG, monkeypatch)
    pdir = site / 'site' / 'json' / 'projects'
    assert (pdir / 'foo.json').exists()
    assert set(projects) >= {'foo', 'gone-thing', 'unknownpmc-x'}
    assert report['catalog_entries'] == 3


def test_main_normalises_fields(site, monkeypatch):
    projects, _, _ = run_main(site, CATALOG, monkeypatch)
    foo = projects['foo']
    assert foo['category'] == ['big-data']
    assert foo['programming-language'] == ['Java']
    assert foo['status'] == 'active'
    assert foo['source'] == 'release-catalog'
    # newest release first
    assert [r['revision'] for r in foo['release']] == ['2.0', '1.0']


def test_main_releases_shape(site, monkeypatch):
    _, releases, _ = run_main(site, CATALOG, monkeypatch)
    assert releases['foo'] == {'Foo-1.0': '2020-01-01', 'Foo-2.0': '2022-05-06'}


def test_main_retired_committee_goes_to_attic(site, monkeypatch):
    projects, _, report = run_main(site, CATALOG, monkeypatch)
    gone = projects['gone-thing']
    assert gone['pmc'] == 'attic'
    assert gone['status'] == 'retired'
    assert 'retired' in gone['category']
    # not on the Whimsy retired list, so it is reported as a pre-Whimsy retirement
    assert projects['unknownpmc-x']['pmc'] == 'attic'
    assert report['pre_whimsy_retired_to_attic'] == {'unknownpmc': 1}


def test_main_stub_for_committee_without_catalog_entry(site, monkeypatch):
    projects, _, report = run_main(site, CATALOG, monkeypatch)
    bar = projects['bar']
    assert bar['source'] == 'committees.json'
    assert bar['name'] == 'Apache Bar'
    assert bar['category'] == ['no-catalog-entry']
    assert 'bar' in report['stub_committees']


def test_main_dormant_becomes_retired(site, monkeypatch):
    cat = {'foo': {'name': 'Apache Foo', 'pmc': 'foo', 'status': 'dormant'}}
    projects, _, _ = run_main(site, cat, monkeypatch)
    assert projects['foo']['status'] == 'retired'


def test_main_non_pmc_owner_not_atticked(site, monkeypatch):
    cat = {'tooling-x': {'name': 'Apache X', 'pmc': 'tooling'}}
    projects, _, _ = run_main(site, cat, monkeypatch)
    assert projects['tooling-x']['pmc'] == 'tooling'


def test_main_podling_added(site, monkeypatch):
    found = site / 'site' / 'json' / 'foundation'
    write(found / 'podlings.json', {'pod': {'description': 'A  podling\n desc', 'homepage': 'http://pod'}})
    monkeypatch.setattr(pc, 'fetch_catalog',
                        lambda local_file=None, url=None, cache=None, minimum=100, required=True:
                        {'pod': {'name': 'Apache Pod'}} if url == pc.PODLING_CATALOG_URL else dict(CATALOG))
    monkeypatch.setattr(sys, 'argv', ['parsecatalog.py'])
    pc.main()
    projects = json.loads((found / 'projects.json').read_text())
    pod = projects['incubator-pod']
    assert pod['pmc'] == 'incubator'
    assert pod['description'] == 'A podling desc'
    assert pod['homepage'] == 'http://pod'


def test_main_deletes_obsolete_project_files(site, monkeypatch):
    pdir = site / 'site' / 'json' / 'projects'
    (pdir / 'stale.json').write_text('{}')
    run_main(site, CATALOG, monkeypatch)
    assert not (pdir / 'stale.json').exists()


def test_main_reports_new_and_dropped_ids(site, monkeypatch):
    found = site / 'site' / 'json' / 'foundation'
    write(found / 'projects.json', {'oldproj': {}})
    _, _, report = run_main(site, CATALOG, monkeypatch)
    assert report['dropped_ids'] == ['oldproj']
    assert 'foo' in report['new_ids']


def test_main_dry_run_writes_nothing(site, monkeypatch):
    cat = site / 'catalog.json'
    write(cat, CATALOG)
    monkeypatch.setattr(sys, 'argv', ['parsecatalog.py', '--file', str(cat), '--dry-run'])
    pc.main()
    assert not (site / 'site' / 'json' / 'projects' / 'foo.json').exists()
    assert not (site / 'site' / 'json' / 'foundation' / 'releases.json').exists()


def test_main_warns_when_entry_has_no_name(site, monkeypatch):
    _, _, report = run_main(site, {'foo': {'pmc': 'foo'}}, monkeypatch)
    assert 'foo: no name' in report['warnings']


def test_main_second_run_rewrites_nothing(site, monkeypatch):
    import os
    run_main(site, CATALOG, monkeypatch)
    files = [site / 'site' / 'json' / 'projects' / 'foo.json',
             site / 'site' / 'json' / 'foundation' / 'projects.json',
             site / 'site' / 'json' / 'foundation' / 'releases.json']
    for f in files:
        os.utime(f, (1000, 1000))
    run_main(site, CATALOG, monkeypatch)
    assert [os.path.getmtime(f) for f in files] == [1000, 1000, 1000]
