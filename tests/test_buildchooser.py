"""Tests for scripts/cronjobs/buildchooser.py. No network access."""
import datetime
import json

import pytest

import buildchooser as bc


def test_as_list():
    assert bc.as_list(None) == []
    assert bc.as_list('a, b ,,c') == ['a', 'b', 'c']
    assert bc.as_list(['a', ' b ', '']) == ['a', 'b']


@pytest.mark.parametrize('n,expected', [
    (None, None), (1, 'small'), (24, 'small'), (25, 'medium'),
    (69, 'medium'), (70, 'large'), (500, 'large'),
])
def test_size_bucket(n, expected):
    assert bc.size_bucket(n) == expected


@pytest.mark.parametrize('days,expected', [
    (0, 'very'), (180, 'very'), (181, 'active'), (540, 'active'), (541, 'quiet'),
])
def test_activity_bucket(days, expected):
    today = datetime.date(2026, 1, 1)
    assert bc.activity_bucket(today - datetime.timedelta(days=days), today) == expected


def test_activity_bucket_never_released():
    assert bc.activity_bucket(None, datetime.date(2026, 1, 1)) == 'quiet'


def test_classify_by_category():
    assert bc.classify(['hadoop'], '', bc.AREAS) == ['Big data & analytics']


def test_classify_by_description_regex():
    assert 'Streaming & messaging' in bc.classify([], 'A message broker', bc.AREAS)


def test_classify_no_match():
    assert bc.classify([], 'zzz', bc.AREAS) == []


def test_classify_can_match_several():
    out = bc.classify(['database'], 'a search engine', bc.AREAS)
    assert 'Databases & storage' in out
    assert 'Content, search & documents' in out


def test_language_bucket_table():
    assert bc.LANGUAGES['jdbc'] == 'Java'
    assert bc.LANGUAGES['c++'] == 'C / C++'


# ---- main() --------------------------------------------------------------

@pytest.fixture
def chooser(tmp_path, monkeypatch):
    monkeypatch.setattr(bc, 'JSON', str(tmp_path))
    monkeypatch.setattr(bc, 'OUT', str(tmp_path / 'chooser.json'))
    recent = (datetime.date.today() - datetime.timedelta(days=30)).isoformat()

    def w(name, obj):
        (tmp_path / name).write_text(json.dumps(obj))

    w('projects.json', {
        # committee entry plus a component with more releases: the committee id wins
        'foo': {'name': 'Apache Foo', 'pmc': 'foo', 'programming-language': ['java'],
                'shortdesc': 'A database server', 'release': [{}]},
        'foo-plugin': {'name': 'Foo Plugin', 'pmc': 'foo', 'release': [{}, {}, {}]},
        'bar': {'name': 'Apache Bar', 'pmc': 'bar', 'programming-language': ['java', 'cobol'],
                'shortdesc': 'A web framework library'},
        'old': {'name': 'Apache Old', 'pmc': 'attic', 'status': 'retired'},
        'ghost': {'name': 'Ghost', 'pmc': 'notacommittee'},
        'incubator-pod': {'name': 'Apache Pod', 'pmc': 'incubator', 'description': 'streaming thing'},
    })
    w('committees.json', [{'id': 'foo', 'established': '2001-01-01'},
                          {'id': 'bar', 'established': str(datetime.date.today().year) + '-01-01'}])
    this_month = datetime.date.today().strftime('%Y-%m')
    w('podlings.json', {'pod': {'description': 'streaming thing'},
                        'only': {'name': 'Only Podling', 'description': 'ml model training',
                                 'started': this_month}})
    w('releases.json', {'foo': {'Foo-1': recent}, 'bar': {'Bar-1': '2001-01-01'}})
    w('groups.json', {'foo': ['a'] * 30, 'bar': ['a'] * 5, 'pod': ['a'] * 3})
    bc.main()
    return json.loads((tmp_path / 'chooser.json').read_text())


def records(chooser):
    return {r['id']: r for r in chooser['projects']}


def test_one_record_per_committee(chooser):
    ids = records(chooser)
    assert 'foo' in ids
    assert 'foo-plugin' not in ids


def test_retired_and_unknown_committees_skipped(chooser):
    ids = records(chooser)
    assert 'old' not in ids
    assert 'ghost' not in ids


def test_podling_with_and_without_doap(chooser):
    ids = records(chooser)
    assert ids['incubator-pod']['maturity'] == ['incubating']
    assert ids['only']['podling'] is True


def test_new_flag(chooser):
    ids = records(chooser)
    assert ids['only']['new'] is True          # podling started this month
    assert ids['incubator-pod']['new'] is False  # no start date
    assert ids['foo']['new'] is False          # established 2001


def test_language_buckets(chooser):
    assert records(chooser)['bar']['language'] == ['Java', 'Other']


def test_size_maturity_activity(chooser):
    ids = records(chooser)
    assert ids['foo']['size'] == ['medium']
    assert ids['foo']['maturity'] == ['established']
    assert ids['foo']['activity'] == ['very']
    assert ids['bar']['size'] == ['small']
    assert ids['bar']['maturity'] == ['young']
    assert ids['bar']['activity'] == ['quiet']


def test_records_sorted_by_name(chooser):
    names = [r['name'].lower() for r in chooser['projects']]
    assert names == sorted(names)


def test_questions_only_have_options_with_enough_projects(chooser):
    for q in chooser['questions']:
        assert len(q['options']) >= 2
        for o in q['options']:
            if 'count' in o:
                assert o['count'] >= bc.MIN_OPTION_PROJECTS


def test_unchanged_data_does_not_rewrite_chooser_json(chooser, tmp_path):
    """Re-running with the same data must leave the file alone, even though 'generated' changes."""
    import os
    out = tmp_path / 'chooser.json'
    os.utime(out, (1000, 1000))
    bc.main()
    assert os.path.getmtime(out) == 1000
