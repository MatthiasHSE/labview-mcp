"""Test-only hook: publish a prepared synthetic callee at extraction dispatch."""

import os
from pathlib import Path
import sys

import lvheap


live, prepared = map(Path, sys.argv[1:])
extract_original = lvheap.extract


def replace_then_extract(path, out_dir, timeout=120):
    if Path(path).name == live.name:
        lvheap.extract = extract_original
        os.replace(prepared, live)
    return extract_original(path, out_dir, timeout=timeout)


lvheap.extract = replace_then_extract
