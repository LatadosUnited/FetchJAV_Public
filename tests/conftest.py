"""Shared pytest setup.

Every test runs against empty, throwaway data folders instead of the real
%APPDATA%\\FetchJAV and %LOCALAPPDATA%\\FetchJAV. Without this, tests read the
developer's own preferences (so results depend on what was picked in the app)
and could write into their history, saved videos and settings.

All of the app's data paths (config, translation_settings, banner,
jable_smalltool, SiteHanimeTV, subtitle caches) are resolved from these
variables at call time, so setting them per test is enough. A test that sets
APPDATA itself with monkeypatch still wins, because its own setenv runs later.
"""

import pytest


@pytest.fixture(autouse=True)
def _isolated_user_data(tmp_path_factory, monkeypatch):
    root = tmp_path_factory.mktemp('userdata')
    appdata = root / 'AppData' / 'Roaming'
    local = root / 'AppData' / 'Local'
    appdata.mkdir(parents=True)
    local.mkdir(parents=True)
    monkeypatch.setenv('APPDATA', str(appdata))
    monkeypatch.setenv('LOCALAPPDATA', str(local))
    yield root
