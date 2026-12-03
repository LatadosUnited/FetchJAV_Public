"""Diagnostic log for failures the app recovers from on its own.

Code that keeps going after an error (a preference that could not be saved,
an unreadable queue file) logs it here instead of discarding it:

    import applog
    log = applog.get(__name__)
    ...
    except OSError:
        log.warning('could not save the queue', exc_info=True)

setup() is called once by each app (main.py, desktop/sidecar/fetchjav_api.py)
and writes to %APPDATA%\\FetchJAV\\logs\\<app>.log (three files of 1 MB at
most), plus stderr when there is one: the classic app runs under pythonw and
has no console. Without setup(), warnings still reach stderr through Python's
default handler.

Failures that are expected now and then (a mirror that times out, a segment
that is retried) are logged at DEBUG, which is off by default: set
FETCHJAV_LOG_LEVEL=DEBUG to write them too.
"""

import logging
import logging.handlers
import os
import sys

ROOT = 'fetchjav'
MAX_BYTES = 1024 * 1024
BACKUPS = 3

_configured = False


def get(name):
    """Logger for a module: applog.get(__name__)."""
    return logging.getLogger(f'{ROOT}.{name}')


def log_dir():
    base = os.environ.get('APPDATA') or os.path.expanduser('~')
    return os.path.join(base, 'FetchJAV', 'logs')


def _level_from_env(default):
    name = os.environ.get('FETCHJAV_LOG_LEVEL', '').strip().upper()
    level = logging.getLevelName(name) if name else default
    return level if isinstance(level, int) else default


def setup(app='fetchjav', level=None):
    """Send the app's log to a rotating file (and stderr). Safe to call twice.

    Returns the log file's path, or '' if the file could not be opened.
    """
    global _configured
    root = logging.getLogger(ROOT)
    if _configured:
        return getattr(root, '_fetchjav_log_path', '')
    _configured = True
    root.setLevel(_level_from_env(logging.INFO) if level is None else level)
    fmt = logging.Formatter('%(asctime)s %(levelname)s %(name)s: %(message)s')
    path = os.path.join(log_dir(), f'{app}.log')
    try:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        handler = logging.handlers.RotatingFileHandler(
            path, maxBytes=MAX_BYTES, backupCount=BACKUPS, encoding='utf-8')
    except OSError:
        path = ''
    else:
        handler.setFormatter(fmt)
        root.addHandler(handler)
    if sys.stderr is not None:
        stream = logging.StreamHandler(sys.stderr)
        stream.setFormatter(fmt)
        root.addHandler(stream)
    root._fetchjav_log_path = path
    return path
