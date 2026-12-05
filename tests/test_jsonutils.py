"""Tests for jsonutils.write_json (atomic, skip-if-unchanged writes)."""
import json
import os
import sys

import pytest

import jsonutils as ju
from conftest import read_json

FMT = dict(sort_keys=True, indent=0, ensure_ascii=False)


def test_writes_new_file(tmp_path):
    p = str(tmp_path / 'a.json')
    assert ju.write_json({'b': 1, 'a': 'caf\u00e9'}, p, **FMT) is True
    assert read_json(p) == {'a': 'caf\u00e9', 'b': 1}


def test_output_matches_json_dump_byte_for_byte(tmp_path):
    data = {'z': [1, 2], 'a': {'k': 'caf\u00e9'}}
    p = tmp_path / 'a.json'
    ju.write_json(data, str(p), **FMT)
    expected = tmp_path / 'expected.json'
    with open(expected, 'w', encoding='utf-8') as f:
        json.dump(data, f, **FMT)
    assert p.read_bytes() == expected.read_bytes()


def test_unchanged_content_is_not_rewritten(tmp_path):
    p = str(tmp_path / 'a.json')
    ju.write_json({'a': 1}, p, **FMT)
    os.utime(p, (1000, 1000))
    assert ju.write_json({'a': 1}, p, **FMT) is False
    assert os.path.getmtime(p) == 1000


def test_changed_content_is_rewritten(tmp_path):
    p = str(tmp_path / 'a.json')
    ju.write_json({'a': 1}, p, **FMT)
    assert ju.write_json({'a': 2}, p, **FMT) is True
    assert read_json(p) == {'a': 2}


def test_ignore_keys_skips_write_when_only_ignored_key_differs(tmp_path):
    p = str(tmp_path / 'a.json')
    ju.write_json({'generated': 'monday', 'x': [1]}, p, indent=1)
    os.utime(p, (1000, 1000))
    assert ju.write_json({'generated': 'tuesday', 'x': [1]}, p, ignore_keys=('generated',), indent=1) is False
    assert read_json(p)['generated'] == 'monday'
    assert os.path.getmtime(p) == 1000


def test_ignore_keys_still_writes_when_other_data_differs(tmp_path):
    p = str(tmp_path / 'a.json')
    ju.write_json({'generated': 'monday', 'x': [1]}, p, indent=1)
    assert ju.write_json({'generated': 'tuesday', 'x': [2]}, p, ignore_keys=('generated',), indent=1) is True
    assert read_json(p) == {'generated': 'tuesday', 'x': [2]}


def test_unreadable_existing_file_is_replaced(tmp_path):
    p = tmp_path / 'a.json'
    p.write_bytes(b'\xff\xfe not utf8 \x00')
    assert ju.write_json({'a': 1}, str(p)) is True
    assert read_json(p) == {'a': 1}


def test_no_temp_file_left_behind(tmp_path):
    ju.write_json({'a': 1}, str(tmp_path / 'a.json'))
    assert os.listdir(tmp_path) == ['a.json']


def test_failure_keeps_old_file_and_removes_temp(tmp_path):
    p = tmp_path / 'a.json'
    ju.write_json({'a': 1}, str(p))
    with pytest.raises(TypeError):
        ju.write_json({'a': object()}, str(p))      # not serialisable
    assert read_json(p) == {'a': 1}
    assert os.listdir(tmp_path) == ['a.json']


def test_failed_rename_keeps_old_file(tmp_path, monkeypatch):
    p = tmp_path / 'a.json'
    ju.write_json({'a': 1}, str(p))

    def boom(src, dst):
        raise OSError('disk gone')
    monkeypatch.setattr(os, 'replace', boom)
    with pytest.raises(OSError):
        ju.write_json({'a': 2}, str(p))
    assert read_json(p) == {'a': 1}
    assert os.listdir(tmp_path) == ['a.json']       # temp file cleaned up


def test_write_utf8_defaults(tmp_path):
    p = tmp_path / 'a.json'
    ju.write_utf8({'b': 1, 'a': 2}, str(p))
    assert p.read_text(encoding='utf-8').index('"a"') < p.read_text(encoding='utf-8').index('"b"')
    assert ju.read_utf8(str(p)) == {'a': 2, 'b': 1}
