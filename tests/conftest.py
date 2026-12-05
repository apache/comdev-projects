"""Shared fixtures. Nothing here touches the network or the real site data."""
import io
import json
import os
import runpy
import sys
import time
from os.path import abspath, dirname, join

import pytest

HERE = dirname(abspath(__file__))
TRUNK = abspath(join(HERE, '..'))
CRONJOBS = join(TRUNK, 'scripts', 'cronjobs')
sys.path.insert(0, CRONJOBS)


@pytest.fixture
def tree(tmp_path, monkeypatch):
    """A throwaway copy of the directory layout the cron scripts expect.

    The scripts use paths like ../../site/json/foundation relative to the
    current directory, so we chdir into <tmp>/scripts/cronjobs.
    """
    cron = tmp_path / 'scripts' / 'cronjobs'
    cron.mkdir(parents=True)
    (tmp_path / 'site' / 'json' / 'foundation').mkdir(parents=True)
    (tmp_path / 'data' / 'cache').mkdir(parents=True)
    monkeypatch.chdir(cron)
    return tmp_path


def read_json(path):
    with open(path, encoding='utf-8') as f:
        return json.load(f)


def write_json(path, obj):
    os.makedirs(dirname(str(path)), exist_ok=True)
    with open(path, 'w', encoding='utf-8') as f:
        json.dump(obj, f)


def run_script(name):
    """Run a cronjob script as __main__ (they do their work at import time)."""
    return runpy.run_path(join(CRONJOBS, name), run_name='__main__')


class FakeResp(io.BytesIO):
    """Stands in for the object urlopen returns."""

    def __init__(self, body=b'', headers=None, code=200):
        super().__init__(body)
        self.headers = headers or {}
        self._code = code

    def getcode(self):
        return self._code


@pytest.fixture(autouse=True)
def sleeps(monkeypatch):
    """Never really sleep in tests. Returns the list of requested waits."""
    waits = []
    monkeypatch.setattr(time, 'sleep', waits.append)
    return waits
