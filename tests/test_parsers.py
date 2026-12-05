"""Tests for the cronjob scripts that do their work at import time.

Each script is run with runpy inside a throwaway copy of the directory layout
(see the `tree` fixture), with its network helpers replaced by fakes.
"""
import datetime
import io
import json
import os
import sys
import types

import pytest

import urlutils
from conftest import read_json, run_script, write_json

FOUNDATION = 'site/json/foundation'


def out(tree, name):
    return read_json(tree / FOUNDATION / name)


# ---- parsecommitters.py --------------------------------------------------

@pytest.fixture
def whimsy(monkeypatch):
    """Replace UrlCache so each Whimsy URL returns canned JSON."""
    docs = {}

    class FakeCache:
        def __init__(self, *a, **k):
            pass

        def get(self, url, name=None, encoding=None, errors=None, useFileModTime=False):
            return io.StringIO(json.dumps(docs[url.rsplit('/', 1)[1]]))

    monkeypatch.setattr(urlutils, 'UrlCache', FakeCache)
    docs.update({
        'public_ldap_people.json': {'people': {
            'alice': {'name': 'Alice A', 'createTimestamp': '20200315101010Z'},
            'bob': {'name': 'Bob B', 'createTimestamp': '19950101000000Z'},
        }},
        'member-info.json': {'members': {'alice': {}}},
        'public_ldap_projects.json': {'projects': {
            'committers': {'members': ['alice', 'bob'], 'owners': []},
            'foo': {'members': ['bob', 'alice'], 'owners': ['alice']},
            'newpod': {'members': ['bob'], 'owners': ['bob']},
            'grad': {'members': ['bob'], 'owners': ['bob']},
        }},
        'public_podling_status.json': {'podling': {'newpod': 'current', 'grad': 'graduated'}},
    })
    return docs


def test_parsecommitters_people_and_groups(tree, whimsy):
    run_script('parsecommitters.py')
    people = out(tree, 'people.json')
    assert people['alice'] == {'groups': ['foo', 'foo-pmc'], 'member': True, 'name': 'Alice A'}
    assert people['bob']['member'] is False
    # bob owns a graduated podling's PMC but not a current podling's
    assert 'grad-pmc' in people['bob']['groups']
    assert 'newpod-pmc' not in people['bob']['groups']


def test_parsecommitters_groups_sorted_and_no_committers_group(tree, whimsy):
    run_script('parsecommitters.py')
    groups = out(tree, 'groups.json')
    assert 'committers' not in groups
    assert groups['foo'] == ['alice', 'bob']
    assert groups['foo-pmc'] == ['alice']
    assert 'newpod-pmc' not in groups


def test_parsecommitters_names(tree, whimsy):
    run_script('parsecommitters.py')
    assert out(tree, 'people_name.json') == {'alice': 'Alice A', 'bob': 'Bob B'}


def test_parsecommitters_unknown_person_gets_placeholder(tree, whimsy, capsys):
    whimsy['public_ldap_projects.json']['projects']['foo']['members'].append('ghost')
    run_script('parsecommitters.py')
    assert out(tree, 'people_name.json')['ghost'] == '(Missing from LDAP people)'
    assert 'ghost' in capsys.readouterr().err


def test_parsecommitters_accounts_evolution(tree, whimsy):
    run_script('parsecommitters.py')
    acc = out(tree, 'accounts-evolution2.json')
    assert acc['1999-01'] == 1          # bob (1995) is folded into the first bucket
    assert acc['2020-03'] == 1          # alice
    now = datetime.datetime.now()
    assert max(acc) == '%04d-%02d' % (now.year, now.month)
    assert sum(acc.values()) == 2


def test_parsecommitters_bad_json_raises(tree, whimsy, monkeypatch):
    class BadCache:
        def __init__(self, *a, **k):
            pass

        def get(self, *a, **k):
            return io.StringIO('<html>proxy error</html>')

    monkeypatch.setattr(urlutils, 'UrlCache', BadCache)
    with pytest.raises(ValueError):
        run_script('parsecommitters.py')


# ---- podlings.py ---------------------------------------------------------

