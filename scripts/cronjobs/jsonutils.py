#!/usr/bin/env python3

"""
   Some utilities for working with JSON
   Python3 only
"""

import sys
if sys.hexversion < 0x03000000:
    raise ImportError("This script requires Python 3")
import json
import os

def write_json(output, path, ignore_keys=(), **dump_args):
    """
    Write output as JSON to path, safely and only if it changed.

    - The file is written to a temporary file in the same directory and then
      renamed over the target, so a crash or full disk can never leave a
      half-written file behind (the nightly job commits whatever is there).
    - If the file already holds the same content, it is left alone, so its
      modification time does not change and SVN sees no change.
    - ignore_keys: top-level keys (e.g. a 'generated' timestamp) that are not
      compared. If everything else is the same, the file is left alone.

    dump_args are passed to json.dumps (indent, sort_keys, ensure_ascii, ...),
    so each caller keeps its existing output format byte for byte.

    @return: True if the file was written, False if it was unchanged
    """
    text = json.dumps(output, **dump_args)
    if _unchanged(text, output, path, ignore_keys):
        return False
    tmp = path + '.tmp'
    try:
        with open(tmp, 'w', encoding='utf-8') as f:
            f.write(text)
        os.replace(tmp, path)
    except BaseException:
        try:
            os.remove(tmp)
        except OSError:
            pass
        raise
    return True

def _unchanged(text, output, path, ignore_keys):
    try:
        with open(path, 'r', encoding='utf-8') as f:
            old = f.read()
    except (OSError, UnicodeDecodeError):
        return False
    if old == text:
        return True
    if ignore_keys and isinstance(output, dict):
        try:
            previous = json.loads(old)
        except ValueError:
            return False
        if isinstance(previous, dict):
            def strip(d):
                return {k: v for k, v in d.items() if k not in ignore_keys}
            # round-trip the new data so both sides went through JSON
            return strip(previous) == strip(json.loads(text))
    return False

def write_utf8(output, path, indent=1, sort_keys=True, ensure_ascii=False):
    """
    Write output to the given file path using UTF_8
    Defaults to sorted keys, ident=1
    Preserves UTF-8 characters by default.
    The write is atomic and skipped if the content is unchanged (see write_json).
    """
    return write_json(output, path, indent=indent, sort_keys=sort_keys, ensure_ascii=ensure_ascii)

def read_utf8(path):
    """
    Read and parse JSON from the given file path assuming UTF-8 encoding
    """
    with open(path, "rb") as f:
        return json.loads(f.read().decode('UTF-8', errors='replace'))
