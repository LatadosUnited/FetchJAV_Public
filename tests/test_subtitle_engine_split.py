"""The modules split out of subtitle_engine.py stay a transparent part of it."""

import ast
import importlib
import os
import sys

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..'))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

import subtitle_engine  # noqa: E402

SPLIT = ('subtitle_common', 'srt_format', 'asr_output', 'subtitle_provenance')


def _top_level_names(module):
    tree = ast.parse(open(module.__file__, encoding='utf-8').read())
    names = set()
    for node in tree.body:
        if isinstance(node, (ast.FunctionDef, ast.ClassDef)):
            names.add(node.name)
        elif isinstance(node, ast.Assign):
            names.update(t.id for t in node.targets if isinstance(t, ast.Name))
    return names


def test_every_split_name_is_still_subtitle_engine_x():
    for name in SPLIT:
        module = importlib.import_module(name)
        for attr in _top_level_names(module):
            assert getattr(subtitle_engine, attr) is getattr(module, attr), f'{name}.{attr}'


def test_split_modules_never_import_the_engine():
    # Code here must not call back into subtitle_engine: tests patch names
    # there, and a split module would not see those patches (and would cycle).
    for name in SPLIT:
        module = importlib.import_module(name)
        source = open(module.__file__, encoding='utf-8').read()
        assert 'subtitle_engine' not in source.replace(
            'Split out of subtitle_engine.py', ''), name