PODLINGS_XML = b"""<?xml version="1.0"?>
<podlings>
  <podling name="Alpha" resource="alpha" status="current" startdate="2020-03-15">
    <description>The alpha podling</description>
  </podling>
  <podling name="Beta" resource="beta" status="graduated" startdate="2019-01-02" enddate="2021-06-30">
    <description>The beta podling</description>
  </podling>
  <podling name="Gamma" resource="gamma" status="retired" startdate="2018-05-01" enddate="2019-02-10"/>
  <podling name="Delta" resource="delta" status="graduated" startdate="2017-07-07"/>
</podlings>
"""


@pytest.fixture
def podlings_xml(monkeypatch):
    class R:
        def read(self):
            return PODLINGS_XML
    monkeypatch.setattr(urlutils, 'URLopen', lambda url, **k: R())


def test_podlings_current(tree, podlings_xml):
    run_script('podlings.py')
    current = out(tree, 'podlings.json')
    assert list(current) == ['alpha']
    assert current['alpha'] == {
        'started': '2020-03', 'name': 'Apache Alpha (Incubating)', 'pmc': 'incubator',
        'description': 'The alpha podling', 'homepage': 'https://alpha.incubator.apache.org/',
        'podling': True}


def test_podlings_history(tree, podlings_xml):
    run_script('podlings.py')
    hist = out(tree, 'podlings-history.json')
    assert set(hist) == {'beta', 'gamma', 'delta'}
    assert hist['beta']['status'] == 'graduated'
    assert hist['beta']['ended'] == '2021-06'
    assert hist['gamma']['description'] == 'No description'
    assert hist['gamma']['ended'] == '2019-02'


def test_podlings_missing_end_date_defaults_to_start(tree, podlings_xml, capsys):
    run_script('podlings.py')
    assert out(tree, 'podlings-history.json')['delta']['ended'] == '2017-07'
    assert 'Delta did not specify a graduation date' in capsys.readouterr().out


# ---- parsereleases.py ----------------------------------------------------

def test_parsereleases_is_a_no_op(tree, capsys):
    run_script('parsereleases.py')
    assert 'nothing to do' in capsys.readouterr().out
    assert list((tree / FOUNDATION).iterdir()) == []


# ---- parseprojects.py ----------------------------------------------------

def test_parseprojects_runs_both_scripts_in_order(tree, monkeypatch):
    calls = []
    import subprocess
    monkeypatch.setattr(subprocess, 'call', lambda cmd, cwd=None: calls.append(os.path.basename(cmd[-1])) or 0)
    with pytest.raises(SystemExit) as e:
        run_script('parseprojects.py')
    assert calls == ['parsecatalog.py', 'buildchooser.py']
    assert e.value.code == 0


def test_parseprojects_stops_when_catalog_fails(tree, monkeypatch):
    calls = []
    import subprocess

    def fake(cmd, cwd=None):
        calls.append(os.path.basename(cmd[-1]))
        return 3
    monkeypatch.setattr(subprocess, 'call', fake)
    with pytest.raises(SystemExit) as e:
        run_script('parseprojects.py')
    assert calls == ['parsecatalog.py']
    assert 'not running buildchooser.py' in str(e.value.code)


# ---- generaterepos.py ----------------------------------------------------

requests = pytest.importorskip('requests')


class FakeHttp:
    def __init__(self, content=b'', fail=False):
        self.content, self.fail = content, fail

    def raise_for_status(self):
        if self.fail:
            raise requests.exceptions.HTTPError('boom')


@pytest.fixture
def repos_mod(monkeypatch):
    import generaterepos
    monkeypatch.setattr(generaterepos, 'repos', {})
    return generaterepos


def fake_get(monkeypatch, svn, git):
    def get(url, timeout=None):
        return svn if 'svn.apache.org' in url else git
    monkeypatch.setattr(requests, 'get', get)


SVN_HTML = b'<html><ul><li><a>abdera/</a></li><li><a>httpd/</a></li></ul></html>'
GIT_JSON = json.dumps({'projects': {'foo': {'repositories': ['foo', 'foo-site']}}}).encode()


