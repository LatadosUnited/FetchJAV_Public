"""Find a video's stream with yt-dlp instead of a hand-written page parser.

yt-dlp knows how a thousand-odd sites deliver their videos and is updated when
they change, so a site adapter built on it only has to read listings (the
grid, search and categories); finding the video file is done here. Nothing is
downloaded by yt-dlp: it only reports the stream URLs, the headers the site
requires, the title, cover, duration and tags. The existing machinery then
plays (video_preview.PreviewProxyServer) or downloads (M3U8Crawler /
SiteSupJav._download_direct) the stream.

Stream URLs are signed and expire, so they are looked up when needed and not
stored.
"""

import config
import applog

_log = applog.get('sites.ytdlp')

EXTRACT_TIMEOUT_SECONDS = 20


class YtDlpUnavailable(RuntimeError):
    """yt-dlp is not installed."""


def available():
    try:
        import yt_dlp  # noqa: F401
    except ImportError:
        return False
    return True


def _proxy_option():
    """config's proxy route as yt-dlp's `proxy` option ('' = direct)."""
    routes = config.proxy_request_kwargs().get('proxies') or {}
    return routes.get('https') or routes.get('all') or ''


def _options(extra=None):
    opts = {
        'quiet': True,
        'no_warnings': True,
        'skip_download': True,
        'noplaylist': True,
        'socket_timeout': EXTRACT_TIMEOUT_SECONDS,
        'proxy': _proxy_option(),
        # The app's own logging; yt-dlp would otherwise print to the console.
        'logger': _QuietLogger(),
    }
    opts.update(extra or {})
    return opts


class _QuietLogger:
    def debug(self, msg):
        pass

    def info(self, msg):
        pass

    def warning(self, msg):
        _log.debug('yt-dlp: %s', msg)

    def error(self, msg):
        _log.debug('yt-dlp: %s', msg)


def extract(url, options=None):
    """yt-dlp's info dict for one video page. Raises on failure."""
    try:
        import yt_dlp
    except ImportError as exc:
        raise YtDlpUnavailable('yt-dlp is not installed') from exc
    with yt_dlp.YoutubeDL(_options(options)) as ydl:
        info = ydl.extract_info(url, download=False)
        if not isinstance(info, dict):
            raise ValueError('yt-dlp returned nothing for this page')
        if info.get('_type') == 'playlist':
            entries = [e for e in info.get('entries') or () if isinstance(e, dict)]
            if not entries:
                raise ValueError('this page is a playlist, not a video')
            info = entries[0]
        _attach_cookies(ydl, info)
    return info


def _attach_cookies(ydl, info):
    """Put the session's cookies for each stream into its http_headers.

    Some CDNs (Pornhub's MP4 host) refuse a stream URL without the cookies
    the page visit set; yt-dlp keeps those in its jar, which closes with it.
    """
    for fmt in info.get('formats') or [info]:
        stream = fmt.get('url')
        if not stream:
            continue
        try:
            cookie = ydl.cookiejar.get_cookie_header(stream)
        except Exception:
            cookie = ''
        if cookie:
            fmt['http_headers'] = {**(fmt.get('http_headers') or {}), 'Cookie': cookie}


def supports(url):
    """Whether a yt-dlp extractor other than the catch-all one claims `url`."""
    try:
        from yt_dlp.extractor import gen_extractor_classes
    except ImportError:
        return False
    for ie in gen_extractor_classes():
        if ie.ie_key() == 'Generic':
            continue
        try:
            if ie.suitable(url):
                return ie.working()
        except Exception:
            continue
    return False


def _has_audio(fmt):
    # 'none' means a video-only or audio-only stream; None means unknown
    # (progressive MP4s often omit codecs) and is taken as audio+video.
    return fmt.get('acodec') != 'none' and fmt.get('vcodec') != 'none'


def _is_hls(fmt):
    return str(fmt.get('protocol') or '').startswith('m3u8')


