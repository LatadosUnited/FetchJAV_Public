"""Download queue for the desktop app, on top of modern_ui.downloads.DownloadManager.

Same queue file, states, concurrency and resume rules as the customtkinter
app, so the two share history. Do not run both apps at once: each rewrites
the queue file.

AI subtitles run after each download through DownloadManager's subtitle
queue, but only on the Google Colab notebook (subtitles_api.py); with any
other setting downloads finish without them.
"""

import os
import re
import subprocess
import sys
import threading

import config
import M3U8Sites
from locales import T, state_label
from M3U8Sites.M3U8Crawler import MirrorsBlockedError, speed_limiter
from M3U8Sites.SiteJableTV import JableTVBrowser
from M3U8Sites.SiteMissAV import MissAVBrowser
from M3U8Sites.SiteSupJav import SupJavBrowser
from modern_ui.downloads import (
    CSV_PATH, ERR_BLOCKED, INFLIGHT_STATES, DownloadManager, _visible_window,
)
from video_identity import trusted_chinese_subtitle_evidence

import subtitles_api

def _default_dest():
    """'download' next to the sources, as main.py; the installed app has no
    sensible working folder, so it uses the user's Downloads\\FetchJAV."""
    if getattr(sys, 'frozen', False):
        return os.path.join(os.path.expanduser('~'), 'Downloads', 'FetchJAV')
    return 'download'


