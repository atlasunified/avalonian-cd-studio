import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from isolated_studio import APP_PATH
sys.path.insert(0, str(APP_PATH))
import server
import mix_library25 as ml


class TestMix25(unittest.TestCase):
    def post(self, path, data):
        h = object.__new__(server.Handler)
        h.path = path
        h.data = lambda: data
        result = []
        h.send = lambda obj, status=200: result.append((obj, status))
        h.do_POST()
        return result[0]

    def test_cleanup(self):
        for a, b in [('Song (LYRIC VIDEO)', 'Song'), ('Song [Official Music Video] [HD]', 'Song'), ('Song (Live) - Official Audio', 'Song (Live)'), ('Song (Remix) (Lyrics)', 'Song (Remix)'), ('Song (Acoustic)', 'Song (Acoustic)')]:
            self.assertEqual(ml.clean_title(a), b)
        t = {'id': 't', 'title': 'Artist - Song (LYRIC VIDEO)',
             'artist': 'Artist - Topic', 'youtube_id': 'a1234567890'}
        self.assertTrue(ml.clean_track(t))
        self.assertEqual((t['title'], t['artist']), ('Song', 'Artist'))
        self.assertIn('LYRIC VIDEO', t['original_video_title'])
        self.assertFalse(ml.clean_track(t))

    def test_structured_metadata(self):
        t = {'id': 't', 'title': 'Untitled', 'artist': 'Uploader', 'origin': 'YouTube discovery'}
        ml.clean_track(t, {'track': 'Actual Title', 'artist': 'Actual Artist',
                       'title': 'Different Video (Lyrics)'})
        self.assertEqual((t['title'], t['artist']), ('Actual Title', 'Actual Artist'))

    def test_verified_and_manual_protected(self):
        for flag in ('manual_metadata', 'recording_id', 'artist_album_id', 'verified_metadata'):
            t = {'title': 'Keep (Lyrics)', 'artist': 'A', 'youtube_id': 'x', flag: True}
            self.assertFalse(ml.clean_track(t))
            self.assertEqual(t['title'], 'Keep (Lyrics)')

    def test_explicit_verified_link(self):
        t = {'id': 't', 'title': 'Wrong Name (Lyrics)', 'artist': 'Uploader', 'youtube_id': 'vid'}
        a = [{'name': 'Correct Artist', 'albums': [{'title': 'Correct Album', 'tracks': [
            {'youtube_id': 'vid', 'video_match_verified': True, 'recording_id': 'real-id', 'title': 'Correct Song'}]}]}]
        ml.clean_track(t, artists=a)
        self.assertEqual(t['recording_id'], 'real-id')
        self.assertEqual(t['title'], 'Correct Song')

    def test_shuffle_save_and_shared_audio(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / 'song.wav'
            p.write_bytes(b'original')
            state = {'albums': [{'id': 'a', 'tracks': ['t', 'u', 'v']}, {'id': 'b', 'tracks': ['t']}], 'tracks': [
                {'id': 't', 'file': str(p), 'youtube_id': 'vid', 'title': 'Song (Lyrics)', 'artist': 'A'}, {'id': 'u'}, {'id': 'v'}]}
            with patch.multiple(server, STATE=state, DB=Path(d) / 'library.json'):
                obj, status = self.post('/api/albums/shuffle', {'album': 'a'})
                self.assertEqual(status, 200)
                self.assertEqual(set(obj['tracks']), {'t', 'u', 'v'})
                self.assertNotEqual(obj['tracks'], ['t', 'u', 'v'])
                self.post('/api/albums/save', {'id': 'a'})
                saved = json.loads(server.DB.read_text())
                self.assertEqual(saved['albums'][1]['tracks'], ['t'])
                self.assertEqual(saved['tracks'][0]['title'], 'Song')
                self.assertEqual(saved['tracks'][0]['file'], str(p))
                self.assertEqual(p.read_bytes(), b'original')
                self.assertEqual(len(list(Path(d).glob('*.wav'))), 1)
                obj, status = self.post('/api/albums/export', {'id': 'a'})
                self.assertEqual(status, 410)

    def test_existing_audio_reused(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / 'song.wav'
            p.write_bytes(b'original')
            state = {'tracks': [{'id': 't', 'file': str(p)}]}
            jobs = {'j': {}}
            with patch.multiple(server, STATE=state, JOBS=jobs), patch.object(server, 'convert') as conv:
                server.do_fetch('j', 't')
                conv.assert_not_called()
                self.assertEqual(jobs['j']['status'], 'done')

    def test_bulk_existing_reference(self):
        state = {'tracks': [{'id': 't', 'youtube_id': 'a1234567890', 'title': 'Song (Lyrics)', 'artist': 'A'}], 'albums': [
            {'id': 'a', 'tracks': []}], 'youtube_ids': {}}
        with patch.multiple(server, STATE=state), patch.object(server, 'save'), patch.object(server, 'launch') as launch:
            data, status = self.post(
                '/api/bulk', {'urls': 'https://www.youtube.com/watch?v=a1234567890', 'addToAlbum': 'a'})
            self.assertEqual(status, 200)
            self.assertEqual(state['albums'][0]['tracks'], ['t'])
            self.assertEqual(len(state['tracks']), 1)
            launch.assert_not_called()
