"""Download-queue rules shared by the customtkinter UI and the desktop sidecar.

No Tk: modern_ui/downloads_tab.py and desktop/sidecar/downloads_api.py both
drive a modern_ui.downloads.DownloadManager through these functions, so the
two apps add, start, retry, crawl, autosave and shut down the queue the same
way. The queue file is shared too: do not run both apps at once.
"""

import re

import config
import M3U8Sites
from locales import T
from M3U8Sites.M3U8Crawler import MirrorsBlockedError
from modern_ui import browse_logic
from modern_ui.downloads import CSV_PATH, ERR_BLOCKED
from modern_ui.sites import SITES
from video_identity import trusted_chinese_subtitle_evidence

QUEUED = '等待中'
# Finished: counted as done and written to the download history.
DONE_STATES = frozenset({'已下載', '未偵測到日語語音'})
# Failed or cancelled: the row offers Retry.
RETRYABLE_STATES = frozenset({'未完成', '封鎖/解析失敗', '已取消'})
# "Download all" leaves these alone; queued rows still need starting.
START_ALL_SKIP_STATES = DONE_STATES | {'下載中', '準備中'}
# States whose progress bar is shown.
PROGRESS_STATES = frozenset({'下載中', '字幕準備中', '字幕辨識中', '字幕翻譯中'})
MAX_CRAWL_PAGES = 50
AUTOSAVE_EVERY_S = 10

_JABLE_RE = re.compile(r'https://(?:www\.)?(?:jable\.tv|fs1\.app)/')
_MISSAV_RE = re.compile(r'https://(?:www\.)?(?:missav\.(?:ai|ws|live)|missav123\.com)/')
_SUPJAV_RE = re.compile(r'https://(?:www\.)?supjav\.com/')
_SUPJAV_VIDEO_RE = re.compile(r'https://(?:www\.)?supjav\.com/(?:(?:zh|ja)/)?\d+\.html$')


def is_retryable(item):
    return item.state in RETRYABLE_STATES or (item.state == '已下載' and bool(item.error))


def error_text(item):
    """The row's error on one line, with the VPN hint for blocked sites."""
    error = T('blocked_vpn_hint') if item.error == ERR_BLOCKED else (item.error or '')
    return error.replace('\n', ' ').strip()


def done_count(items):
    return sum(1 for i in items if i.state in DONE_STATES)


# ── adding and starting ─────────────────────────────────────────────
def add_videos(manager, urls, dest, start, names=None, evidence=None):
    """Add video URLs to the queue (and start them if `start`); returns how many.

    Unsupported URLs are skipped, and so are videos with a task already
    running or waiting: re-adding one would relabel it "Queued" mid-download.
    `names` and `evidence` map a URL to its title and its Chinese-subtitle
    evidence from the listing it was picked in.
    """
    names = names or {}
    evidence = evidence or {}
    added = 0
    for url in urls:
        if not url or not M3U8Sites.VaildateUrl(url) or manager.is_inflight(url):
            continue
        name = names.get(url, '')
        source = evidence.get(url)
        if source is None:
            source = trusted_chinese_subtitle_evidence({'url': url, 'title': name})
        manager.add_item(url, name=name, state=QUEUED, dest=dest,
                         source_subtitle_evidence=source)
        if start:
            manager.enqueue(url, dest)
        added += 1
    return added


def start_all(manager, dest):
    """Start every row that is not finished or already running; returns how many."""
    count = 0
    for item in manager.get_items():
        if item.state in START_ALL_SKIP_STATES:
            continue
        manager.enqueue(item.url, item.dest or dest)
        count += 1
    return count


def retry(manager, url, dest):
    """Start one row again from scratch; False if it is not in the queue."""
    item = next((i for i in manager.get_items() if i.url == url), None)
    if item is None:
        return False
    item.progress = 0
    item.speed = ''
    item.error = ''
    manager.enqueue(url, item.dest or dest)
    return True


# ── listing pages pasted in the URL box ─────────────────────────────
def is_listing_url(url):
    """A JableTV, MissAV or SupJav listing / category / actress page (not a video)."""
    url = str(url or '')
    if _SUPJAV_VIDEO_RE.match(url):
        return False
    return bool(_JABLE_RE.match(url) or _MISSAV_RE.match(url) or _SUPJAV_RE.match(url))


def listing_site(url):
    if _JABLE_RE.match(url):
        return 'JableTV'
    if _SUPJAV_RE.match(url):
        return 'SupJav'
    return 'MissAV'


def listing_page_url(site, url, page):
    if page <= 1 and site == 'JableTV':
        return url
    return browse_logic.page_url(site, url, page)


def crawl_listing(manager, url, dest, should_stop=lambda: False, on_progress=None,
                  log=print, max_pages=MAX_CRAWL_PAGES):
    """Queue and start every video of a listing, page by page (network).

    Stops at the first page with nothing new. Returns (videos found,
    blocked): `blocked` is True when every mirror refused the site.
    `on_progress(n)` is called after each page with the running total.
    """
    site = listing_site(url)
    browser = SITES[site]['browser']
    seen = set()
    for page in range(1, max_pages + 1):
        if should_stop():
            break
        try:
            videos = browser.fetch_page(listing_page_url(site, url, page))
        except MirrorsBlockedError as exc:
            log(f'[crawl] page {page} blocked: {exc}')
            return len(seen), True
        except Exception as exc:
            log(f'[crawl] page {page} error: {exc}')
            break
        new = 0
        for v in videos or []:
            video_url = v.get('url', '')
            if not video_url or video_url in seen or not M3U8Sites.VaildateUrl(video_url):
                continue
            seen.add(video_url)
            new += 1
            if manager.is_inflight(video_url):
                continue
            candidate = dict(v, _site=site, _source_listing_url=url)
            manager.add_item(
                video_url, name=v.get('title', ''), state=QUEUED, dest=dest,
                source_subtitle_evidence=trusted_chinese_subtitle_evidence(candidate))
            manager.enqueue(video_url, dest)
        if not new:
            if page == 1:
                log(f'[crawl] No videos found on first page: {url}')
            break
        if on_progress:
            on_progress(len(seen))
    return len(seen), False


# ── persistence ─────────────────────────────────────────────────────
class QueueAutosave:
    """Saves the queue when it changed, and records finished downloads in history."""

    def __init__(self, save):
        self._save = save
        self._last_sig = None

    def reset(self):
        """Save on the next check even if nothing changed (e.g. after clearing)."""
        self._last_sig = None

    def check(self, items):
        """Save if `items` changed since the last save; True if it saved."""
        sig = tuple((i.url, i.name, i.state, i.progress, i.dest,
                     i.source_subtitle_evidence) for i in items)
        if sig == self._last_sig:
            return False
        self._save()
        self._last_sig = sig
        for i in items:
            if i.state in DONE_STATES:
                config.add_download_history(
                    {'url': i.url, 'name': i.name, 'state': i.state, 'dest': i.dest})
        return True


def shutdown(manager, log=print):
    """On exit: keep running downloads resumable, save the queue, stop the workers."""
    for step in (manager.mark_inflight_for_resume,
                 lambda: manager.save_csv(CSV_PATH),
                 lambda: manager.cancel_all(cleanup=False)):
        try:
            step()
        except Exception as exc:
            log(f'[queue shutdown] {exc}')
