"""Download queue: items, tasks and the thread-safe DownloadManager (no Tk)."""

import csv
import os
import threading
from pathlib import Path
from urllib.parse import urlsplit
from urllib.request import url2pathname

import applog
import config
import M3U8Sites
from M3U8Sites.M3U8Crawler import MirrorsBlockedError
from locales import T
from subtitle_engine import (
    SubtitleCancelled,
    generate_subtitles,
    normalize_subtitle_mode,
)
from video_identity import (
    normalize_source_subtitle_evidence,
    trusted_chinese_subtitle_evidence,
)

DEFAULT_CONCURRENT = 2
MAX_CONCURRENT = 32
MAX_PERSIST_ROWS = 1000
HARD_LOAD_LIMIT = 5000
CSV_PATH = config.queue_csv_path()
_log = applog.get(__name__)
ERR_BLOCKED = '__cf_blocked__'
INFLIGHT_STATES = frozenset({
    '準備中', '下載中', '等待中', '字幕準備中', '字幕辨識中', '字幕翻譯中',
})
_STATE_PRIORITY = {
    '下載中': 0,
    '字幕準備中': 1,
    '字幕辨識中': 2,
    '字幕翻譯中': 3,
    '準備中': 4,
    '等待中': 5,
    '未完成': 6,
    '封鎖/解析失敗': 7,
    '網址錯誤': 8,
    '未偵測到日語語音': 9,
    '已下載': 9,
    '已取消': 10,
}

_SUBTITLE_STATE_BY_STAGE = {
    'queued': '字幕準備中',
    'runtime': '字幕準備中',
    'model': '字幕準備中',
    'translation_model': '字幕模型準備中',
    'audio': '字幕準備中',
    'transcribe_ja': '字幕辨識中',
    'translate_en': '字幕翻譯中',
    'translate_zh': '字幕翻譯中',
    'translate_pt': '字幕翻譯中',
    'ocr_extract': '硬字幕 OCR 辨識中',
}
def _failure_message(exc) -> str:
    # Imported here: translation_settings_ui loads customtkinter, and this
    # module is also used without Tk (the desktop app's Python sidecar).
    try:
        from translation_settings_ui import translation_failure_message
    except ImportError:
        return str(exc)
    return translation_failure_message(exc)


def _visible_window(items, cap):
    ordered = sorted(
        enumerate(items),
        key=lambda pair: (_STATE_PRIORITY.get(pair[1].state, 8), -pair[0]))
    return [item for _, item in ordered[:cap]]


def _select_persist(items, cap):
    terminal = {'已下載', '未偵測到日語語音', '已取消', '網址錯誤'}
    resumable = [i for i in items if i.state not in terminal]
    terminal_items = [i for i in items if i.state in terminal]
    budget = max(0, cap - len(resumable))
    kept_terminal = terminal_items[-budget:] if budget > 0 else []
    keep_ids = {id(i) for i in resumable} | {id(i) for i in kept_terminal}
    return [i for i in items if id(i) in keep_ids]


# ── Videos already on this PC ───────────────────────────────────────
# A video file that only needs subtitles sits in the queue under its file://
# URL, so it shows, saves and retries like a download.
VIDEO_EXTENSIONS = ('.mp4', '.mkv', '.webm', '.mov', '.avi', '.m4v', '.ts', '.wmv', '.flv')


def local_video_key(path: str) -> str:
    """The queue key of a video file: its file:// URL."""
    return Path(os.path.abspath(path)).as_uri()


def local_video_path(key: str) -> str:
    """The file a file:// queue key points at, '' for any other key."""
    if not str(key or '').startswith('file:'):
        return ''
    return url2pathname(urlsplit(key).path)


def downloaded_video_path(item) -> str:
    """Where a queue row's video is (or would be) on disk, '' if unknown.

    A download is saved as <dest>/<name>.mp4 (M3U8Crawler._get_video_savename,
    with the name it showed in the row).
    """
    local = local_video_path(item.url)
    if local:
        return local
    if not item.name or not item.dest:
        return ''
    return os.path.join(os.path.abspath(item.dest), item.name + '.mp4')


class _LocalVideoJob:
    """What the subtitle worker needs from a download job, for a file on disk."""

    def __init__(self, path: str):
        self._path = path
        self._cancel_job = False

    def _get_video_savename(self) -> str:
        return self._path

    def target_name(self) -> str:
        return Path(self._path).stem


