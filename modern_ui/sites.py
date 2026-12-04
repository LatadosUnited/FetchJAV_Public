"""Browsable site registry, sidebar navigation data and page fetch helper."""

from M3U8Sites.SiteJableTV import JableTVBrowser
from M3U8Sites.SiteMissAV import MissAVBrowser
from M3U8Sites.SiteSupJav import SupJavBrowser
from M3U8Sites.SiteHanime1 import Hanime1Browser
from M3U8Sites.SiteHanimeTV import HanimeTVBrowser
from M3U8Sites.SiteTnaFlix import TnaFlixBrowser
from M3U8Sites.SitePornhub import PornhubBrowser
from M3U8Sites.SiteXHamster import XHamsterBrowser
from M3U8Sites.M3U8Crawler import MirrorsBlockedError

SITES = {
    'JableTV': {'browser': JableTVBrowser},
    'MissAV': {'browser': MissAVBrowser},
    'SupJav': {'browser': SupJavBrowser},
    'Hanime1': {'browser': Hanime1Browser},
    'HanimeTV': {'browser': HanimeTVBrowser},
    'TnaFlix': {'browser': TnaFlixBrowser},
    'Pornhub': {'browser': PornhubBrowser},
    'XHamster': {'browser': XHamsterBrowser},
}

_ALL_SITE_KEYS = tuple(SITES.keys())


# English "popular tags" group shown at the top of the JableTV sidebar.
# Only slugs that actually exist on jable.tv are listed (others return 404).
JABLE_EN_TAG_GROUPS = [
    ('Big Tits', 'big-tits'),
    ('Blowjob', 'blowjob'),
    ('Creampie', 'creampie'),
    ('Married Woman', 'wife'),
    ('Shaved', 'hairless-pussy'),
    ('Titty Fuck', 'tit-wank'),
]

# MissAV homepage header mega-menu (English locale), mirrored into the sidebar
# above the Categories group. Each entry is (header_label, [(name, url)]).
MISS_AV_HEADER_NAV = [
    ('English subtitle', [
        ('English subtitle', 'https://missav.ai/dm23/en/english-subtitle'),
    ]),
    ('Watch JAV', [
        ('Recent update', 'https://missav.ai/dm539/en/new'),
        ('New Releases', 'https://missav.ai/dm635/en/release'),
        ('Uncensored leak', 'https://missav.ai/dm817/en/uncensored-leak'),
        ('Actress list', 'https://missav.ai/en/actresses'),
        ('Actress ranking', 'https://missav.ai/en/actresses/ranking'),
        ('Genre', 'https://missav.ai/en/genres'),
        ('Maker', 'https://missav.ai/en/makers'),
        ('VR', 'https://missav.ai/en/genres/VR'),
        ('Most viewed today', 'https://missav.ai/dm301/en/today-hot'),
        ('Most viewed by week', 'https://missav.ai/dm170/en/weekly-hot'),
        ('Most viewed by month', 'https://missav.ai/dm273/en/monthly-hot'),
    ]),
    ('Amateur', [
        ('SIRO', 'https://missav.ai/dm36/en/siro'),
        ('LUXU', 'https://missav.ai/dm34/en/luxu'),
        ('GANA', 'https://missav.ai/dm34/en/gana'),
        ('PRESTIGE PREMIUM', 'https://missav.ai/dm1004/en/maan'),
        ('S-CUTE', 'https://missav.ai/dm38/en/scute'),
        ('ARA', 'https://missav.ai/dm34/en/ara'),
    ]),
    ('Uncensored', [
        ('Uncensored leak', 'https://missav.ai/dm817/en/uncensored-leak'),
        ('FC2', 'https://missav.ai/dm597/en/fc2'),
        ('HEYZO', 'https://missav.ai/dm2208642/en/heyzo'),
        ('Tokyo Hot', 'https://missav.ai/dm42/en/tokyohot'),
        ('1pondo', 'https://missav.ai/dm5199603/en/1pondo'),
        ('Caribbeancom', 'https://missav.ai/dm7704788/en/caribbeancom'),
        ('Caribbeancompr', 'https://missav.ai/dm91887/en/caribbeancompr'),
        ('10musume', 'https://missav.ai/dm7208981/en/10musume'),
        ('pacopacomama', 'https://missav.ai/dm3600557/en/pacopacomama'),
        ('Gachinco', 'https://missav.ai/dm150/en/gachinco'),
        ('XXX-AV', 'https://missav.ai/dm42/en/xxxav'),
        ('Married Slash', 'https://missav.ai/dm37/en/marriedslash'),
        ('Naughty 4610', 'https://missav.ai/dm33/en/naughty4610'),
        ('Naughty 0930', 'https://missav.ai/dm37/en/naughty0930'),
    ]),
    ('Asia AV', [
        ('Madou', 'https://missav.ai/dm63/en/madou'),
        ('TWAV', 'https://missav.ai/dm31/en/twav'),
        ('Furuke', 'https://missav.ai/dm15/en/furuke'),
        ('Korean Live', 'https://missav.ai/en/klive'),
        ('Chinese Live', 'https://missav.ai/en/clive'),
    ]),
]
# ── Browse helper ────────────────────────────────────────────────────
def fetch_page_data(browser_cls, url: str) -> dict:
    """Fetch video list from a category/search URL. Returns dict with videos list."""
    try:
        videos = browser_cls.fetch_page(url)
        return {'videos': videos}
    except MirrorsBlockedError:
        raise
    except Exception as e:
        print(f'[瀏覽錯誤] {e}')
        return {'videos': []}
