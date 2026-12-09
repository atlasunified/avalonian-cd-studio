"""v1.9 regression: artist navigation backing data and cached artwork."""
import sys
import unittest
from pathlib import Path
from unittest.mock import patch
ROOT = Path(__file__).resolve().parents[1]
from isolated_studio import APP_PATH
sys.path.insert(0, str(APP_PATH))
import server


class ArtistCoverTests(unittest.TestCase):
    def test_album_cover_cache_also_for_unimported_album(self):
        ident = '11111111-1111-1111-1111-111111111111'
        cached = server.COVERS / ('artist-' + ident + '.jpg')
        cached.write_bytes(b'\xff\xd8' + b'x' * 1100)
        item = {'id': ident, 'imported': True, 'title': 'Test Album', 'artwork': '', 'tracks': []}
        with patch.object(server, 'STATE', {'artist_library': [{'id': 'x', 'name': 'Test Artist', 'albums': [item]}]}):
            self.assertEqual(server.artist_cover_path(ident), cached)
            item['imported'] = False
            self.assertEqual(server.artist_cover_path(ident), cached)
        cached.unlink()

    def test_reject_untrusted_cover_id(self):
        self.assertIsNone(server.artist_cover_path('../../etc/passwd'))


if __name__ == '__main__':
    unittest.main()
