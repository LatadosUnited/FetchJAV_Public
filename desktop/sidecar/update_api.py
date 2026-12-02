"""Update check for the desktop app.

The GitHub release check is the customtkinter app's (updater.check_latest),
but the desktop app has its own installer and version number, so a release
only counts as an update when it carries a desktop installer asset
("FetchJAV Desktop_<version>_x64-setup.exe", as `tauri build` names it) with
a newer version. "Install" downloads that installer and starts it; the NSIS
installer closes the running app and installs over it.
"""

import json
import os
import re
import sys
import tempfile
import threading

import updater

_ASSET_RE = re.compile(r'desktop[._ ]?_?(\d+\.\d+\.\d+)[^/]*-setup\.exe$', re.IGNORECASE)


class UpdateError(Exception):
    def __init__(self, status, message):
        super().__init__(message)
        self.status = status
        self.message = message


def desktop_version():
    """Version of the running desktop app (set by the Rust shell)."""
    env = os.environ.get('FETCHJAV_DESKTOP_VERSION', '').strip()
    if env:
        return env
    # Started by hand from source: read it from desktop/package.json.
    try:
        path = os.path.join(os.path.dirname(__file__), '..', 'package.json')
        with open(path, encoding='utf-8') as f:
            return str(json.load(f).get('version') or '0.0.0')
    except (OSError, ValueError):
        return '0.0.0'


def desktop_asset(assets):
    """(version, url) of the desktop installer among a release's assets."""
    best = None
    for name, url in (assets or {}).items():
        m = _ASSET_RE.search(name)
        if m and (best is None or updater.is_newer(m.group(1), best[0])):
            best = (m.group(1), url)
    return best


class Updates:
    def __init__(self):
        self._lock = threading.Lock()
        self._info = None  # last check: {'version', 'url', 'notes', 'page'}
        self._install = {'state': 'idle', 'pct': 0}

    def check(self):
        current = desktop_version()
        latest = updater.check_latest()
        if latest is None:
            return {'state': 'failed', 'current': current}
        found = desktop_asset(latest.get('assets'))
        if not found or not updater.is_newer(found[0], current):
            return {'state': 'uptodate', 'current': current}
        notes = next((ln.strip()[:180] for ln in (latest.get('notes') or '').splitlines()
                      if ln.strip()), '')
        with self._lock:
            self._info = {'version': found[0], 'url': found[1], 'notes': notes,
                          'page': latest.get('html_url') or ''}
        return {
            'state': 'available',
            'current': current,
            'version': found[0],
            'notes': notes,
            'page': latest.get('html_url') or '',
            # From source there is no installed app to replace.
            'can_install': updater.is_frozen(),
        }

    def install(self):
        """Download the installer found by check() in the background."""
        with self._lock:
            info = self._info
            if info is None:
                raise UpdateError(409, 'check for updates first')
            if not updater.is_frozen():
                raise UpdateError(409, 'running from source')
            if self._install['state'] == 'downloading':
                return dict(self._install)
            self._install = {'state': 'downloading', 'pct': 0}
        threading.Thread(target=self._download, args=(info,), daemon=True).start()
        return self.status()

    def _download(self, info):
        dest = os.path.join(tempfile.gettempdir(), f'FetchJAV-Desktop-{info["version"]}-setup.exe')

        def progress(done, total):
            if total:
                with self._lock:
                    self._install['pct'] = int(done * 100 / total)

        ok = updater.download_asset(info['url'], dest, progress_cb=progress)
        if ok:
            try:
                os.startfile(dest)  # noqa: S606 (our own downloaded installer)
            except OSError as exc:
                print(f'[update] {exc}', file=sys.stderr, flush=True)
                ok = False
        with self._lock:
            self._install = {'state': 'started' if ok else 'failed', 'pct': 100 if ok else 0}

    def status(self):
        with self._lock:
            return dict(self._install)
