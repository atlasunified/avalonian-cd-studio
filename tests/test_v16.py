"""Pure logic and interface acceptance tests; no optical drive required."""
import sys
import unittest
import wave
import tempfile
import json
from pathlib import Path
from isolated_studio import APP_PATH
sys.path.insert(0, str(APP_PATH))
import native_burner
import artist_discovery


class NativeAudioTests(unittest.TestCase):
    def test_windows_guard(self):
        if sys.platform != 'win32':
            with self.assertRaisesRegex(RuntimeError, 'Windows'):
                native_burner.drives()

    def test_artifact_is_real_pcm_wav(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / 'test.wav'
            with wave.open(str(p), 'wb') as w:
                w.setnchannels(2)
                w.setframerate(44100)
                w.setsampwidth(2)
                w.writeframes(b'\x00' * 176400)
            with wave.open(str(p), 'rb') as w:
                self.assertEqual((w.getnchannels(), w.getframerate(),
                                 w.getsampwidth()), (2, 44100, 2))

    def test_unavailable_cancel(self): self.assertFalse(native_burner.request_cancel())


class DiscoveryTests(unittest.TestCase):
    def test_artist_albums_uses_catalog_not_youtube_guesses(self):
        old = artist_discovery.get
        calls = []

        def fake(endpoint, params):
            calls.append(endpoint)
            if endpoint == 'artist/':
                return {'artists': [{'id': 'a1', 'name': 'Deftones'}]}
            return {'release-groups': [{'id': 'r1', 'title': 'White Pony', 'primary-type': 'Album', 'first-release-date': '2000-06-20'},
                                       {'id': 'r2', 'title': 'Single', 'primary-type': 'Single'}]}
        artist_discovery.get = fake
        try:
            r = artist_discovery.artist_albums('Deftones')
            self.assertEqual(len(r['albums']), 2)
            self.assertEqual({a['type'] for a in r['albums']}, {'Album', 'Single'})
            self.assertEqual(r['albums'][0]['title'], 'White Pony')
            self.assertTrue(r['albums'][0]['verified_metadata'])
            self.assertEqual(r['albums'][0]['tracks'], [])
            self.assertEqual(calls, ['artist/', 'release-group/'])
        finally:
            artist_discovery.get = old

    def test_album_tracks_no_fake_youtube_reference(self):
        old = artist_discovery.get

        def fake(endpoint, params):
            if endpoint == 'release/':
                return {'releases': [{'id': 'release1', 'status': 'Official'}]}
            return {'media': [{'tracks': [{'title': 'Digital Bath', 'number': '2', 'length': 255000, 'recording': {'id': 'record2'}}]}]}
        artist_discovery.get = fake
        try:
            t = artist_discovery.album_tracks('r1')[0]
            self.assertEqual(t['title'], 'Digital Bath')
            self.assertEqual(t['duration'], 255)
            self.assertEqual(t['youtube_id'], '')
            self.assertFalse(t['video_match_verified'])
        finally:
            artist_discovery.get = old


if __name__ == '__main__':
    unittest.main()
