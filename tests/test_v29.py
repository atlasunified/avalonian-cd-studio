import json
import math
import array
import wave
import tempfile
import unittest
import sys
from pathlib import Path
from unittest.mock import patch
from isolated_studio import APP_PATH
sys.path.insert(0, str(APP_PATH))
import server
import normalize29 as norm
import music_sources23
import native_burner as nb


def tone(path, amplitude):
    with wave.open(str(path), 'wb') as w:
        w.setparams((2, 2, 44100, 0, 'NONE', ''))
        samples = array.array('h', [round(amplitude * math.sin(i * 2 * math.pi * 440 / 44100))
                              for i in range(44100) for _ in range(2)])
        w.writeframes(samples.tobytes() * 4)
    return path


class V29(unittest.TestCase):
    def post(self, path, data):
        h = object.__new__(server.Handler)
        h.path = path
        h.data = lambda: data
        result = []
        h.send = lambda obj, status=200: result.append((obj, status))
        h.do_POST()
        return result[0]

    def test_normalization_real_pcm_and_preflight(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            a = tone(root / 'quiet.wav', 1500)
            b = tone(root / 'loud.wav', 22000)
            before = [p.read_bytes() for p in (a, b)]
            mix = {'id': 'm', 'tracks': ['a', 'b'], 'audio_edits': {'a': [[0.5, 3.5]]}}
            tracks = [{'id': i, 'title': i, 'artist': 'Band', 'file': str(
                p), 'duration': 4} for i, p in zip(('a', 'b'), (a, b))]
            state = {'albums': [mix], 'tracks': tracks}
            jobs = {'analysis': {}, 'pre': {}, 'changed': {}, 'burn': {}}
            with patch.multiple(server, STATE=state, DATA=root, DB=root / 'library.json', JOBS=jobs, PREPARED_BURNS={}), patch.object(nb, 'capacity', return_value={'available_sectors': 5000, 'existing_tracks': 0}), patch.object(nb, 'burn') as burn:
                server.analyze_normalization29('analysis', 'm')
                j = jobs['analysis']
                self.assertEqual(j['status'], 'done', j.get('message'))
                r = j['normalization_rows']
                self.assertGreater(r[0]['gain_db'], 0)
                self.assertLess(r[1]['gain_db'], 0)
                self.assertEqual(self.post('/api/mix/normalize-apply',
                                 {'album': 'm', 'job': 'analysis'})[1], 200)
                self.assertIn('audio_normalization', json.loads(server.DB.read_text())['albums'][0])
                server.do_preflight('pre', 'm', 'drive')
                self.assertEqual(jobs['pre']['status'], 'ready', jobs['pre'].get('message'))
                staged = server.PREPARED_BURNS['pre']['wavs']
                self.assertEqual([server.wavlen(p) for p in staged], [3, 4])
                after = [norm.measure(p, server.which_ffmpeg()) for p in staged]
                self.assertLess(abs(after[0]['lufs'] - after[1]['lufs']), .15)
                self.assertTrue(all(x['peak'] <= -1.4 for x in after))
                self.assertEqual([p.read_bytes() for p in (a, b)], before)
                mix['audio_edits']['a'] = [[1, 3.5]]
                server.do_preflight('changed', 'm', 'drive')
                self.assertEqual(jobs['changed']['status'], 'error')
                self.assertIn('normalization', jobs['changed']['message'])
                server.do_prepared_burn('burn', 'pre', 'm', 'drive')
                burn.assert_not_called()
                self.assertEqual(jobs['burn']['status'], 'error')
                self.assertEqual(self.post('/api/mix/normalize-reset', {'album': 'm'})[1], 200)
                self.assertNotIn('audio_normalization', mix)

    def test_common_peak_safe_target(self):
        target, rows = norm.plan([{'lufs': -27, 'peak': -2}, {'lufs': -10, 'peak': -0.1}])
        self.assertEqual(target, -26.5)
        self.assertTrue(all(r['peak'] + r['gain_db'] <= norm.PEAK + .001 for r in rows))
        self.assertEqual(rows[0]['after_lufs'], rows[1]['after_lufs'])

    def test_artist_identity_never_title_for_song(self):
        for row in ({'title': 'Song Name', 'artists': [{'name': 'Real Band', 'id': 'UCabcdefghijk'}], 'browseId': 'UCabcdefghijk', 'resultType': 'song'}, {'title': 'Song Name', 'artists': [{'name': 'Real Band'}], 'browseId': 'UCabcdefghijk'}, {'title': 'Song Name', 'artist': 'Real Band', 'browseId': 'UCabcdefghijk'}, {'title': 'Song Name', 'artists': [{'name': 'Real Band'}], 'videoId': 'abcdefghijk', 'resultType': 'artist'}):
            n = music_sources23.normalize(row)
            self.assertEqual(n['type'], 'song')
            self.assertEqual(n['artist_credit'], 'Real Band')
        n = music_sources23.normalize({'title': 'Song Name', 'videoId': 'abcdefghijk'})
        self.assertEqual(n['artist_credit'], '')
        n = music_sources23.normalize(
            {'title': 'Real Band', 'browseId': 'UCabcdefghijk', 'resultType': 'artist'})
        self.assertEqual(n['artist_credit'], 'Real Band')

    def test_new_theme_values(self):
        with tempfile.TemporaryDirectory() as d, patch.multiple(server, STATE={}, DB=Path(d) / 'library.json'):
            for t in ['highcontrast', 'darkterminal']:
                self.assertEqual(self.post('/api/preferences/theme', {'theme': t})[1], 200)
                self.assertEqual(json.loads(server.DB.read_text())['preferences']['theme'], t)
