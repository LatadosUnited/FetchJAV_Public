"""modern_ui/download_queue.py: the queue rules both apps share. No network."""

import os
import sys
from types import SimpleNamespace
from unittest.mock import patch

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..'))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from M3U8Sites.M3U8Crawler import MirrorsBlockedError  # noqa: E402
from modern_ui import download_queue as dq  # noqa: E402
from modern_ui.downloads import DownloadManager  # noqa: E402
from modern_ui.sites import SITES  # noqa: E402

JABLE = 'https://jable.tv/videos/abc-{}/'


class FakeManager:
    """Records the calls download_queue makes; `inflight` URLs have a task."""

    def __init__(self, items=(), inflight=()):
        self.items = {i.url: i for i in items}
        self.inflight = set(inflight)
        self.added, self.enqueued, self.calls = [], [], []

    def is_inflight(self, url):
        return url in self.inflight

    def add_item(self, url, name='', state='', dest='', source_subtitle_evidence=()):
        self.added.append((url, name, state, dest))
        self.items.setdefault(url, _item(url, state, dest=dest))

    def enqueue(self, url, dest):
        self.enqueued.append((url, dest))

    def get_items(self):
        return list(self.items.values())

    def mark_inflight_for_resume(self):
        self.calls.append('mark')
        raise RuntimeError('disk full')

    def save_csv(self, _path):
        self.calls.append('save')

    def cancel_all(self, cleanup=True):
        self.calls.append(('cancel', cleanup))


def _item(url, state, dest='', error='', progress=0):
    return SimpleNamespace(url=url, name='', state=state, dest=dest, error=error,
                           progress=progress, speed='1 MB/s',
                           source_subtitle_evidence=())


def test_add_skips_unsupported_and_running_videos():
    mgr = FakeManager(inflight={JABLE.format(1)})
    n = dq.add_videos(mgr, [JABLE.format(1), 'https://example.com/x', JABLE.format(2)],
                      'out', start=True, names={JABLE.format(2): 'Two'})
    assert n == 1
    assert mgr.added == [(JABLE.format(2), 'Two', dq.QUEUED, 'out')]
    assert mgr.enqueued == [(JABLE.format(2), 'out')]


def test_a_listed_video_can_still_be_started():
    # "Queued" in the list without a task (added with "Add to list"): the
    # desktop core used to skip it, so "Download" never started it.
    mgr = FakeManager(items=[_item(JABLE.format(1), dq.QUEUED)])
    assert dq.add_videos(mgr, [JABLE.format(1)], 'out', start=True) == 1
    assert mgr.enqueued == [(JABLE.format(1), 'out')]


def test_start_all_skips_finished_and_running_rows():
    mgr = FakeManager(items=[
        _item('a', '已下載'), _item('b', '下載中'), _item('c', dq.QUEUED),
        _item('d', '未完成', dest='own')])
    assert dq.start_all(mgr, 'out') == 2
    assert mgr.enqueued == [('c', 'out'), ('d', 'own')]


def test_retry_resets_the_row():
    row = _item('a', '未完成', error='boom', progress=40)
    mgr = FakeManager(items=[row])
    assert dq.retry(mgr, 'a', 'out')
    assert (row.progress, row.speed, row.error) == (0, '', '')
    assert not dq.retry(mgr, 'missing', 'out')


def test_row_rules():
    assert dq.is_retryable(_item('a', '已取消'))
    assert dq.is_retryable(_item('a', '已下載', error='subtitle failed'))
    assert not dq.is_retryable(_item('a', '已下載'))
    assert dq.error_text(_item('a', '未完成', error='line1\nline2 ')) == 'line1 line2'
    assert dq.done_count([_item('a', '已下載'), _item('b', '未偵測到日語語音'),
                          _item('c', '未完成')]) == 2


def test_listing_urls():
    assert dq.is_listing_url('https://jable.tv/models/someone/')
    assert dq.is_listing_url('https://missav.ai/en/genres/x')
    assert dq.is_listing_url('https://supjav.com/zh/popular')
    assert not dq.is_listing_url('https://supjav.com/ja/12345.html')
    assert not dq.is_listing_url('https://example.com/list')
    assert dq.listing_page_url('JableTV', 'https://jable.tv/x/', 1) == 'https://jable.tv/x/'
    assert dq.listing_page_url('JableTV', 'https://jable.tv/x/', 2) == 'https://jable.tv/x/?from=2'


def test_crawl_queues_each_page_until_nothing_new():
    pages = {
        'https://jable.tv/x/': [{'url': JABLE.format(1)}, {'url': JABLE.format(2)}],
        'https://jable.tv/x/?from=2': [{'url': JABLE.format(2)}, {'url': JABLE.format(3)}],
        'https://jable.tv/x/?from=3': [{'url': JABLE.format(3)}],
    }
    mgr = FakeManager(inflight={JABLE.format(3)})
    progress = []
    with patch.object(SITES['JableTV']['browser'], 'fetch_page',
                      side_effect=lambda u: pages.get(u, [])):
        n, blocked = dq.crawl_listing(mgr, 'https://jable.tv/x/', 'out',
                                      on_progress=progress.append, log=lambda _m: None)
    assert (n, blocked) == (3, False)
    assert progress == [2, 3]
    # The running video is counted but not re-added.
    assert [u for u, _d in mgr.enqueued] == [JABLE.format(1), JABLE.format(2)]


def test_crawl_reports_blocked_mirrors():
    mgr = FakeManager()
    with patch.object(SITES['MissAV']['browser'], 'fetch_page',
                      side_effect=MirrorsBlockedError('blocked')):
        assert dq.crawl_listing(mgr, 'https://missav.ai/en/x', 'out',
                                log=lambda _m: None) == (0, True)


def test_autosave_saves_only_changes_and_records_finished():
    saves, history = [], []
    autosave = dq.QueueAutosave(lambda: saves.append(1))
    items = [_item('a', '已下載'), _item('b', '下載中')]
    with patch.object(dq.config, 'add_download_history', side_effect=history.append):
        assert autosave.check(items)
        assert not autosave.check(items)
        autosave.reset()
        assert autosave.check(items)
    assert len(saves) == 2
    assert [h['url'] for h in history] == ['a', 'a']


def test_shutdown_keeps_going_after_a_failed_step():
    mgr = FakeManager()
    logged = []
    dq.shutdown(mgr, log=logged.append)
    assert mgr.calls == ['mark', 'save', ('cancel', False)]
    assert logged and 'disk full' in logged[0]


def test_manager_reports_tasks_in_flight():
    mgr = DownloadManager(max_concurrent=0)
    with patch.object(mgr, '_start_download_thread'):
        mgr.enqueue(JABLE.format(1), 'out')
    assert mgr.is_inflight(JABLE.format(1))
    assert not mgr.is_inflight(JABLE.format(2))
