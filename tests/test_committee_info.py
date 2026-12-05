"""Tests for scripts/committee_info.py.

The module downloads its data when imported and caches it under data/cache
next to the script. To keep the real cache untouched, each test copies the
module into a temporary tree and imports it from there.
"""
import importlib.util
import json
import shutil
import urllib.request
from os.path import join

import pytest

from conftest import FakeResp, TRUNK

DATA = {'committees': {
    'foo': {'display_name': 'Foo', 'pmc': True, 'established': '03/2010 (something)',
            'chair': {'alice': {'name': 'Alice A'}}, 'report': ['January', 'April'],
            'roster': {'alice': {'name': 'Alice A', 'date': '2010-03-01'}}},
    'Perl': {'display_name': 'Perl', 'pmc': True, 'established': None,
             'chair': {}, 'report': ['Every month'], 'roster': {}},
    'board': {'display_name': 'Board', 'pmc': False, 'established': None,
              'chair': {}, 'report': [], 'roster': {}},
}}


@pytest.fixture
def ci(tmp_path, monkeypatch):
    (tmp_path / 'scripts').mkdir()
    (tmp_path / 'data' / 'cache').mkdir(parents=True)
    dest = tmp_path / 'scripts' / 'committee_info.py'
    shutil.copy(join(TRUNK, 'scripts', 'committee_info.py'), dest)
    body = json.dumps(DATA).encode()
    monkeypatch.setattr(urllib.request, 'urlopen',
                        lambda req: FakeResp(body, {'Last-Modified': 'Thu, 15 Nov 2012 16:38:51 GMT'}))
    spec = importlib.util.spec_from_file_location('committee_info_under_test', dest)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_import_downloads_to_cache(ci, tmp_path):
    assert (tmp_path / 'data' / 'cache' / 'committee-info.json').exists()
    assert ci.cidata == DATA


def test_committees_transforms_fields(ci):
    c = ci.committees()
    assert c['foo']['fullname'] == 'Apache Foo'
    assert c['foo']['established'] == '2010-03'        # mm/yyyy becomes yyyy-mm
    assert c['foo']['chair'] == {'nick': 'alice', 'name': 'Alice A'}
    assert c['foo']['reporting'] == 1
    assert c['Perl']['fullname'] == 'Apache mod_perl'
    assert c['Perl']['chair'] is None
    assert c['Perl']['reporting'] == 0
    assert c['Perl']['established'] is None


def test_chairs_only_pmcs_with_chair(ci):
    assert ci.chairs() == {'Apache Foo': 'Alice A'}


def test_cycles_only_pmcs(ci):
    assert ci.cycles() == {'foo': ['January', 'April'], 'Perl': ['Every month']}


def test_pmcnames(ci):
    assert ci.pmcnames() == {'foo': 'Foo', 'Perl': 'Perl'}


def test_pmcdates(ci):
    d = ci.pmcdates()
    assert d['foo']['pmc'] == ['03/2010 (something)', 1267401600]   # 2010-03-01 UTC
    assert d['foo']['roster']['alice'] == ['Alice A', 1267401600]
    assert 'board' not in d
    assert d['Perl']['pmc'] == [None, 0]