DEFAULT_DEST = _default_dest()
MAX_VISIBLE_ROWS = 200
MAX_CRAWL_PAGES = 50
DONE_STATES = frozenset({'已下載', '未偵測到日語語音'})
RETRYABLE_STATES = frozenset({'未完成', '封鎖/解析失敗', '已取消'})
BUSY_STATES = frozenset({'已下載', '未偵測到日語語音', '下載中', '準備中'})
SPEED_CHOICES = (0, 1, 2, 5, 10, 15)  # MB/s; 0 = unlimited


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
        self._last_sig = None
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
                'done': sum(1 for i in items if i.state in DONE_STATES),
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
        error = item.error
        if error == ERR_BLOCKED:
            error = T('blocked_vpn_hint')
        return {
            'url': item.url,
            'name': item.name or item.url,
            'state': item.state,
            'label': state_label(item.state) if item.state else '—',
            'progress': item.progress,
            'speed': item.speed,
            'error': (error or '').replace('\n', ' ').strip(),
            'dest': item.dest,
            'retryable': item.state in RETRYABLE_STATES
            or (item.state == '已下載' and bool(item.error)),
        }

    # ── actions ─────────────────────────────────────────────────────
    def add(self, urls, start, dest, names=None):
        dest = dest or DEFAULT_DEST
        names = names or {}
        busy = {i.url for i in self.manager.get_items() if i.state in INFLIGHT_STATES}
        added = 0
        for url in urls:
            # Re-adding a running video would relabel it "Queued" mid-download.
            if url in busy or not M3U8Sites.VaildateUrl(url):
                continue
            self.manager.add_item(
                url, name=names.get(url, ''), state='等待中', dest=dest,
                source_subtitle_evidence=trusted_chinese_subtitle_evidence(
                    {'url': url, 'title': names.get(url, '')}))
            if start:
                self.manager.enqueue(url, dest)
            added += 1
        return added

    def submit_url(self, url, dest, start_all):
        """The URL box: one video, or a listing page to crawl."""
        url = (url or '').strip()
        dest = dest or DEFAULT_DEST
        if url and M3U8Sites.VaildateUrl(url):
            self.add([url], True, dest)
            if start_all:
                self.start_all(dest)
            return {'queued': 1}
        if url and _is_listing_url(url):
            self.notice = T('crawling_url')
            threading.Thread(
                target=self._crawl_listing, args=(url, dest), daemon=True).start()
            return {'crawling': True}
        if url:
            raise DownloadsError(400, T('url_not_supported'))
        if start_all:
            return {'queued': self.start_all(dest)}
        return {'queued': 0}

    def start_all(self, dest):
        count = 0
        for item in self.manager.get_items():
            if item.state in BUSY_STATES:
                continue
            self.manager.enqueue(item.url, item.dest or dest or DEFAULT_DEST)
            count += 1
        return count

    def retry(self, url):
        item = next((i for i in self.manager.get_items() if i.url == url), None)
        if item is None:
            raise DownloadsError(404, 'not in the queue')
        item.progress = 0
        item.speed = ''
        item.error = ''
        self.manager.enqueue(url, item.dest or DEFAULT_DEST)

    def remove(self, url):
        self.manager.remove_item(url)

    def cancel_all(self):
        self.manager.cancel_all()

    def clear(self):
        self.manager.clear_all()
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
        """Every 10 s, as modern_ui/downloads_tab._autosave_downloads."""
        while not self._stop.wait(10):
            items = self.manager.get_items()
            sig = tuple((i.url, i.name, i.state, i.progress, i.dest,
                         i.source_subtitle_evidence) for i in items)
            if sig == self._last_sig:
                continue
            try:
                self.save()
                self._last_sig = sig
                for i in items:
                    if i.state in DONE_STATES:
                        config.add_download_history(
                            {'url': i.url, 'name': i.name, 'state': i.state, 'dest': i.dest})
            except Exception as exc:
                print(f'[queue save failed] {exc}', file=sys.stderr, flush=True)

    def shutdown(self):
        """Keep running tasks resumable, as gui_modern does on close."""
        self._stop.set()
        try:
            self.manager.mark_inflight_for_resume()
            self.save()
        finally:
            self.manager.cancel_all(cleanup=False)

    # ── listing crawl (modern_ui/downloads_tab._crawl_listing) ──────
    def _crawl_listing(self, url, dest):
        seen = set()
        is_jable = bool(re.match(r'https://(?:www\.)?(?:jable\.tv|fs1\.app)/', url))
        is_supjav = bool(re.match(r'https://(?:www\.)?supjav\.com/', url))
        site = 'JableTV' if is_jable else 'SupJav' if is_supjav else 'MissAV'
        for page in range(1, MAX_CRAWL_PAGES + 1):
            if self._stop.is_set():
                return
            try:
                if is_jable:
                    if page == 1:
                        page_url = url
                    elif '?' in url:
                        page_url = f'{url}&from={page}'
                    else:
                        page_url = f'{url.rstrip("/")}/?from={page}'
                    videos = JableTVBrowser.fetch_page(page_url)
                elif is_supjav:
                    videos = SupJavBrowser.fetch_page(SupJavBrowser.page_url(url, page))
                else:
                    videos = MissAVBrowser.fetch_page(MissAVBrowser.page_url(url, page))
            except MirrorsBlockedError:
                self.notice = T('mirrors_blocked')
                return
            except Exception as exc:
                print(f'[crawl] page {page} error: {exc}', file=sys.stderr, flush=True)
                break
            new = 0
            for v in videos or []:
                video_url = v.get('url', '')
                if video_url and video_url not in seen and M3U8Sites.VaildateUrl(video_url):
                    seen.add(video_url)
                    new += 1
                    candidate = dict(v, _site=site, _source_listing_url=url)
                    self.manager.add_item(
                        video_url, name=v.get('title', ''), state='等待中', dest=dest,
                        source_subtitle_evidence=trusted_chinese_subtitle_evidence(candidate))
                    self.manager.enqueue(video_url, dest)
            if not new:
                break
            self.notice = f'{T("crawling_url")} ({len(seen)})'
        self.notice = T('crawl_added', n=len(seen))


def _is_listing_url(url):
    if re.match(r'https://(?:www\.)?supjav\.com/(?:(?:zh|ja)/)?\d+\.html$', url):
        return False
    return bool(
        re.match(r'https://(?:www\.)?(?:jable\.tv|fs1\.app)/', url)
        or re.match(r'https://(?:www\.)?(?:missav\.(?:ai|ws|live)|missav123\.com)/', url)
        or re.match(r'https://(?:www\.)?supjav\.com/', url))