# ── Download Manager ────────────────────────────────────────────────
class DownloadItem:
    __slots__ = (
        'url', 'name', 'state', 'progress', 'speed', 'error', 'dest',
        'source_subtitle_evidence', 'resume',
    )

    def __init__(
            self, url: str, name: str = '', state: str = '', dest: str = '',
            source_subtitle_evidence=(), resume: bool = False):
        self.url = url
        self.name = name or url.rstrip('/').split('/')[-1]
        self.state = state
        self.progress = 0
        self.speed = ''
        self.error = ''
        self.dest = dest or ''
        self.resume = bool(resume)
        self.source_subtitle_evidence = trusted_chinese_subtitle_evidence({
            'url': url,
            '_source_subtitle_evidence': source_subtitle_evidence,
        })


class _DownloadTask:
    """One URL moving through the download and optional subtitle queues."""

    __slots__ = (
        'url', 'dest', 'epoch', 'job', 'subtitle_mode',
        'source_subtitle_evidence', 'cancelled',
    )

    def __init__(
            self, url: str, dest: str, epoch: int,
            source_subtitle_evidence=()):
        self.url = url
        self.dest = dest
        self.epoch = epoch
        self.job = None
        self.subtitle_mode = 'none'
        self.source_subtitle_evidence = (
            normalize_source_subtitle_evidence(
                source_subtitle_evidence))
        self.cancelled = threading.Event()


