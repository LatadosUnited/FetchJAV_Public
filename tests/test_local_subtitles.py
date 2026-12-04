"""Subtitles for videos already on this PC: DownloadManager.queue_subtitles and
the desktop core's /downloads/subtitles."""

import os
import sys
import threading
import time

import pytest

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..'))
SIDECAR = os.path.join(ROOT, 'desktop', 'sidecar')
for path in (ROOT, SIDECAR):
    if path not in sys.path:
        sys.path.insert(0, path)

from modern_ui import download_queue as dq  # noqa: E402
from modern_ui import downloads as dl  # noqa: E402
from subtitle_common import SubtitleResult  # noqa: E402


def _wait_until(check, timeout=5.0):
    end = time.time() + timeout
    while time.time() < end:
        if check():
            return True
        time.sleep(0.02)
    return check()


@pytest.fixture
def video(tmp_path):
    path = tmp_path / 'My Video [SSIS-001].mp4'
    path.write_bytes(b'video')
    return path


@pytest.fixture
def calls(monkeypatch, tmp_path):
    calls = []

    def fake_generate(path, mode, progress_callback=None, cancel_check=None, **kwargs):
        calls.append((path, mode))
        progress_callback('transcribe_ja', 40)
        return SubtitleResult((str(tmp_path / 'x.ja.srt'),), ())

    monkeypatch.setattr(dl, 'generate_subtitles', fake_generate)
    return calls


def _done(manager, key):
    item = next(i for i in manager.get_items() if i.url == key)
    return manager.subtitle_active_count == 0 and item.state == '已下載'


def test_file_keys_round_trip(video):
    key = dl.local_video_key(str(video))
    assert key.startswith('file:///')
    assert dl.local_video_path(key) == str(video)
    assert dl.local_video_path('https://jable.tv/videos/a/') == ''


def test_a_file_gets_its_own_row_and_subtitles(video, calls):
    manager = dl.DownloadManager(subtitle_mode_getter=lambda: 'ja')
    key = manager.queue_subtitles(str(video))
    assert _wait_until(lambda: _done(manager, key))
    item = manager.get_items()[0]
    assert (item.name, item.dest, item.progress) == ('My Video [SSIS-001]', str(video.parent), 100)
    assert calls == [(str(video), 'ja')]


def test_a_finished_download_keeps_its_row(tmp_path, calls):
    url = 'https://jable.tv/videos/ssis-001/'
    (tmp_path / 'SSIS-001 Title.mp4').write_bytes(b'video')
    manager = dl.DownloadManager(subtitle_mode_getter=lambda: 'pt')
    item = manager.add_item(url, 'SSIS-001 Title', '已下載', str(tmp_path))
    path = dl.downloaded_video_path(item)
    assert path == str(tmp_path / 'SSIS-001 Title.mp4')
    assert manager.queue_subtitles(path, key=url) == url
    assert _wait_until(lambda: _done(manager, url))
    assert [i.url for i in manager.get_items()] == [url]
    assert calls == [(path, 'pt')]


def test_subtitles_off_or_missing_file_is_refused(tmp_path, video, calls):
    off = dl.DownloadManager(subtitle_mode_getter=lambda: 'none')
    with pytest.raises(ValueError):
        off.queue_subtitles(str(video))
    on = dl.DownloadManager(subtitle_mode_getter=lambda: 'ja')
    with pytest.raises(ValueError):
        on.queue_subtitles(str(tmp_path / 'gone.mp4'))
    assert off.get_items() == [] and on.get_items() == [] and calls == []


def test_queueing_the_same_file_twice_runs_it_once(video, monkeypatch):
    started, release = threading.Event(), threading.Event()
    calls = []

    def slow(path, mode, **kwargs):
        calls.append(path)
        started.set()
        release.wait(5)
        return SubtitleResult((), ())

    monkeypatch.setattr(dl, 'generate_subtitles', slow)
    manager = dl.DownloadManager(subtitle_mode_getter=lambda: 'ja')
    key = manager.queue_subtitles(str(video))
    assert started.wait(5)
    assert manager.queue_subtitles(str(video)) == key
    release.set()
    assert _wait_until(lambda: manager.subtitle_active_count == 0)
    assert calls == [str(video)]


