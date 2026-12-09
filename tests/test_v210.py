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
import mastering210 as qc
import normalize29


def tone(path, seconds=5, amplitude=3000):
    path.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(path), 'wb') as w:
        w.setparams((2, 2, 44100, 0, 'NONE', ''))
        s = array.array('h', [round(amplitude * math.sin(i * 2 * math.pi * 440 / 44100))
                        for i in range(44100) for _ in range(2)])
        w.writeframes(s.tobytes() * seconds)
    return path


class V210(unittest.TestCase):
    def post(self, path, data):
        h = object.__new__(server.Handler)
        h.path = path
        h.data = lambda: data
        r = []
        h.send = lambda o, status=200: r.append((o, status))
        h.do_POST()
        return r[0]

    def test_persistent_review_and_stale(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            p = tone(root / 'song.wav')
            t = {'id': 't', 'title': 'Song', 'artist': 'Band',
                 'file': str(p), 'reference_duration': 15}
            m = {'id': 'm', 'tracks': ['t']}
            state = {'tracks': [t], 'albums': [m]}
            jobs = {'scan': {}, 'norm': {}}
            with patch.multiple(server, DATA=root, DB=root / 'library.json', STATE=state, JOBS=jobs):
                self.assertEqual(qc.readiness(root, m, [t])['scan'], 'not_scanned')
                server.scan_mix27('scan', 'm', False)
                self.assertEqual(jobs['scan']['status'], 'done')
                self.assertEqual(qc.readiness(root, m, [t])['scan'], 'review')
                self.assertEqual(self.post('/api/mix/accept-duration',
                                 {'album': 'm', 'track': 't', 'confirm': True})[1], 200)
                self.assertEqual(qc.readiness(root, m, [t])['scan'], 'complete')
                self.assertFalse(qc.readiness(root, m, [t])['ready'])
                server.analyze_normalization29('norm', 'm')
                self.assertEqual(jobs['norm']['status'], 'done', jobs['norm'].get('message'))
                self.assertEqual(self.post('/api/mix/normalize-apply',
                                 {'album': 'm', 'job': 'norm'})[1], 200)
                saved = json.loads(server.DB.read_text())
                self.assertTrue(qc.readiness(root, saved['albums'][0], saved['tracks'])['ready'])
                m['audio_edits'] = {'t': [[0, 4]]}
                self.assertFalse(qc.readiness(root, m, [t])['ready'])
                self.assertTrue(qc.readiness(root, m, [t])['stale'])

    def test_commit_managed_master_and_invalidate_shared_mix(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            online = root / 'Online Music Library'
            p = tone(online / 'a.wav')
            t = {'id': 't', 'file': str(p), 'source_path': str(
                p), 'title': 'Song', 'artist': 'Band', 'duration': 5, 'reference_duration': 4}
            m = {'id': 'm', 'tracks': ['t'], 'audio_edits': {'t': [[0, 4]]}}
            other = {'id': 'other', 'tracks': ['t']}
            state = {'tracks': [t], 'albums': [m, other]}
            jobs = {'scan': {}, 'norm': {}, 'commit': {}}
            with patch.multiple(server, DATA=root, ONLINE=online, DB=root / 'library.json', STATE=state, JOBS=jobs, PREPARED_BURNS={}):
                server.scan_mix27('scan', 'm', False)
                server.analyze_normalization29('norm', 'm')
                self.assertEqual(self.post('/api/mix/normalize-apply',
                                 {'album': 'm', 'job': 'norm'})[1], 200)
                old = p.read_bytes()
                other['audio_qc210'] = {'signature': qc.snapshot(root, other, [t]), 'rows': [
                    {'id': 't', 'status': 'ok'}]}
                server.commit_masters210('commit', 'm')
                self.assertEqual(jobs['commit']['status'], 'done', jobs['commit'].get('message'))
                self.assertNotEqual(old, p.read_bytes())
                self.assertEqual(server.wavlen(p), 4)
                self.assertEqual(list(online.glob('*.wav')), [p])
                self.assertEqual(m['audio_edits'], {})
                self.assertEqual(m['audio_normalization']['gains']['t'], 0)
                self.assertTrue(qc.readiness(root, m, [t])['ready'])
                self.assertNotIn('audio_qc210', other)

    def test_external_audio_protected(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            p = tone(root / 'external.wav')
            t = {'id': 't', 'file': str(p), 'title': 'Song'}
            m = {'id': 'm', 'tracks': ['t'], 'audio_edits': {'t': [[0, 4]]}}
            jobs = {'commit': {}}
            old = p.read_bytes()
            with patch.multiple(server, DATA=root, ONLINE=root / 'Online Music Library', STATE={'tracks': [t], 'albums': [m]}, JOBS=jobs):
                server.commit_masters210('commit', 'm')
                self.assertEqual(jobs['commit']['status'], 'error')
                self.assertEqual(old, p.read_bytes())

    def test_direct_wav_and_stale_preflight(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            p = tone(root / 'song.wav')
            t = {'id': 't', 'file': str(p), 'duration': 5}
            m = {'id': 'm', 'tracks': ['t']}
            jobs = {'pre': {}, 'burn': {}}
            state = {'tracks': [t], 'albums': [m]}
            with patch.multiple(server, DATA=root, DB=root / 'library.json', STATE=state, JOBS=jobs, PREPARED_BURNS={}), patch.object(server.native_burner, 'capacity', return_value={'available_sectors': 5000, 'existing_tracks': 0}), patch.object(server.native_burner, 'burn') as burn, patch.object(server, 'convert') as convert:
                server.do_preflight('pre', 'm', 'drive')
                self.assertEqual(jobs['pre']['status'], 'ready', jobs['pre'].get('message'))
                self.assertEqual(server.PREPARED_BURNS['pre']['wavs'], [p])
                convert.assert_not_called()
                tone(p, 6)
                server.do_prepared_burn('burn', 'pre', 'm', 'drive')
                burn.assert_not_called()
                self.assertEqual(jobs['burn']['status'], 'error')

    def test_preferences(self):
        with tempfile.TemporaryDirectory() as d, patch.multiple(server, STATE={}, DB=Path(d) / 'library.json'):
            self.assertEqual(self.post('/api/preferences/album-size', {'size': 210})[1], 200)
            self.assertEqual(self.post('/api/preferences/startup', {'enabled': False})[1], 200)
            self.assertEqual(server.STATE['preferences'], {
                             'album_size': 210, 'startup_tribute': False})
            self.assertEqual(self.post('/api/preferences/album-size', {'size': 500})[1], 400)
