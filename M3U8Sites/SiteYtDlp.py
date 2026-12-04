#!/usr/bin/env python
# coding: utf-8
"""Any video page yt-dlp supports, for links pasted into the download queue.

Listed last in M3U8Sites.siteList, so a site with its own adapter keeps it.
Only formats with audio and video together are used (see ytdlp_source.pick),
so sites that serve them only as separate streams report no stream.
"""

import hashlib
import re

from M3U8Sites import ytdlp_source
from M3U8Sites.M3U8Crawler import get_resolution_pref
from M3U8Sites.SiteSupJav import SiteSupJav


def _temp_id(url):
    """A short folder-safe id for the page (the extractor's id when it has one)."""
    try:
        from yt_dlp.extractor import gen_extractor_classes
        for ie in gen_extractor_classes():
            if ie.ie_key() != 'Generic' and ie.suitable(url):
                vid = ie.get_temp_id(url)
                if vid:
                    return re.sub(r'[^A-Za-z0-9_-]', '_', str(vid))[:60]
                break
    except Exception:
        pass
    return hashlib.sha1(url.encode('utf-8')).hexdigest()[:16]


class SiteYtDlp(SiteSupJav):
    direct_site_name = 'yt-dlp'

    _direct_url = None
    _direct_referer = None

    @classmethod
    def validate_url(cls, url):
        url = str(url or '').strip()
        if not url.lower().startswith(('http://', 'https://')):
            return None
        if not ytdlp_source.available() or not ytdlp_source.supports(url):
            return None
        return _temp_id(url)

    def _transform_segment(self, data):
        return data

    def is_url_vaildate(self):
        return bool(self._m3u8url or getattr(self, '_direct_url', None))

    def get_url_infos(self):
        self._direct_url = None
        self._direct_referer = None
        self._m3u8url = None
        info = ytdlp_source.extract(self._url)
        try:
            pref = get_resolution_pref()
        except Exception:
            pref = ''
        ytdlp_source.apply_to_job(self, info, preference=pref,
                                  for_playback=self._prefer_site_default)

    def _m3u8_headers(self):
        return getattr(self, '_extra_headers', None) or {}