def test_svn_parser_collects_li_entries(repos_mod):
    p = repos_mod.SVNRepoParser()
    p.feed(SVN_HTML.decode())
    assert repos_mod.repos == {
        'abdera-svn': 'https://svn.apache.org/repos/asf/abdera/',
        'httpd-svn': 'https://svn.apache.org/repos/asf/httpd/',
    }


def test_generaterepos_writes_svn_and_git(tree, repos_mod, monkeypatch):
    fake_get(monkeypatch, FakeHttp(SVN_HTML), FakeHttp(GIT_JSON))
    repos_mod.main()
    repos = out(tree, 'repositories.json')
    assert repos['foo-site'] == 'https://gitbox.apache.org/repos/asf/foo-site.git'
    assert repos['abdera-svn'] == 'https://svn.apache.org/repos/asf/abdera/'
    assert len(repos) == 4


def test_generaterepos_svn_failure_keeps_previous_file(tree, repos_mod, monkeypatch, capsys):
    path = tree / FOUNDATION / 'repositories.json'
    write_json(path, {'previous': 'kept'})
    fake_get(monkeypatch, FakeHttp(fail=True), FakeHttp(GIT_JSON))
    with pytest.raises(SystemExit):
        repos_mod.main()
    assert read_json(path) == {'previous': 'kept'}
    assert 'Unable to retrieve svn repos: boom' in capsys.readouterr().err


def test_generaterepos_git_failure_keeps_previous_file(tree, repos_mod, monkeypatch, capsys):
    path = tree / FOUNDATION / 'repositories.json'
    write_json(path, {'previous': 'kept'})
    fake_get(monkeypatch, FakeHttp(SVN_HTML), FakeHttp(fail=True))
    with pytest.raises(SystemExit):
        repos_mod.main()
    assert read_json(path) == {'previous': 'kept'}
    assert 'Unable to retrieve git repos: boom' in capsys.readouterr().err


# ---- sendmail.py ---------------------------------------------------------

def test_sendmail_builds_message(monkeypatch):
    import smtplib
    import sendmail
    sent = {}

    class FakeSMTP:
        def __init__(self, host, port):
            sent['hostport'] = (host, port)

        def sendmail(self, sender, rcpt, text):
            sent.update(sender=sender, rcpt=rcpt, text=text)

        def quit(self):
            sent['quit'] = True

    monkeypatch.setattr(smtplib, 'SMTP', FakeSMTP)
    sendmail.sendMail('Subj', 'Body', recipients=['a@x', 'b@x'], port=1025)
    assert sent['hostport'] == ('localhost', 1025)
    assert 'Subject: Subj' in sent['text']
    assert 'To: a@x,b@x' in sent['text']
    assert 'Reply-To: site-dev@apache.org' in sent['text']
    assert sent['quit']


# ---- parsecommitteeinfo.py -----------------------------------------------

COMMITTEES_XML = """<?xml version="1.0"?>
<locations><location>committees/foo.rdf</location><location>committees/bad.rdf</location></locations>
"""

FOO_RDF = """<?xml version="1.0"?>
<rdf:RDF xmlns:rdf="http://www.w3.org/1999/02/22-rdf-syntax-ns#"
         xmlns:asfext="http://projects.apache.org/ns/asfext#">
  <asfext:pmc rdf:about="foo">
    <asfext:charter>
      The mission   of Foo
      is foo.
    </asfext:charter>
  </asfext:pmc>
</rdf:RDF>
"""