def _is_progressive(fmt):
    return (str(fmt.get('protocol') or '') in ('https', 'http')
            and str(fmt.get('ext') or '') == 'mp4')


def pick(formats, preference=''):
    """The format to use among `formats` for a resolution preference.

    preference is the app's setting: '' (highest), 'lowest' or a height such
    as '720' (the tallest at or below it, else the shortest above it).
    Formats without audio are skipped: the player cannot join separate
    audio and video streams.
    """
    items = [f for f in formats or () if f.get('url') and _has_audio(f)]
    if not items:
        return None
    known = [f for f in items if isinstance(f.get('height'), int)]
    if not known:
        return items[-1]  # yt-dlp lists formats worst to best
    pref = str(preference or '').strip().casefold()
    if pref == 'lowest':
        return min(known, key=lambda f: f['height'])
    if pref.isdigit():
        target = int(pref)
        at_or_below = [f for f in known if f['height'] <= target]
        if at_or_below:
            return max(at_or_below, key=lambda f: f['height'])
        return min(known, key=lambda f: f['height'])
    return max(known, key=lambda f: f['height'])


def streams(info, preference=''):
    """(progressive MP4 format, HLS format) for `preference`; either may be None."""
    formats = info.get('formats') or [info]
    mp4 = pick([f for f in formats if _is_progressive(f)], preference)
    hls = pick([f for f in formats if _is_hls(f)], preference)
    return mp4, hls


def format_duration(seconds):
    try:
        total = int(round(float(seconds)))
    except (TypeError, ValueError):
        return ''
    if total <= 0:
        return ''
    hours, rest = divmod(total, 3600)
    minutes, secs = divmod(rest, 60)
    return f'{hours}:{minutes:02d}:{secs:02d}' if hours else f'{minutes:02d}:{secs:02d}'


def _taller(a, b):
    return (a.get('height') or 0) > (b.get('height') or 0)


def apply_to_job(job, info, preference='', for_playback=False, taller_hls_downloads=False):
    """Fill a SiteSupJav-style job (`_direct_url` / `_m3u8url`) from `info`.

    Downloads take the progressive MP4 (one file, parallel ranges, resumable)
    and fall back to HLS; playback takes HLS first, which starts faster and
    seeks without range requests. With taller_hls_downloads (a site whose HLS
    uses .ts segments, which M3U8Crawler can download), a download takes the
    HLS when it is taller than the MP4 and keeps the MP4 as SiteSupJav's
    fallback.
    """
    mp4, hls = streams(info, preference)
    if for_playback:
        chosen = hls or mp4
    elif taller_hls_downloads and hls and mp4 and _taller(hls, mp4):
        chosen = hls
    else:
        chosen = mp4 or hls
    if chosen is None:
        raise ValueError('no stream with both audio and video was found')
    stream_headers = dict(chosen.get('http_headers') or info.get('http_headers') or {})
    page = info.get('webpage_url') or job._url
    stream_headers.setdefault('Referer', page)
    job._targetName = str(info.get('title') or info.get('id') or 'video')
    job._imageUrl = info.get('thumbnail') or None
    job._duration = format_duration(info.get('duration')) or None
    job._tags = list(info.get('tags') or [])
    job._categories = list(info.get('categories') or [])
    job._uploader = str(info.get('uploader') or '')
    job._extra_headers = stream_headers
    job.direct_stream_headers = stream_headers
    job._direct_referer = stream_headers.get('Referer') or page
    if chosen is hls:
        job._m3u8url = chosen['url']
        job._direct_url = None
        if mp4 and not for_playback:
            # The MP4 fallback needs its own headers (cookies differ per host).
            job._direct_url = mp4['url']
            job.direct_stream_headers = {
                **dict(mp4.get('http_headers') or {}), 'Referer': stream_headers['Referer']}
    else:
        job._m3u8url = None
        job._direct_url = chosen['url']
    return chosen
