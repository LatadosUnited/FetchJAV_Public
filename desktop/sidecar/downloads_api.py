"""Download queue for the desktop app, on top of modern_ui.downloads.DownloadManager.

Same queue file, states, concurrency and resume rules as the customtkinter
app, so the two share history. Do not run both apps at once: each rewrites
the queue file.

AI subtitles run after each download through DownloadManager's subtitle
queue, but only on the Google Colab notebook (subtitles_api.py); with any
other setting downloads finish without them.
"""

import os
import subprocess
import sys
import threading

import config
import M3U8Sites
from locales import T, state_label
from M3U8Sites.M3U8Crawler import speed_limiter
from modern_ui import download_queue as dq
from modern_ui.downloads import (
    CSV_PATH, VIDEO_EXTENSIONS, DownloadManager, _visible_window, downloaded_video_path)

import subtitles_api


def _default_dest():
    """'download' next to the sources, as main.py; the installed app has no
    sensible working folder, so it uses the user's Downloads\\FetchJAV."""
    if getattr(sys, 'frozen', False):
        return os.path.join(os.path.expanduser('~'), 'Downloads', 'FetchJAV')
    return 'download'


DEFAULT_DEST = _default_dest()
MAX_VISIBLE_ROWS = 200
SPEED_CHOICES = (0, 1, 2, 5, 10, 15)  # MB/s; 0 = unlimited
# Rows whose video is done: their subtitles can be made (again).
SUBTITLE_READY_STATES = frozenset({'已下載', '未偵測到日語語音'})


class DownloadsError(Exception):
    def __init__(self, status, message):
        super().__init__(message)
        self.status = status
        self.message = message


