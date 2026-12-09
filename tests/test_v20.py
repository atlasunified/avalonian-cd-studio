"""v2 migrations, discovery source contracts, non-destructive album operations."""
import sys
import unittest
import json
import copy
import tempfile
from pathlib import Path
from unittest.mock import patch
from isolated_studio import APP_PATH
sys.path.insert(0, str(APP_PATH))
import server
import discovery_feeds


class UpgradeTests(unittest.TestCase):
    def fake_state(self):
        base = str(server.ONLINE.resolve())
        return {'tracks': [{'id': 'old', 'file': base + '/Artist/Album/Track.wav', 'source_path': base + '/Artist/Album/Track.wav', 'title': 'Song', 'artist': 'Artist'},
                           {'id': 'copy', 'file': base + '/Artist/Album/Track.wav', 'source_path': base + '/Artist/Album/Track.wav', 'title': 'Song', 'artist': 'Artist'}],
                'albums': [{'id': 'a', 'tracks': ['old', 'copy'], 'title': 'Test', 'number': '01'}],
                'current': 'a', 'youtube_ids': {}, 'artist_library': [],
                'library_sources': [base, base, base + '/Artist', str(server.DATA / 'Backups' / 'v19' / 'Data' / 'Online Music Library'),
                                    str(server.DATA / 'YouTube Downloads'), 'C:/My Library', 'C:/My Library']}

    def test_idempotent_backup_restore(self):
        one = server.migrate(self.fake_state())
        self.assertEqual(one['library_sources'].count(str(server.ONLINE.resolve())), 1)
        self.assertEqual(one['library_sources'].count('C:/My Library'), 1)
        self.assertEqual(len(one['tracks']), 1)
        self.assertEqual(one['albums'][0]['tracks'], ['old'])
        two = server.migrate(copy.deepcopy(one))
        self.assertEqual(two['library_sources'], one['library_sources'])
        self.assertEqual(two['tracks'], one['tracks'])
        self.assertEqual(two['albums'], one['albums'])

    def test_distinct_versions_not_collapsed(self):
        data = self.fake_state()
        data['tracks'][1]['source_path'] = str(server.ONLINE / 'Artist' / 'Live' / 'Track.wav')
        data['tracks'][1]['file'] = data['tracks'][1]['source_path']
        result = server.migrate(data)
        self.assertEqual(len(result['tracks']), 2)

    def test_safe_deletion_outside_owned_library(self):
        with tempfile.TemporaryDirectory() as d:
            audio = Path(d) / 'album.flac'
            audio.write_bytes(b'do-not-delete')
            state = {'tracks': [{'id': 'my', 'source_path': str(audio)}], 'albums': [
            ], 'artist_library': []}
            with self.assertRaises(ValueError):
                server.remove_online_track(state, 'my', True)
            self.assertEqual(audio.read_bytes(), b'do-not-delete')


class DiscoveryTests(unittest.TestCase):
    def test_chart_source_attribution(self):
        fake = {'feed': {'results': [{'id': '12', 'name': 'Title', 'artistName': 'Performer',
                                      'artworkUrl100': 'https://example.org/art', 'url': 'https://example.org/tune', 'genres': [{'name': 'Rock'}]}]}}
        with patch.object(discovery_feeds, '_fetch', return_value=fake):
            x = discovery_feeds.chart('co', kind='songs', count=25)
        self.assertEqual(x['source'], 'Apple Music promotional RSS')
        self.assertEqual(x['items'][0]['rank'], 1)
        self.assertEqual(x['country'], 'CO')
        self.assertTrue(x['reporting_date'])

    def test_recent_release_source(self):
        fake = {'release-groups': [{'id': 'abc', 'title': 'Album', 'first-release-date': '2026-12-01',
                                    'primary-type': 'Album', 'artist-credit': [{'name': 'Singer'}]}]}
        with patch('artist_discovery.get', return_value=fake):
            result = discovery_feeds.recent_releases('30')
        self.assertEqual(result['items'][0]['artist'], 'Singer')
        self.assertEqual(result['source'], 'MusicBrainz release groups')

    def test_artist_search_no_download(self):
        with patch('artist_discovery.get', return_value={'artists': [{'id': 'a', 'name': 'Someone'}]}):
            result = discovery_feeds.artist_search('someone')
        self.assertEqual(result['artists'][0]['name'], 'Someone')


if __name__ == '__main__':
    unittest.main()
