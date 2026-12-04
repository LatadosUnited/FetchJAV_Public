"""The user's own tags on videos ("loira", "step-mom", ...).

Any video can carry tags: a browse card, a saved video or a download. Each
tagged video is kept once, by URL, with what is needed to show its card
again (title, cover, duration, site), in the preferences file next to the
saved videos (`video_tags`, newest first). A video whose last tag is taken
off is dropped. Tags match without regard to case: the spelling first used
is the one kept.
"""

import re

import applog
import config

_log = applog.get('video_tags')

PREF_KEY = 'video_tags'
MAX_TAG_LEN = 40
MAX_TAGS_PER_VIDEO = 30
_CARD_FIELDS = ('title', 'thumbnail', 'duration', 'site')
_SPACES = re.compile(r'\s+')


def normalize_tag(name):
    """A tag as stored: trimmed, inner spaces collapsed, at most 40 characters."""
    return _SPACES.sub(' ', str(name or '')).strip()[:MAX_TAG_LEN].strip()


def _key(name):
    return normalize_tag(name).casefold()


def _entries(prefs):
    raw = prefs.get(PREF_KEY)
    if not isinstance(raw, list):
        return []
    return [e for e in raw if isinstance(e, dict) and isinstance(e.get('url'), str)
            and e['url'] and isinstance(e.get('tags'), list)]


def _load():
    try:
        with config._prefs_lock:
            return _entries(config._load_prefs())
    except Exception:
        _log.warning('could not read the video tags', exc_info=True)
        return []


def _update(change):
    """Apply change(entries) -> entries under the prefs lock and save."""
    with config._prefs_lock:
        prefs = config._load_prefs()
        entries = change(_entries(prefs))
        prefs[PREF_KEY] = entries
        config._save_prefs(prefs)
        return entries


def _spellings(entries):
    """casefold -> the spelling already in use."""
    found = {}
    for entry in entries:
        for tag in entry['tags']:
            found.setdefault(_key(tag), normalize_tag(tag))
    return found


def _clean(tags, spellings):
    out, seen = [], set()
    for tag in tags or ():
        name = normalize_tag(tag)
        key = name.casefold()
        if not name or key in seen:
            continue
        seen.add(key)
        out.append(spellings.get(key, name))
    return out[:MAX_TAGS_PER_VIDEO]


def all_tags(entries=None):
    """[{'name', 'count'}] for every tag in use, A-Z."""
    entries = _load() if entries is None else entries
    counts, names = {}, {}
    for entry in entries:
        for tag in entry['tags']:
            key = _key(tag)
            if key:
                counts[key] = counts.get(key, 0) + 1
                names.setdefault(key, normalize_tag(tag))
    return [{'name': names[k], 'count': counts[k]}
            for k in sorted(counts, key=lambda k: (names[k].casefold(), names[k]))]


def tags_for(url):
    url = str(url or '').strip()
    for entry in _load():
        if entry['url'] == url:
            return list(entry['tags'])
    return []


def videos_with(tag):
    """The cards of the videos carrying `tag`, most recently tagged first."""
    key = _key(tag)
    if not key:
        return []
    return [_card(e) for e in _load() if any(_key(t) == key for t in e['tags'])]


def _card(entry):
    card = {'url': entry['url'], 'tags': list(entry['tags'])}
    for field in _CARD_FIELDS:
        value = entry.get(field)
        card[field] = value if isinstance(value, str) else ''
    return card


def set_tags(video, tags):
    """Give the video exactly these tags (none: forget it). Returns its tags."""
    url = str((video or {}).get('url') or '').strip()
    if not url:
        raise ValueError('missing video url')
    result = []

    def change(entries):
        old = next((e for e in entries if e['url'] == url), None)
        rest = [e for e in entries if e['url'] != url]
        clean = _clean(tags, _spellings(rest))
        result[:] = clean
        if not clean:
            return rest
        entry = dict(old or {})
        entry.update({'url': url, 'tags': clean})
        for field in _CARD_FIELDS:
            value = (video or {}).get(field)
            if isinstance(value, str) and value.strip():
                entry[field] = value.strip()
        return [entry] + rest

    _update(change)
    return result


def rename_tag(old, new):
    """Rename a tag on every video; renaming onto an existing tag merges them."""
    old_key, new_name = _key(old), normalize_tag(new)
    if not old_key or not new_name:
        raise ValueError('a tag name is required')

    def change(entries):
        spellings = _spellings(entries)
        spellings.pop(old_key, None)
        target = spellings.get(new_name.casefold(), new_name)
        for entry in entries:
            if any(_key(t) == old_key for t in entry['tags']):
                entry['tags'] = _clean([target if _key(t) == old_key else t
                                        for t in entry['tags']], {})
        return entries

    return all_tags(_update(change))


def delete_tag(name):
    """Take a tag off every video (videos left with no tag are dropped)."""
    key = _key(name)

    def change(entries):
        kept = []
        for entry in entries:
            entry['tags'] = [t for t in entry['tags'] if _key(t) != key]
            if entry['tags']:
                kept.append(entry)
        return kept

    return all_tags(_update(change))