class DownloadManager:
    """Thread-safe manager with separate download and subtitle queues."""

    def __init__(self, on_update=None, max_concurrent: int = DEFAULT_CONCURRENT,
                 subtitle_mode_getter=None):
        self._on_update = on_update
        self._subtitle_mode_getter = subtitle_mode_getter or config.get_subtitle_pref
        self._pending: list[_DownloadTask] = []
        self._active: dict[str, _DownloadTask] = {}
        self._subtitle_pending: list[_DownloadTask] = []
        self._subtitle_active: dict[str, _DownloadTask] = {}
        self._items: dict[str, DownloadItem] = {}
        # RLock: enqueue() and cancel_all() call _set_state() while holding
        # the lock — a plain Lock would deadlock the caller (often the main
        # GUI thread, freezing the app).
        self._lock = threading.RLock()
        self._max_concurrent = max(
            1, min(int(max_concurrent), MAX_CONCURRENT))
        self._prep_sem = threading.Semaphore(1)
        self._cancel_epoch = 0

    @property
    def max_concurrent(self) -> int:
        return self._max_concurrent

    @max_concurrent.setter
    def max_concurrent(self, value: int):
        self._max_concurrent = max(1, min(value, MAX_CONCURRENT))
        for _ in range(self._max_concurrent):
            self._try_next()

    def add_item(
            self, url: str, name: str = '', state: str = '', dest: str = '',
            source_subtitle_evidence=(), resume: bool = False):
        with self._lock:
            if url not in self._items:
                self._items[url] = DownloadItem(
                    url, name, state, dest, source_subtitle_evidence,
                    resume=resume)
            else:
                item = self._items.pop(url)
                if name:
                    item.name = name
                if state:
                    item.state = state
                if dest:
                    item.dest = dest
                item.resume = bool(resume)
                evidence = set(item.source_subtitle_evidence)
                evidence.update(trusted_chinese_subtitle_evidence({
                    'url': url,
                    '_source_subtitle_evidence':
                        source_subtitle_evidence,
                }))
                item.source_subtitle_evidence = (
                    normalize_source_subtitle_evidence(evidence))
                self._items[url] = item
            return self._items[url]

    def get_items(self) -> list[DownloadItem]:
        with self._lock:
            return list(self._items.values())

    def remove_item(self, url: str):
        with self._lock:
            self._items.pop(url, None)
            removed = [task for task in self._pending if task.url == url]
            self._pending = [task for task in self._pending if task.url != url]
            removed_subtitles = [
                task for task in self._subtitle_pending if task.url == url]
            self._subtitle_pending = [
                task for task in self._subtitle_pending if task.url != url]
            active = self._active.get(url)
            active_subtitle = self._subtitle_active.get(url)
            contexts = removed + removed_subtitles
            if active is not None:
                contexts.append(active)
            if active_subtitle is not None:
                contexts.append(active_subtitle)
            for task in contexts:
                task.cancelled.set()
        self._cancel_contexts(contexts)
        if removed_subtitles:
            self._try_next_subtitle()

    def queue_subtitles(self, path: str, key: str = '') -> str:
        """Make subtitles for a video already on disk; returns its queue key.

        `key` keeps an existing row (a finished download); without it the
        file gets its own row under its file:// URL. Uses the subtitle mode
        downloads use; ValueError when subtitles are off or the file is
        missing.
        """
        path = os.path.abspath(str(path or ''))
        if not os.path.isfile(path):
            raise ValueError(T('subtitle_file_missing', path=path))
        mode = normalize_subtitle_mode(self._subtitle_mode_getter())
        if mode == 'none':
            raise ValueError(T('subtitle_not_configured'))
        key = key or local_video_key(path)
        with self._lock:
            if self._url_inflight_locked(key):
                return key
            item = self._items.get(key)
            if item is None:
                item = DownloadItem(key, Path(path).stem, dest=os.path.dirname(path))
            else:
                self._items.pop(key)
            item.error = ''
            item.resume = False
            self._items[key] = item
            task = _DownloadTask(
                key, item.dest, self._cancel_epoch, item.source_subtitle_evidence)
            task.job = _LocalVideoJob(path)
            task.subtitle_mode = mode
            self._subtitle_pending.append(task)
            self._set_state(key, '字幕準備中', progress=0)
        self._try_next_subtitle()
        return key

    def enqueue(self, url: str, dest: str):
        local = local_video_path(url)
        if local:
            # A file's row is retried or resumed by making its subtitles again.
            try:
                self.queue_subtitles(local, key=url)
            except ValueError as exc:
                self._set_state(url, '未完成', error=str(exc))
            return
        start_task = None
        with self._lock:
            if self._url_inflight_locked(url):
                return
            item = self._items.get(url)
            if item:
                item.dest = dest or item.dest
                self._items[url] = self._items.pop(url)
            else:
                self._items[url] = DownloadItem(url, dest=dest)
                item = self._items[url]
            task = _DownloadTask(
                url, dest, self._cancel_epoch,
                item.source_subtitle_evidence)
            if len(self._active) < self._max_concurrent:
                self._active[url] = task
                start_task = task
            else:
                self._pending.append(task)
                self._set_state(url, '等待中')
        if start_task is not None:
            self._start_download_thread(start_task)

    def cancel_all(self, cleanup: bool = True):
        with self._lock:
            self._cancel_epoch += 1
            pending = list(self._pending)
            pending_subtitles = list(self._subtitle_pending)
            self._pending.clear()
            self._subtitle_pending.clear()
            active = list(self._active.values())
            active_subtitles = list(self._subtitle_active.values())
            contexts = pending + pending_subtitles + active + active_subtitles
            for task in contexts:
                task.cancelled.set()
                self._set_state(task.url, '已取消')
        self._cancel_contexts(contexts, cleanup=cleanup)

    def clear_all(self):
        self.cancel_all()
        with self._lock:
            self._items.clear()

    def _run(self, url: str, dest: str, epoch: int | None = None):
        """Compatibility entry point used by focused tests and older callers."""
        with self._lock:
            task = self._active.get(url)
            if task is None:
                item = self._items.get(url)
                task = _DownloadTask(
                    url, dest, self._cancel_epoch if epoch is None else epoch,
                    (
                        item.source_subtitle_evidence
                        if item is not None else ()))
                self._active[url] = task
        self._run_download(task)

    def _run_download(self, task: _DownloadTask):
        url = task.url
        self._set_context_state(task, '準備中')
        try:
            self._prep_sem.acquire()
            try:
                if self._context_cancelled(task):
                    self._complete_download(task, '已取消')
                    return
                job = M3U8Sites.CreateSite(url, task.dest)
                if (
                        job is not None
                        and hasattr(job, 'add_source_subtitle_evidence')):
                    job.add_source_subtitle_evidence(
                        task.source_subtitle_evidence)
                with self._lock:
                    if self._active.get(url) is task:
                        task.job = job
            finally:
                self._prep_sem.release()
            if self._context_cancelled(task):
                if job is not None:
                    try:
                        job._cancel_job = True
                    except Exception:
                        pass
                self._complete_download(task, '已取消')
                return
            if not job:
                self._complete_download(task, '網址錯誤')
                return
            if not job.is_url_vaildate():
                err = getattr(job, '_last_error', None)
                if isinstance(err, MirrorsBlockedError):
                    error = ERR_BLOCKED
                else:
                    error = str(err) if err else T('parse_failed_short')
                self._complete_download(
                    task, '封鎖/解析失敗', error=error)
                return
            if self._context_cancelled(task):
                try:
                    job._cancel_job = True
                except Exception:
                    pass
                self._complete_download(task, '已取消')
                return
            name = job.target_name() or ''
            self._set_context_state(task, '下載中', name=name)
            job._progress_callback = (
                lambda d, t, s: self._on_context_progress(task, d, t, s))
            if self._context_cancelled(task):
                try:
                    job._cancel_job = True
                except Exception:
                    pass
                self._complete_download(task, '已取消')
                return
            ok = job.start_download()
            if ok is False and not job._cancel_job:
                raise Exception(T('parse_failed_short'))
            if job._cancel_job or self._context_cancelled(task):
                self._complete_download(task, '已取消')
                return
            mode = normalize_subtitle_mode(self._subtitle_mode_getter())
            if mode != 'none':
                if self._queue_subtitle(task, mode):
                    return
                if self._context_cancelled(task):
                    self._complete_download(task, '已取消')
                    return
            self._complete_download(task, '已下載', progress=100)
        except Exception as exc:
            try:
                print(f'[下載失敗] {url}\n  {exc}', flush=True)
            except Exception:
                pass
            if self._context_cancelled(task):
                self._complete_download(task, '已取消')
            elif isinstance(exc, MirrorsBlockedError):
                self._complete_download(
                    task, '封鎖/解析失敗', error=ERR_BLOCKED)
            else:
                self._complete_download(task, '未完成', error=str(exc))

    def _try_next(self):
        task = None
        with self._lock:
            while self._pending and len(self._active) < self._max_concurrent:
                candidate = self._pending.pop(0)
                if (candidate.cancelled.is_set() or
                        candidate.epoch != self._cancel_epoch):
                    candidate.cancelled.set()
                    self._set_state(candidate.url, '已取消')
                    continue
                self._active[candidate.url] = candidate
                if candidate.url in self._items:
                    self._items[candidate.url] = self._items.pop(candidate.url)
                task = candidate
                break
        if task is not None:
            self._start_download_thread(task)

    def _queue_subtitle(self, task: _DownloadTask, mode: str) -> bool:
        with self._lock:
            if (self._active.get(task.url) is not task or
                    self._context_cancelled_locked(task)):
                return False
            task.subtitle_mode = mode
            self._active.pop(task.url, None)
            self._subtitle_pending.append(task)
            self._set_state(task.url, '字幕準備中', progress=0)
        # The video download slot is free before any subtitle work starts.
        self._try_next()
        self._try_next_subtitle()
        return True

    def _try_next_subtitle(self):
        task = None
        with self._lock:
            if self._subtitle_active:
                return
            while self._subtitle_pending:
                candidate = self._subtitle_pending.pop(0)
                if (candidate.cancelled.is_set() or
                        candidate.epoch != self._cancel_epoch):
                    candidate.cancelled.set()
                    self._set_state(candidate.url, '已取消')
                    continue
                self._subtitle_active[candidate.url] = candidate
                task = candidate
                break
        if task is not None:
            threading.Thread(
                target=self._run_subtitle, args=(task,), daemon=True).start()

    def _run_subtitle(self, task: _DownloadTask):
        job = task.job
        warning = ''
        completion_state = '已下載'

        def _subtitle_progress(stage, percent):
            state = _SUBTITLE_STATE_BY_STAGE.get(stage)
            if state:
                self._set_context_state(
                    task, state,
                    progress=percent if percent is not None else -1)

        try:
            if self._context_cancelled(task):
                raise SubtitleCancelled()
            evidence = set(task.source_subtitle_evidence)
            evidence_getter = getattr(
                job, 'source_subtitle_evidence', None)
            if callable(evidence_getter):
                evidence.update(normalize_source_subtitle_evidence(
                    evidence_getter()))
            evidence = normalize_source_subtitle_evidence(evidence)
            subtitle_kwargs = {
                'progress_callback': _subtitle_progress,
                'cancel_check': lambda: (
                    self._context_cancelled(task) or bool(job._cancel_job)),
            }
            if evidence:
                subtitle_kwargs['source_subtitle_evidence'] = evidence
            subtitle_result = generate_subtitles(
                job._get_video_savename(), task.subtitle_mode,
                **subtitle_kwargs)
            if (
                    subtitle_result.satisfied_by_source
                    and not subtitle_result.files):
                completion_state = '已下載'
                print(T('subtitle_source_chinese_skip'), flush=True)
            elif subtitle_result.no_speech:
                completion_state = '未偵測到日語語音'
            elif (
                    not subtitle_result.files
                    and not subtitle_result.satisfied_by_source):
                completion_state = '未完成'
                warning = T(
                    'subtitle_failed', error=T('subtitle_empty_result'))
        except SubtitleCancelled:
            task.cancelled.set()
        except Exception as exc:
            warning = T('subtitle_failed', error=_failure_message(exc))

        if (task.cancelled.is_set() or self._context_cancelled(task) or
                bool(getattr(job, '_cancel_job', False))):
            self._complete_subtitle(task, '已取消')
        else:
            self._complete_subtitle(
                task, completion_state, progress=100,
                error=warning if warning else None)

    def _start_download_thread(self, task: _DownloadTask):
        threading.Thread(
            target=self._run_download, args=(task,), daemon=True).start()

    def is_inflight(self, url: str) -> bool:
        """Whether a download or subtitle task for `url` is running or waiting to run."""
        with self._lock:
            return self._url_inflight_locked(url)

    def _url_inflight_locked(self, url: str) -> bool:
        return (
            url in self._active
            or url in self._subtitle_active
            or any(task.url == url for task in self._pending)
            or any(task.url == url for task in self._subtitle_pending)
        )

    def _context_inflight_locked(self, task: _DownloadTask) -> bool:
        return (
            self._active.get(task.url) is task
            or self._subtitle_active.get(task.url) is task
            or any(candidate is task for candidate in self._pending)
            or any(candidate is task for candidate in self._subtitle_pending)
        )

    def _context_cancelled_locked(self, task: _DownloadTask) -> bool:
        return (
            task.cancelled.is_set()
            or task.epoch != self._cancel_epoch
            or not self._context_inflight_locked(task)
        )

    def _context_cancelled(self, task: _DownloadTask) -> bool:
        with self._lock:
            return self._context_cancelled_locked(task)

    def _set_context_state(self, task: _DownloadTask, state: str,
                           name: str = '', progress: int = -1, error=None):
        with self._lock:
            if self._context_cancelled_locked(task):
                return
            self._set_state(
                task.url, state, name=name, progress=progress, error=error)

    def _complete_download(self, task: _DownloadTask, state: str,
                           progress: int = -1, error=None):
        with self._lock:
            if self._active.get(task.url) is not task:
                return
            if self._context_cancelled_locked(task) and state != '已取消':
                state, progress, error = '已取消', -1, None
            self._set_state(
                task.url, state, progress=progress, error=error)
            self._active.pop(task.url, None)
        self._try_next()

    def _complete_subtitle(self, task: _DownloadTask, state: str,
                           progress: int = -1, error=None):
        with self._lock:
            if self._subtitle_active.get(task.url) is not task:
                return
            if self._context_cancelled_locked(task) and state != '已取消':
                state, progress, error = '已取消', -1, None
            self._set_state(
                task.url, state, progress=progress, error=error)
            self._subtitle_active.pop(task.url, None)
        self._try_next_subtitle()

    @staticmethod
    def _cancel_contexts(contexts, cleanup: bool = True):
        seen = set()
        for task in contexts:
            if id(task) in seen:
                continue
            seen.add(id(task))
            task.cancelled.set()
            job = task.job
            if not job or not hasattr(job, 'cancel_download'):
                continue
            try:
                job.cancel_download(cleanup=cleanup)
            except TypeError:
                try:
                    job.cancel_download()
                except Exception:
                    pass
            except Exception:
                pass
            if cleanup and hasattr(job, 'cleanup_temp'):
                try:
                    job.cleanup_temp()
                except Exception:
                    pass

    def _set_state(self, url: str, state: str, name: str = '', progress: int = -1, error=None):
        with self._lock:
            item = self._items.get(url)
            if item:
                item.state = state
                if name:
                    item.name = name
                if progress >= 0:
                    item.progress = progress
                if error is not None:
                    item.error = error
                elif state not in ('未完成', '封鎖/解析失敗'):
                    item.error = ''
                if state != '下載中':
                    item.speed = ''

    def _on_progress(self, url: str, done: int, total: int, speed_bps: float):
        if total <= 0:
            return
        pct = int(done * 100 / total)
        spd = (f'{speed_bps / 1024:.0f} KB/s' if speed_bps < 1024 * 1024
               else f'{speed_bps / 1024 / 1024:.1f} MB/s')
        with self._lock:
            item = self._items.get(url)
            if item:
                item.progress = pct
                item.speed = spd

    def _on_context_progress(self, task: _DownloadTask, done: int,
                             total: int, speed_bps: float):
        with self._lock:
            if (self._active.get(task.url) is not task or
                    self._context_cancelled_locked(task)):
                return
            self._on_progress(task.url, done, total, speed_bps)

    def save_csv(self, path: str):
        with self._lock:
            items = list(self._items.values())
        # Python 3.7+ dict insertion order is used as the recency proxy for
        # capped terminal history; resumable items are never dropped.
        items = _select_persist(items, MAX_PERSIST_ROWS)
        folder = os.path.dirname(path)
        if folder:
            os.makedirs(folder, exist_ok=True)
        tmp = path + '.tmp'
        with open(tmp, 'w', encoding='utf-8', newline='') as f:
            w = csv.writer(f)
            w.writerow([
                '狀態', '名稱', '進度', '速度', '網址', '目標',
                '字幕來源證據', '續傳',
            ])
            for item in items:
                w.writerow([item.state, item.name, f'{item.progress}%',
                            item.speed, item.url, item.dest,
                            '|'.join(item.source_subtitle_evidence),
                            '1' if item.resume else '0'])
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, path)

    def load_csv(self, path: str):
        try:
            if not os.path.exists(path):
                return
            with open(path, 'r', encoding='utf-8') as f:
                for idx, row in enumerate(csv.DictReader(f)):
                    if idx >= HARD_LOAD_LIMIT:
                        break
                    url = row.get('網址', '')
                    if url:
                        state = row.get('狀態', '')
                        if state in (
                                '下載中', '準備中', '等待中',
                                '字幕準備中', '字幕辨識中', '字幕翻譯中'):
                            state = '未完成'
                        item = self.add_item(
                            url, row.get('名稱', ''), state,
                            row.get('目標', ''),
                            row.get('字幕來源證據', ''))
                        item.resume = (row.get('續傳') == '1')
                        progress = (row.get('進度', '') or '').rstrip('%')
                        try:
                            item.progress = int(float(progress))
                        except (TypeError, ValueError):
                            pass
                        item.speed = row.get('速度', '') or ''
            # Keep load memory bounded after the safety read limit. Python 3.7+
            # dict insertion order is the recency proxy for terminal items.
            kept = _select_persist(self.get_items(), MAX_PERSIST_ROWS)
            keep_urls = {item.url for item in kept}
            with self._lock:
                for url in list(self._items.keys()):
                    if url not in keep_urls:
                        self._items.pop(url, None)
        except (OSError, UnicodeDecodeError, csv.Error):
            _log.warning('download queue %s is unreadable; moved to .bak and '
                         'starting with an empty queue', path, exc_info=True)
            try:
                os.replace(path, path + '.bak')
            except Exception:
                _log.warning('could not move %s aside', path, exc_info=True)

    @property
    def active_count(self) -> int:
        with self._lock:
            return len(self._active)

    @property
    def pending_count(self) -> int:
        with self._lock:
            return len(self._pending)

    @property
    def subtitle_active_count(self) -> int:
        with self._lock:
            return len(self._subtitle_active)

    @property
    def subtitle_pending_count(self) -> int:
        with self._lock:
            return len(self._subtitle_pending)

    @property
    def inflight_count(self) -> int:
        """Total running or queued downloads and subtitle tasks."""
        with self._lock:
            return (
                len(self._active) + len(self._pending)
                + len(self._subtitle_active) + len(self._subtitle_pending))

    def mark_inflight_for_resume(self):
        """Persist-flag every running/queued task so it can resume on the
        next launch. In-memory item states are reset to 未完成; the caller is
        responsible for saving the CSV before cancelling the contexts."""
        with self._lock:
            for item in self._items.values():
                if item.state in INFLIGHT_STATES:
                    item.state = '未完成'
                    item.speed = ''
                    item.resume = True

    def auto_resume_pending(self):
        """Re-enqueue items previously flagged for resume (e.g. the app was
        closed while tasks were running). Clears the flag so a later launch
        does not resume them a second time."""
        to_enqueue = []
        with self._lock:
            for item in self._items.values():
                if item.resume and item.state in ('未完成', '已取消'):
                    item.resume = False
                    item.speed = ''
                    item.error = ''
                    to_enqueue.append((item.url, item.dest or 'download'))
        for url, dest in to_enqueue:
            try:
                self.enqueue(url, dest or 'download')
            except Exception as exc:
                try:
                    print(f'[auto resume failed] {url}\n  {exc}', flush=True)
                except Exception:
                    pass
