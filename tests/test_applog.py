"""applog.py and the failures config.py / DownloadManager now log instead of dropping."""

import json
import logging
import os
import sys
from unittest.mock import patch

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..'))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

import applog  # noqa: E402
import config  # noqa: E402
from modern_ui.downloads import DownloadManager  # noqa: E402


def test_setup_writes_to_a_rotating_file_under_appdata(monkeypatch):
    monkeypatch.setattr(applog, '_configured', False)
    root = logging.getLogger(applog.ROOT)
    before = list(root.handlers)
    try:
        path = applog.setup('unit-test')
        assert path == os.path.join(os.environ['APPDATA'], 'FetchJAV', 'logs', 'unit-test.log')
        applog.get('tests').warning('hello from the test')
        for h in root.handlers:
            h.flush()
        with open(path, encoding='utf-8') as f:
            assert 'WARNING fetchjav.tests: hello from the test' in f.read()
        assert applog.setup('unit-test') == path  # second call adds nothing
    finally:
        for h in list(root.handlers):
            if h not in before:
                root.removeHandler(h)
                h.close()


def test_a_failed_preference_save_is_logged(caplog):
    with patch.object(config, '_save_prefs', side_effect=OSError('disk full')), \
            caplog.at_level(logging.WARNING, logger='fetchjav'):
        config.set_theme('light')
        assert config._set_pref('lang', 'en') is False
    messages = [r.getMessage() for r in caplog.records]
    assert "could not save preference 'theme'" in messages
    assert all(r.exc_info for r in caplog.records)


def test_a_failed_history_save_is_logged(caplog):
    with patch.object(config, '_save_prefs', side_effect=OSError('disk full')), \
            caplog.at_level(logging.WARNING, logger='fetchjav'):
        config.add_download_history({'url': 'https://jable.tv/videos/a/', 'name': 'A'})
    assert 'could not save preferences' in [r.getMessage() for r in caplog.records]


def test_unreadable_preferences_fall_back_to_the_backup_and_say_so(caplog):
    config.set_theme('light')
    path = config._ui_prefs_path()
    with open(path, 'w', encoding='utf-8') as f:
        f.write('{not json')
    with caplog.at_level(logging.WARNING, logger='fetchjav'):
        assert config.get_theme() == 'light'
    messages = ' | '.join(r.getMessage() for r in caplog.records)
    assert 'is unreadable' in messages and 'restored preferences from' in messages
    with open(path, encoding='utf-8') as f:
        assert json.load(f)['theme'] == 'light'


def test_first_run_without_preferences_logs_nothing(caplog):
    with caplog.at_level(logging.DEBUG, logger='fetchjav'):
        assert config.get_theme() == 'dark'
    assert not caplog.records


def test_unreadable_download_queue_is_logged_and_kept_aside(tmp_path, caplog):
    path = tmp_path / 'download_queue.csv'
    path.write_bytes(b'\xff\xfe not utf-8 \xff')
    with caplog.at_level(logging.WARNING, logger='fetchjav'):
        DownloadManager().load_csv(str(path))
    assert any('is unreadable' in r.getMessage() for r in caplog.records)
    assert (tmp_path / 'download_queue.csv.bak').exists()


def test_log_level_can_be_raised_from_the_environment(monkeypatch):
    monkeypatch.setattr(applog, '_configured', False)
    monkeypatch.setenv('FETCHJAV_LOG_LEVEL', 'debug')
    root = logging.getLogger(applog.ROOT)
    before, level = list(root.handlers), root.level
    try:
        applog.setup('unit-test')
        assert root.level == logging.DEBUG
    finally:
        root.setLevel(level)
        for h in list(root.handlers):
            if h not in before:
                root.removeHandler(h)
                h.close()
    monkeypatch.setenv('FETCHJAV_LOG_LEVEL', 'nonsense')
    assert applog._level_from_env(logging.INFO) == logging.INFO


def test_a_listing_that_fails_to_load_is_logged(caplog):
    from M3U8Sites import SiteTnaFlix

    url = 'https://www.tnaflix.com/new/1'
    with patch.object(SiteTnaFlix, '_request', side_effect=OSError('timed out')), \
            caplog.at_level(logging.WARNING, logger='fetchjav'):
        assert SiteTnaFlix.TnaFlixBrowser.fetch_page(url) == []
    assert f'could not fetch the listing {url}' in [r.getMessage() for r in caplog.records]
