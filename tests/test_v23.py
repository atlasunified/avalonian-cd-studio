"""Discovery adapters use mocked network responses; no live charts or burner claims."""
import unittest
import tempfile
import sys
from pathlib import Path
from unittest.mock import patch, MagicMock
APP = Path(__file__).resolve().parents[1] / 'app'
from isolated_studio import APP_PATH
sys.path.insert(0, str(APP_PATH))
import music_sources23 as sources
import discovery_feeds
import artwork23
import server


class V23(unittest.TestCase):
    def test_youtube_global_and_playlist_metadata(self):
        y = MagicMock()
        y.get_charts.return_value = {'countries': {}, 'videos': [{'title': 'Top videos', 'playlistId': 'PL_123456789', 'thumbnails': [
        ]}], 'artists': [{'title': 'Artist', 'browseId': 'UCfoo', 'rank': None}]}
        with tempfile.TemporaryDirectory() as p, patch.object(sources, 'CACHE', Path(p)), patch.object(sources, 'yt', return_value=y):
            d = sources.youtube_charts('worldwide')
            y.get_charts.assert_called_once_with('ZZ')
            self.assertEqual(d['sections'][0]['items'][0]['playlist_id'], 'PL_123456789')
            self.assertIsNone(d['sections'][1]['items'][0]['rank'])
            y.get_playlist.return_value = {'title': 'Test playlist', 'tracks': [
                {'title': 'Song', 'artists': [{'name': 'Artist'}], 'videoId': 'a1234567890', 'duration': '3:45'}]}
            d = sources.playlist('PL_123456789')
            self.assertEqual(d['items'][0]['duration'], 225)
            self.assertEqual(d['items'][0]['url'], 'https://www.youtube.com/watch?v=a1234567890')
            y.get_playlist.assert_called_once_with('PL_123456789', limit=100)

    def test_home_and_playlist_search(self):
        y = MagicMock()
        y.get_home.return_value = [{'title': 'Featured playlists', 'contents': [
            {'title': 'Playlist', 'playlistId': 'PL_123456789'}]}]
        y.search.return_value = [{'title': 'Playlist', 'browseId': 'VLPL_123456789'}]
        with tempfile.TemporaryDirectory() as p, patch.object(sources, 'CACHE', Path(p)), patch.object(sources, 'yt', return_value=y):
            self.assertEqual(sources.youtube_home()['sections'][0]['items'][0]['type'], 'playlist')
            self.assertEqual(sources.youtube_search('rock', 'playlists')
                             ['items'][0]['playlist_id'], 'PL_123456789')

    def test_source_cache_offline_and_no_fake_rank(self):
        with tempfile.TemporaryDirectory() as p, patch.object(sources, 'CACHE', Path(p)):
            a = sources.cached('x', lambda: {'items': [{'title': 'A', 'rank': None}]}, ttl=0)
            def fail(): raise RuntimeError('Offline')
            b = sources.cached('x', fail, ttl=0)
            self.assertTrue(b['cached'])
            self.assertIsNone(b['items'][0]['rank'])
            self.assertEqual(a['reporting_date'], b['reporting_date'])

    def test_chart_directory_provenance(self):
        d = sources.directory('co')
        self.assertIn('regional-co', d['spotify'][0]['url'])
        self.assertIn('billboard.com/charts/', d['billboard'][0]['url'])
        self.assertTrue(all('rank' not in x for x in d['samsung']))

    def test_apple_malformed_rows_and_market(self):
        data = {'feed': {'results': [None, {'name': 'A', 'artistName': 'B', 'genres': None}, {
            'name': 'C', 'genres': ['bad', {'name': 'Rock'}]}]}}
        with patch.object(discovery_feeds, '_fetch', return_value=data):
            d = discovery_feeds.chart('kr', 'songs', 10)
            self.assertEqual(d['country'], 'KR')
            self.assertEqual([x['rank'] for x in d['items']], [2, 3])
            self.assertEqual(d['items'][1]['genre'], 'Rock')
        with self.assertRaises(ValueError):
            discovery_feeds.chart('worldwide')

    def test_cover_proxy_host_validation(self):
        self.assertTrue(artwork23.valid('https://is1-ssl.mzstatic.com/image.jpg'))
        self.assertTrue(artwork23.valid('https://i.ytimg.com/vi/x.jpg'))
        for bad in ['http://127.0.0.1', 'https://mzstatic.com.evil.test/x', 'https://mzstatic.com@127.0.0.1/x', 'https://mzstatic.com:8123/x']:
            self.assertFalse(artwork23.valid(bad))

    def test_cover_before_import_with_mock_http(self):
        group = '22222222-2222-2222-2222-222222222222'
        raw = b'\xff\xd8\xff' + b'x' * 1200
        mock = MagicMock()
        mock.__enter__.return_value.headers = {
            'Content-Type': 'image/jpeg', 'Content-Length': str(len(raw))}
        mock.__enter__.return_value.read.return_value = raw
        with tempfile.TemporaryDirectory() as p, patch.object(server, 'COVERS', Path(p)), patch.object(server, 'STATE', {'artist_library': []}), patch('urllib.request.urlopen', return_value=mock) as req:
            out = server.artist_cover_path(group)
            self.assertEqual(out.read_bytes(), raw)
            self.assertEqual(server.artist_cover_path(group), out)
            req.assert_called_once()


if __name__ == '__main__':
    unittest.main()