class Downloads:
    def __init__(self):
        self.manager = DownloadManager(
            max_concurrent=config.get_download_concurrency(),
            subtitle_mode_getter=subtitles_api.mode_for_downloads)
        self.manager.load_csv(CSV_PATH)
        self.speed_mbps = 0
        self.notice = ''  # last crawl / URL message for the status line
        self._save_lock = threading.Lock()
        self._autosave = dq.QueueAutosave(self.save)
        self._stop = threading.Event()
        try:
            self.manager.auto_resume_pending()
        except Exception as exc:
            print(f'[auto resume failed] {exc}', file=sys.stderr, flush=True)
        threading.Thread(target=self._autosave_loop, daemon=True).start()

    # ── snapshot ────────────────────────────────────────────────────
    def snapshot(self):
        items = self.manager.get_items()
        visible = _visible_window(items, MAX_VISIBLE_ROWS)
        return {
            'items': [self._item_json(i) for i in visible],
            'hidden': len(items) - len(visible),
            'status': {
                'active': self.manager.active_count,
                'pending': self.manager.pending_count,
                'max': self.manager.max_concurrent,
                'done': dq.done_count(items),
                'subtitles': (T('subtitle_queue_status',
                                active=self.manager.subtitle_active_count,
                                pending=self.manager.subtitle_pending_count)
                              if self.manager.subtitle_active_count
                              or self.manager.subtitle_pending_count else ''),
            },
            'labels': {
                'downloading': state_label('下載中'),
                'waiting': state_label('等待中'),
                'done': state_label('已下載'),
            },
            'notice': self.notice,
            'speed': self.speed_mbps,
            'speed_choices': SPEED_CHOICES,
        }

    @staticmethod
    def _item_json(item):
        return {
            'url': item.url,
            'name': item.name or item.url,
            'state': item.state,
            'label': state_label(item.state) if item.state else '—',
            'progress': item.progress,
            'speed': item.speed,
            'error': dq.error_text(item),
            'dest': item.dest,
            'retryable': dq.is_retryable(item),
            'can_subtitle': Downloads._can_subtitle(item),
        }

    @staticmethod
    def _can_subtitle(item):
        """A finished row whose video is still on disk."""
        if item.state not in SUBTITLE_READY_STATES:
            return False
        try:
            return os.path.isfile(downloaded_video_path(item))
        except (OSError, ValueError):
            return False

    # ── actions ─────────────────────────────────────────────────────
    def add(self, urls, start, dest, names=None):
        return dq.add_videos(self.manager, urls, dest or DEFAULT_DEST, start, names)

    def submit_url(self, url, dest, start_all):
        """The URL box: one video, or a listing page to crawl."""
        url = (url or '').strip()
        dest = dest or DEFAULT_DEST
        if url and M3U8Sites.VaildateUrl(url):
            self.add([url], True, dest)
            if start_all:
                self.start_all(dest)
            return {'queued': 1}
        if url and dq.is_listing_url(url):
            self.notice = T('crawling_url')
            threading.Thread(
                target=self._crawl_listing, args=(url, dest), daemon=True).start()
            return {'crawling': True}
        if url:
            raise DownloadsError(400, T('url_not_supported'))
        if start_all:
            return {'queued': self.start_all(dest)}
        return {'queued': 0}

    def make_subtitles(self, url='', path=''):
        """Subtitles for a finished download (its row's `url`) or any video file
        on this PC (`path`). Returns the queue row's key and name."""
        if url:
            item = next((i for i in self.manager.get_items() if i.url == url), None)
            if item is None:
                raise DownloadsError(404, 'not in the queue')
            path, key = downloaded_video_path(item), url
        else:
            path, key = str(path or '').strip(), ''
            if not path.lower().endswith(VIDEO_EXTENSIONS):
                raise DownloadsError(400, T('subtitle_file_missing', path=path))
        if not path or not os.path.isfile(path):
            raise DownloadsError(404, T('subtitle_file_missing', path=path or url))
        try:
            key = self.manager.queue_subtitles(path, key=key)
        except ValueError as exc:
            raise DownloadsError(409, str(exc)) from exc
        name = next((i.name for i in self.manager.get_items() if i.url == key), '')
        return {'key': key, 'name': name, 'message': T('subtitle_queued', name=name)}

    def start_all(self, dest):
        return dq.start_all(self.manager, dest or DEFAULT_DEST)

    def retry(self, url):
        if not dq.retry(self.manager, url, DEFAULT_DEST):
            raise DownloadsError(404, 'not in the queue')

    def remove(self, url):
        self.manager.remove_item(url)

    def cancel_all(self):
        self.manager.cancel_all()

    def clear(self):
        self.manager.clear_all()
        self._autosave.reset()
        self.save()

    def set_speed(self, mbps):
        mbps = float(mbps or 0)
        if mbps not in SPEED_CHOICES:
            raise DownloadsError(400, 'unsupported speed limit')
        self.speed_mbps = mbps
        speed_limiter.set_limit(mbps)

    @staticmethod
    def resolve_dest(dest):
        return os.path.abspath(dest or DEFAULT_DEST)

    def open_folder(self, dest):
        self.open_path(self.resolve_dest(dest))

    @staticmethod
    def open_path(folder):
        """Show a local folder in the system file manager."""
        if not os.path.isdir(folder):
            raise DownloadsError(404, f'{T("open_folder_failed_title")}: {folder}')
        if sys.platform == 'win32':
            os.startfile(folder)  # noqa: S606 (local folder chosen by the user)
        elif sys.platform == 'darwin':
            subprocess.Popen(['open', folder])
        else:
            subprocess.Popen(['xdg-open', folder])

    # ── persistence ─────────────────────────────────────────────────
    def save(self):
        with self._save_lock:
            self.manager.save_csv(CSV_PATH)

    def _autosave_loop(self):
        """Every 10 s, as the customtkinter app's downloads tab."""
        while not self._stop.wait(dq.AUTOSAVE_EVERY_S):
            try:
                self._autosave.check(self.manager.get_items())
            except Exception as exc:
                _log(f'[queue save failed] {exc}')

    def shutdown(self):
        """Keep running tasks resumable, as gui_modern does on close."""
        self._stop.set()
        with self._save_lock:
            dq.shutdown(self.manager, log=_log)

    def _crawl_listing(self, url, dest):
        def progress(n):
            self.notice = f'{T("crawling_url")} ({n})'
        n, blocked = dq.crawl_listing(
            self.manager, url, dest, should_stop=self._stop.is_set,
            on_progress=progress, log=_log)
        self.notice = T('mirrors_blocked') if blocked else T('crawl_added', n=n)


def _log(message):
    print(message, file=sys.stderr, flush=True)