def test_retry_and_resume_make_the_subtitles_again(video, calls, tmp_path):
    manager = dl.DownloadManager(subtitle_mode_getter=lambda: 'ja')
    key = manager.queue_subtitles(str(video))
    assert _wait_until(lambda: _done(manager, key))
    assert dq.retry(manager, key, 'download')
    assert _wait_until(lambda: len(calls) == 2 and _done(manager, key))

    # Closed while making them: the next launch resumes the file, not a download.
    csv_path = str(tmp_path / 'queue.csv')
    manager._items[key].state = '字幕辨識中'
    manager.mark_inflight_for_resume()
    manager.save_csv(csv_path)
    again = dl.DownloadManager(subtitle_mode_getter=lambda: 'ja')
    again.load_csv(csv_path)
    again.auto_resume_pending()
    assert _wait_until(lambda: len(calls) == 3 and _done(again, key))


def test_a_file_row_retried_with_subtitles_off_says_why(video, calls):
    mode = ['ja']
    manager = dl.DownloadManager(subtitle_mode_getter=lambda: mode[0])
    key = manager.queue_subtitles(str(video))
    assert _wait_until(lambda: _done(manager, key))
    mode[0] = 'none'
    manager.enqueue(key, 'download')
    item = manager.get_items()[0]
    assert item.state == '未完成' and item.error


# ── desktop core ─────────────────────────────────────────────────────
@pytest.fixture
def core(monkeypatch, tmp_path):
    import downloads_api
    # Never the real queue: Downloads() loads it and shutdown() saves it.
    csv_path = str(tmp_path / 'queue.csv')
    monkeypatch.setattr(downloads_api, 'CSV_PATH', csv_path)
    monkeypatch.setattr(dq, 'CSV_PATH', csv_path)
    monkeypatch.setattr(downloads_api.subtitles_api, 'mode_for_downloads', lambda: 'ja')
    api = downloads_api.Downloads()
    yield api
    api.shutdown()
    assert os.path.dirname(downloads_api.CSV_PATH) == str(tmp_path)


def test_core_rows_say_when_subtitles_can_be_made(core, tmp_path):
    (tmp_path / 'On Disk.mp4').write_bytes(b'video')
    core.manager.add_item('https://jable.tv/videos/a/', 'On Disk', '已下載', str(tmp_path))
    core.manager.add_item('https://jable.tv/videos/b/', 'Deleted', '已下載', str(tmp_path))
    core.manager.add_item('https://jable.tv/videos/c/', 'On Disk', '等待中', str(tmp_path))
    rows = {i['url']: i['can_subtitle'] for i in core.snapshot()['items']}
    assert rows == {'https://jable.tv/videos/a/': True, 'https://jable.tv/videos/b/': False,
                    'https://jable.tv/videos/c/': False}


def test_core_makes_subtitles_for_a_row_or_a_file(core, video, calls, tmp_path):
    import downloads_api
    reply = core.make_subtitles(path=str(video))
    assert reply['key'] == dl.local_video_key(str(video))
    assert reply['name'] == 'My Video [SSIS-001]' and reply['message']
    assert _wait_until(lambda: _done(core.manager, reply['key']))

    (tmp_path / 'Row.mp4').write_bytes(b'video')
    core.manager.add_item('https://jable.tv/videos/row/', 'Row', '已下載', str(tmp_path))
    assert core.make_subtitles(url='https://jable.tv/videos/row/')['key'] == \
        'https://jable.tv/videos/row/'

    for bad in ({'url': 'https://jable.tv/videos/none/'}, {'path': str(tmp_path / 'no.mp4')},
                {'path': str(tmp_path / 'notes.txt')}):
        with pytest.raises(downloads_api.DownloadsError):
            core.make_subtitles(**bad)


def test_core_reports_subtitles_off(core, video, monkeypatch):
    import downloads_api
    monkeypatch.setattr(core.manager, '_subtitle_mode_getter', lambda: 'none')
    with pytest.raises(downloads_api.DownloadsError) as err:
        core.make_subtitles(path=str(video))
    assert err.value.status == 409
