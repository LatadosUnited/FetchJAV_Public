"""Settings, history and saved videos for the desktop app's Settings tab.

Every value goes through config.py, so it is the same preference file the
customtkinter app reads (%APPDATA%\\FetchJAV). Changes apply at once where the
old app applies them at once (concurrency, resolution, proxy). The tab's texts
come from the /i18n route (locales.py).
"""

import os

import config
import locales
from locales import T, state_label
from M3U8Sites.M3U8Crawler import set_resolution_pref
from modern_ui.sites import SITES

class SettingsError(Exception):
    def __init__(self, status, message):
        super().__init__(message)
        self.status = status
        self.message = message


def _proxy_status():
    """Status line of modern_ui/settings_tab._refresh_proxy_status."""
    mode = config.get_proxy_mode()
    if mode == 'manual' and config.get_proxy_url():
        return T('proxy_enabled'), 'ok'
    if mode == 'system':
        _url, status = config.refresh_system_proxy()
        return {
            'detected': (T('proxy_windows_enabled'), 'ok'),
            'pac': (T('proxy_windows_pac'), 'warn'),
            'invalid': (T('proxy_windows_invalid'), 'error'),
        }.get(status, (T('proxy_windows_missing'), 'warn'))
    return T('proxy_disabled'), 'off'


def cf_hosts():
    return sorted({h for mirrors in config.MIRRORS.values() for h in mirrors})


class Settings:
    def __init__(self, downloads):
        self._downloads = downloads
        # Apply the saved quality to the crawler, as the old app does on start.
        set_resolution_pref(config.get_resolution_pref())

    def snapshot(self):
        proxy_text, proxy_level = _proxy_status()
        data_dir = os.path.dirname(config.queue_csv_path())
        return {
            'lang': locales.get_lang(),
            'theme': config.get_theme(),
            'languages': [{'code': c, 'name': n} for c, n in locales.LANGUAGES],
            'sites': [{'key': k, 'active': k not in config.get_inactive_sites()}
                      for k in SITES],
            'concurrency': config.get_download_concurrency(),
            'concurrency_max': config.MAX_DOWNLOAD_CONCURRENCY,
            'workers': config.get_max_workers_per_video(),
            'workers_max': config.MAX_WORKERS_PER_VIDEO,
            'resolution': config.get_resolution_pref(),
            'resolutions': ['highest', '1080', '720', '480', '360', 'lowest'],
            'filename_mode': config.get_filename_mode(),
            'proxy': {
                'mode': config.get_proxy_mode(),
                'url': config.get_proxy_url(),
                'status': proxy_text,
                'level': proxy_level,
            },
            'cf': {
                'hosts': cf_hosts(),
                'set': config.cf_override_hosts(),
                'overrides': {h: config.get_cf_override(h) or {} for h in config.cf_override_hosts()},
            },
            'paths': {
                'data': data_dir,
                'queue': config.queue_csv_path(),
            },
        }

    def update(self, body):
        """Apply one setting: {"key": ..., "value": ...}."""
        key = body.get('key')
        value = body.get('value')
        if key == 'lang':
            codes = {c for c, _ in locales.LANGUAGES}
            if value not in codes:
                raise SettingsError(400, 'unknown language')
            config.set_ui_lang(value)
            locales.set_lang(value)
        elif key == 'theme':
            if value not in ('system', 'dark', 'light'):
                raise SettingsError(400, 'theme must be system, dark or light')
            config.set_theme(value)
        elif key == 'inactive_sites':
            if not isinstance(value, list) or not all(isinstance(v, str) for v in value):
                raise SettingsError(400, 'inactive_sites must be a list of site keys')
            inactive = {v for v in value if v in SITES}
            if len(inactive) >= len(SITES):
                raise SettingsError(400, 'keep at least one site active')
            config.set_inactive_sites(inactive)
        elif key == 'concurrency':
            self._downloads.manager.max_concurrent = config.set_download_concurrency(value)
        elif key == 'workers':
            config.set_max_workers_per_video(value)
        elif key == 'resolution':
            config.set_resolution_pref(value)
            set_resolution_pref(config.get_resolution_pref())
        elif key == 'filename_mode':
            config.set_filename_mode(value)
        elif key == 'proxy':
            mode = (value or {}).get('mode') if isinstance(value, dict) else None
            try:
                if mode == 'manual':
                    if not config.set_proxy_url((value or {}).get('url', '')):
                        raise ValueError('empty proxy URL')
                elif mode == 'system':
                    config.set_proxy_mode('system')
                elif mode == 'direct':
                    config.set_proxy_url('')
                else:
                    raise SettingsError(400, 'proxy mode must be manual, system or direct')
            except ValueError:
                raise SettingsError(400, T('proxy_invalid'))
        elif key == 'cf':
            if not isinstance(value, dict) or value.get('host') not in cf_hosts():
                raise SettingsError(400, 'unknown Cloudflare host')
            config.set_cf_override(value['host'], value.get('cookie', ''), value.get('ua', ''))
        else:
            raise SettingsError(400, f'unknown setting: {key}')
        return self.snapshot()

    # ── history and saved videos ─────────────────────────────────────
    @staticmethod
    def history():
        downloads = [dict(i, label=state_label(i.get('state') or '已下載'))
                     for i in config.get_download_history() if isinstance(i, dict)]
        return {'downloads': downloads, 'views': config.get_view_history()}

    @staticmethod
    def history_remove(kind, url):
        if kind == 'downloads':
            config.remove_download_history(url)
        elif kind == 'views':
            config.remove_view_history(url)
        else:
            raise SettingsError(400, 'kind must be downloads or views')

    @staticmethod
    def history_clear(kind):
        if kind == 'downloads':
            config.clear_download_history()
        elif kind == 'views':
            config.clear_view_history()
        else:
            raise SettingsError(400, 'kind must be downloads or views')

    @staticmethod
    def saved_list():
        return config.get_saved_videos()

    @staticmethod
    def saved_remove(url):
        config.remove_saved_video(url)

    @staticmethod
    def saved_clear():
        config.clear_saved_videos()

    def open_data_folder(self):
        self._downloads.open_path(os.path.dirname(config.queue_csv_path()))
