"""Desktop app core (desktop/sidecar): search ranking, Search From All,
"more from" candidates and the desktop update check. No network."""

import os
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..'))
SIDECAR = os.path.join(ROOT, 'desktop', 'sidecar')
for path in (ROOT, SIDECAR):
    if path not in sys.path:
        sys.path.insert(0, path)

import fetchjav_api  # noqa: E402
import update_api  # noqa: E402
from preview_api import Previews  # noqa: E402


class _TempAppData(unittest.TestCase):
    """Run against an empty preference folder, never the user's."""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self._env = patch.dict(os.environ, {'APPDATA': self._tmp.name})
        self._env.start()

    def tearDown(self):
        self._env.stop()
        self._tmp.cleanup()


class SearchRankingTest(unittest.TestCase):
    def test_exact_code_first_rest_in_site_order(self):
        videos = [
            {'url': 'https://jable.tv/videos/ssis-249/', 'title': 'SSIS-249 Other'},
            {'url': 'https://jable.tv/videos/abc-111/', 'title': 'Mentions SSIS-001 somewhere'},
            {'url': 'https://jable.tv/videos/ssis-001/', 'title': 'SSIS-001 The one'},
            {'url': 'https://jable.tv/videos/ssis-252/', 'title': 'SSIS-252 Another'},
        ]
        ranked = fetchjav_api._rank_search_results(videos, 'ssis-001')
        self.assertEqual(ranked[0]['url'], 'https://jable.tv/videos/ssis-001/')
        # Non-matches keep the order the site gave them.
        self.assertEqual([v['url'] for v in ranked[1:]],
                         [videos[0]['url'], videos[1]['url'], videos[3]['url']])

    def test_empty_query_keeps_order(self):
        videos = [{'url': 'a', 'title': 'B'}, {'url': 'b', 'title': 'A'}]
        self.assertEqual(fetchjav_api._rank_search_results(videos, ''), videos)


class SearchAllTest(_TempAppData):
    def test_merges_active_sites_tags_site_and_lists_failures(self):
        def fake_fetch(site, url):
            if site == 'MissAV':
                raise fetchjav_api.ApiError(503, 'all mirrors are blocked')
            return [{'url': f'https://{site.lower()}.example/v/{site}', 'title': f'{site} video',
                     'thumbnail': '', 'duration': '', 'badges': []}]

        with patch.object(fetchjav_api, '_fetch_videos', side_effect=fake_fetch), \
                patch.object(fetchjav_api.config, 'get_inactive_sites', return_value={'TnaFlix'}):
            videos, failed = fetchjav_api._search_all('test', 1)
        sites = [v['site'] for v in videos]
        self.assertEqual(failed, ['MissAV'])
        self.assertNotIn('TnaFlix', sites)
        self.assertNotIn('MissAV', sites)
        self.assertIn('JableTV', sites)
        for v in videos:
            self.assertTrue(v['url'].endswith(v['site']))


class MoreCandidatesTest(_TempAppData):
    def test_other_sites_dropped_unless_search_all(self):
        pool = [
            {'url': 'https://jable.tv/videos/a-1/', 'title': 'A', 'site': 'JableTV'},
            {'url': 'https://missav.ai/b-2', 'title': 'B', 'site': 'MissAV'},
            {'url': 'https://jable.tv/videos/cur/', 'title': 'Current'},
        ]
        body = {'video': {'url': 'https://jable.tv/videos/cur/'}, 'site': 'JableTV', 'pool': pool}
        _v, _s, _all, cands, _add = Previews._candidates(dict(body, all_sites=False))
        self.assertEqual([c['url'] for c in cands], ['https://jable.tv/videos/a-1/'])
        _v, _s, _all, cands, _add = Previews._candidates(dict(body, all_sites=True))
        self.assertEqual(len(cands), 2)  # never the open video itself

    def test_series_sorted_by_part(self):
        video = {'url': 'https://hanime.tv/videos/hentai/show-2', 'title': 'Some Show 2'}
        pool = [
            {'url': 'https://hanime.tv/videos/hentai/show-3', 'title': 'Some Show 3', 'site': 'HanimeTV'},
            {'url': 'https://hanime.tv/videos/hentai/show-1', 'title': 'Some Show 1', 'site': 'HanimeTV'},
            {'url': 'https://hanime.tv/videos/hentai/other', 'title': 'Unrelated Title', 'site': 'HanimeTV'},
        ]
        with patch.dict(fetchjav_api.SITES, {}, clear=False), \
                patch('M3U8Sites.SiteHanimeTV._load_catalog', return_value=[]), \
                patch('M3U8Sites.SiteHanimeTV._load_duration_cache', return_value={}):
            out = Previews().series({'video': video, 'site': 'HanimeTV', 'pool': pool, 'all_sites': False})
        self.assertEqual(out['base'], 'Some Show')
        self.assertEqual([v['url'].rsplit('-', 1)[-1] for v in out['videos']], ['1', '2', '3'])
        self.assertTrue(all(v['part_label'] for v in out['videos']))


class DesktopUpdateTest(unittest.TestCase):
    ASSETS = {
        'JableTV_Modern.exe': 'https://example/old.exe',
        'FetchJAV.Desktop_0.2.0_x64-setup.exe': 'https://example/desktop-0.2.0.exe',
    }

    def test_asset_name_as_github_and_tauri_write_it(self):
        self.assertEqual(update_api.desktop_asset(self.ASSETS),
                         ('0.2.0', 'https://example/desktop-0.2.0.exe'))
        self.assertEqual(update_api.desktop_asset({'FetchJAV Desktop_1.0.1_x64-setup.exe': 'u'}),
                         ('1.0.1', 'u'))
        self.assertIsNone(update_api.desktop_asset({'JableTV_Modern.exe': 'u'}))

    def _check(self, assets, current):
        latest = {'tag': 'v0.1.12', 'version': '0.1.12', 'html_url': 'https://example/rel',
                  'notes': '\nFixes things\nmore', 'assets': assets}
        with patch.object(update_api.updater, 'check_latest', return_value=latest), \
                patch.dict(os.environ, {'FETCHJAV_DESKTOP_VERSION': current}):
            return update_api.Updates().check()

    def test_newer_desktop_installer_is_an_update(self):
        r = self._check(self.ASSETS, '0.1.0')
        self.assertEqual(r['state'], 'available')
        self.assertEqual(r['version'], '0.2.0')
        self.assertEqual(r['notes'], 'Fixes things')
        self.assertFalse(r['can_install'])  # tests run from source

    def test_classic_app_release_is_not_a_desktop_update(self):
        # The release tag (0.1.12) is newer, but it has no desktop installer.
        r = self._check({'JableTV_Modern.exe': 'u'}, '0.1.0')
        self.assertEqual(r['state'], 'uptodate')

    def test_same_version_is_up_to_date(self):
        self.assertEqual(self._check(self.ASSETS, '0.2.0')['state'], 'uptodate')

    def test_network_failure(self):
        with patch.object(update_api.updater, 'check_latest', return_value=None):
            self.assertEqual(update_api.Updates().check()['state'], 'failed')

    def test_install_needs_a_check_first(self):
        with self.assertRaises(update_api.UpdateError):
            update_api.Updates().install()


if __name__ == '__main__':
    unittest.main()
