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
import music_sources23
from test_v27 import source


class V28(unittest.TestCase):
    def post(self, path, data):
        h = object.__new__(server.Handler)
        h.path = path
        h.data = lambda: data
        result = []
        h.send = lambda obj, status=200: result.append((obj, status))
        h.do_POST()
        return result[0]

    def test_nested_youtube_labels_and_manual_display(self):
        for title, expected in [('Song ((OFFICIAL LYRIC VIDEO))', 'Song'), ('Song ( (OFFICIAL LYRIC VIDEO) )', 'Song'), ('Song (Live Official Music Video)', 'Song (Live)'), ('Song [Official Music Video 4K]', 'Song'), ('Song (Remix) ((Lyrics))', 'Song (Remix)'), ('Song (Live at Wembley Official Music Video)', 'Song (Live at Wembley)')]:
            self.assertEqual(ml.clean_title(title), expected)
        track = {'title': 'Artist - Song (Live) ((OFFICIAL LYRIC VIDEO))',
                 'artist': 'Artist - Topic', 'youtube_id': 'abcdefghijk', 'manual_metadata': True}
        self.assertEqual(ml.display_track(track)['title'], 'Song (Live)')
        self.assertIn('LYRIC VIDEO', track['title'])
        self.assertFalse(ml.clean_track(track))

    def test_recording_identity_uses_credit_and_version(self):
        song = {'title': 'Song ((OFFICIAL LYRIC VIDEO))', 'artist': 'Artist',
                'youtube_id': 'abcdefghijk'}
        rec = lambda id, artist, dis='': {
            'id': id, 'title': 'Song', 'artist-credit': [{'name': artist}], 'length': 123000, 'disambiguation': dis}
        matches = ml.recording_candidates(
            song, [rec('correct', 'Artist'), rec('wrong', 'Other'), rec('live', 'Artist', 'live')])
        self.assertEqual([r['id'] for r in matches], ['correct'])
        self.assertEqual(matches[0]['duration'], 123)
        live = ml.recording_candidates({**song, 'title': 'Song (Live)'},
                                       [rec('live', 'Artist', 'live')])
        self.assertEqual(live[0]['title'], 'Song (Live)')
        t = {'title': 'Old', 'artist': 'Artist', 'youtube_id': 'abcdefghijk'}
        ml.clean_track(
            t, {'title': 'Song (Live) [Official Music Video]', 'track': 'Song', 'artist': 'Artist'})
        self.assertEqual(t['title'], 'Song (Live)')

    def test_artist_credit_without_video_id(self):
        item = music_sources23.normalize(
            {'title': 'The song title', 'artists': [{'name': 'Real Artist'}]})
        self.assertEqual((item['type'], item['artist_name']), ('song', 'Real Artist'))
        item = music_sources23.normalize(
            {'title': 'Real Artist', 'artist': 'Other subtitle', 'browseId': 'UCabc', 'resultType': 'artist'})
        self.assertEqual(item['artist_name'], 'Real Artist')

    def test_theme_persists_to_database(self):
        with tempfile.TemporaryDirectory() as d:
            state = {'tracks': [], 'albums': []}
            with patch.multiple(server, STATE=state, DB=Path(d) / 'library.json'):
                data, status = self.post('/api/preferences/theme', {'theme': 'ocean'})
                self.assertEqual(status, 200)
                self.assertEqual(json.loads(server.DB.read_text())['preferences']['theme'], 'ocean')
                self.assertEqual(self.post('/api/preferences/theme', {'theme': 'invalid'})[1], 400)

    def test_scan_local_first_and_service_failure(self):
        with tempfile.TemporaryDirectory() as d:
            src = source(Path(d) / 'a.wav')
            state = {'albums': [{'id': 'm', 'tracks': ['t', 'u']}], 'tracks': [{'id': 't', 'title': 'Song', 'artist': 'Artist', 'file': str(
                src), 'duration': 7}, {'id': 'u', 'title': 'Missing', 'artist': 'Artist'}], 'artist_library': []}
            jobs = {'scan': {}}

            def provider(*args, **kw):
                self.assertEqual(len(jobs['scan']['audit']), 2)
                self.assertEqual(jobs['scan']['audit'][0]['actual'], 7)
                raise OSError('Offline')
            with patch.multiple(server, STATE=state, JOBS=jobs), patch.object(server.artist_discovery, 'get', side_effect=provider):
                server.scan_mix27('scan', 'm', True)
            self.assertEqual(jobs['scan']['status'], 'done')
            self.assertEqual(len(jobs['scan']['audit']), 2)
            self.assertEqual(jobs['scan']['audit'][0]['status'], 'unknown')
            self.assertEqual(jobs['scan']['audit'][1]['status'], 'unavailable')

    def test_approve_candidate_and_preflight_never_auto_imports(self):
        with tempfile.TemporaryDirectory() as d:
            state = {'albums': [{'id': 'm', 'tracks': ['t']}], 'tracks': [
                {'id': 't', 'title': 'Song', 'artist': 'Artist', 'youtube_id': 'abcdefghijk'}]}
            job = {'mix_id': 'm', 'audit': [{'id': 't', 'candidates': [
                {'id': 'r', 'title': 'Song', 'artist': 'Artist', 'duration': 120}]}]}
            with patch.multiple(server, STATE=state, DATA=Path(d), DB=Path(d) / 'library.json', JOBS={'scan': job}), patch.object(server, 'launch', return_value='queued') as launch:
                self.assertEqual(self.post('/api/mix/confirm-metadata',
                                 {'job': 'scan', 'track': 't', 'recording_id': 'unknown'})[1], 400)
                self.assertEqual(self.post('/api/mix/confirm-metadata',
                                 {'job': 'scan', 'track': 't', 'recording_id': 'r'})[1], 200)
                self.assertEqual(state['tracks'][0]['recording_id'], 'r')
                self.assertEqual(state['tracks'][0]['reference_duration'], 120)
                self.assertEqual(self.post('/api/burn/preflight',
                                 {'album': 'm', 'device_id': 'drive', 'auto_import': True})[1], 200)
                self.assertIs(launch.call_args.args[3], False)