@pytest.fixture
def ci(tree, monkeypatch):
    """Fake committee_info + sendmail modules and a data tree."""
    mails = []
    sm = types.ModuleType('sendmail')
    sm.sendMail = lambda msg, body='': mails.append(msg)
    monkeypatch.setitem(sys.modules, 'sendmail', sm)

    info = {
        'foo': {'fullname': 'Apache Foo', 'pmc': True, 'established': '2010-01',
                'chair': {'nick': 'alice', 'name': 'Alice'}, 'reporting': 1,
                'roster': {'alice': {'name': 'Alice', 'date': '2010-01-01'}},
                'site': 'https://foo.example.org/', 'description': 'Foo things'},
        'bar': {'fullname': 'Apache Bar', 'pmc': True, 'established': '2012-02',
                'chair': None, 'roster': {}, 'site': None, 'description': None},
        'board': {'fullname': 'Apache Board', 'pmc': False, 'established': '1999-01',
                  'roster': {}, 'site': None, 'description': None},
        'newbie': {'fullname': 'Apache Newbie', 'pmc': True, 'established': None,
                   'roster': {}, 'site': None, 'description': None},
    }
    ci_mod = types.ModuleType('committee_info')
    ci_mod.committees = lambda: info
    monkeypatch.setitem(sys.modules, 'committee_info', ci_mod)

    data = tree / 'data'
    (data / 'committees').mkdir()
    (data / 'committees.xml').write_text(COMMITTEES_XML)
    (data / 'committees' / 'foo.rdf').write_text(FOO_RDF)
    (data / 'committees' / 'bad.rdf').write_text('<not xml')
    write_json(tree / FOUNDATION / 'committees.json',
               [{'id': 'foo', 'name': 'Apache Foo'},
                {'id': 'oldpmc', 'name': 'Apache Old', 'chair': 'x', 'group': 'oldpmc',
                 'rdf': 'u', 'reporting': 1, 'established': '2001-01'}])
    write_json(tree / FOUNDATION / 'committees-retired.json',
               [{'id': 'bar', 'name': 'Apache Bar'}, {'id': 'kept', 'name': 'Kept'}])
    monkeypatch.setattr(sys, 'argv', ['parsecommitteeinfo.py', '--skipImageTest'])
    return types.SimpleNamespace(mails=mails, info=info)


def committees_by_id(tree):
    return {c['id']: c for c in out(tree, 'committees.json')}


def test_committeeinfo_builds_committee_entry(tree, ci):
    run_script('parsecommitteeinfo.py')
    foo = committees_by_id(tree)['foo']
    assert foo['name'] == 'Apache Foo'
    assert foo['chair'] == 'alice'
    assert foo['homepage'] == 'https://foo.example.org/'
    assert foo['shortdesc'] == 'Foo things'
    assert foo['charter'] == 'The mission of Foo is foo.'     # whitespace compressed
    assert foo['rdf'].endswith('/data/committees/foo.rdf')


def test_committeeinfo_defaults_for_missing_fields(tree, ci):
    run_script('parsecommitteeinfo.py')
    bar = committees_by_id(tree)['bar']
    assert bar['chair'] == ''
    assert bar['homepage'] == 'https://bar.apache.org/'
    assert 'shortdesc' not in bar
    assert 'rdf' not in bar


def test_committeeinfo_skips_non_pmc_and_unestablished(tree, ci):
    run_script('parsecommitteeinfo.py')
    assert set(committees_by_id(tree)) == {'foo', 'bar'}


def test_committeeinfo_emails_warnings_and_errors(tree, ci):
    run_script('parsecommitteeinfo.py')
    joined = '\n'.join(ci.mails)
    assert 'bar (Apache Bar) missing from https://www.apache.org/index.html' in joined
    assert 'missing from /data/committees.xml' in joined
    assert 'processing https://svn.apache.org/repos/asf/comdev/projects.apache.org/trunk/data/committees/bad.rdf' in joined      # unparsable RDF is reported, not fatal


def test_committeeinfo_rebooted_committee_leaves_retired_list(tree, ci):
    run_script('parsecommitteeinfo.py')
    retired = {c['id'] for c in out(tree, 'committees-retired.json')}
    assert 'bar' not in retired
    assert 'kept' in retired


def test_committeeinfo_newly_retired_committee(tree, ci):
    run_script('parsecommitteeinfo.py')
    old = {c['id']: c for c in out(tree, 'committees-retired.json')}['oldpmc']
    assert old['retired'] == datetime.date.today().strftime('%Y-%m')
    for k in ('chair', 'group', 'rdf', 'reporting'):
        assert k not in old
    assert old['established'] == '2001-01'
