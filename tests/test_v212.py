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
from test_v210 import tone


class Mastering212(unittest.TestCase):
    def post(self, path, data):
        h = object.__new__(server.Handler)
        h.path = path
        h.data = lambda: data
        out = []
        h.send = lambda o, status=200: out.append((o, status))
        h.do_POST()
        return out[0]

    def test_scan_updates_duration_bulk_pass_rescan_and_commit(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            online = root / 'Online Music Library'
            pa = tone(online / 'a.wav', 6, 2000)
            pb = tone(online / 'b.wav', 5, 16000)
            tracks = [{'id': 'a', 'title': 'A (Live)', 'artist': 'Band', 'file': str(pa), 'source_path': str(pa), 'duration': 0, 'reference_duration': 20}, {
                'id': 'b', 'title': 'B', 'artist': 'Band', 'file': str(pb), 'source_path': str(pb), 'duration': 0}]
            m = {'id': 'm', 'tracks': ['a', 'b']}
            jobs = {k: {} for k in ['scan', 'rescan', 'norm', 'commit']}
            state = {'tracks': tracks, 'albums': [m]}
            with patch.multiple(server, DATA=root, ONLINE=online, DB=root / 'library.json', STATE=state, JOBS=jobs, PREPARED_BURNS={}):
                server.scan_mix27('scan', 'm', False)
                self.assertEqual(jobs['scan']['status'], 'done')
                self.assertEqual([t['duration'] for t in tracks], [6, 5])
                self.assertEqual(qc.readiness(root, m, tracks)['pending'], 2)
                # Invalid selection cannot partially approve other rows.
                self.assertEqual(self.post('/api/mix/accept-duration',
                                 {'album': 'm', 'tracks': ['a', 'missing'], 'confirm': True})[1], 400)
                self.assertEqual(qc.readiness(root, m, tracks)['pending'], 2)
                self.assertEqual(self.post('/api/mix/accept-duration',
                                 {'album': 'm', 'tracks': ['a', 'b'], 'confirm': True})[1], 200)
                server.scan_mix27('rescan', 'm', False)
                self.assertTrue(all(r['status'] == 'accepted' for r in jobs['rescan']['audit']))
                self.assertEqual(
                    self.post('/api/mix/trim', {'album': 'm', 'track': 'a', 'ranges': [[1, 5]]})[1], 200)
                self.assertEqual(qc.readiness(root, m, tracks)['pending'], 1)
                self.assertEqual(m['audio_qc210']['rows'][0]['effective'], 4)
                self.assertEqual(self.post('/api/mix/accept-duration',
                                 {'album': 'm', 'tracks': ['a'], 'confirm': True})[1], 200)
                server.analyze_normalization29('norm', 'm')
                self.assertEqual(jobs['norm']['status'], 'done', jobs['norm'])
                self.assertEqual(self.post('/api/mix/normalize-apply',
                                 {'album': 'm', 'job': 'norm'})[1], 200)
                before = [p.read_bytes() for p in [pa, pb]]
                server.commit_masters210('commit', 'm')
                self.assertEqual(jobs['commit']['status'], 'done', jobs['commit'])
                self.assertEqual([server.wavlen(p) for p in [pa, pb]], [4, 5])
                self.assertNotEqual(pa.read_bytes(), before[0])
                self.assertNotEqual(pb.read_bytes(), before[1])
                self.assertEqual(set(online.glob('*.wav')), {pa, pb})
                self.assertTrue(qc.readiness(root, m, tracks)['ready'])
                levels = [normalize29.measure(p, server.which_ffmpeg())['lufs'] for p in [pa, pb]]
                self.assertLess(abs(levels[0] - levels[1]), .2)

    def test_mixed_external_and_managed_commit(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            online = root / 'Online Music Library'
            p = tone(online / 'managed.wav', 5, 2000)
            e = tone(root / 'external.wav', 5, 15000)
            tracks = [{'id': 'm', 'title': 'Managed', 'artist': 'Band', 'file': str(p), 'duration': 5}, {
                'id': 'e', 'title': 'External', 'artist': 'Band', 'file': str(e), 'duration': 5}]
            mix = {'id': 'mix', 'tracks': ['m', 'e'], 'audio_edits': {'m': [[0, 4]], 'e': [[0, 4]]}}
            state = {'tracks': tracks, 'albums': [mix]}
            jobs = {k: {} for k in ['norm', 'scan', 'commit']}
            before = e.read_bytes()
            with patch.multiple(server, DATA=root, ONLINE=online, DB=root / 'library.json', STATE=state, JOBS=jobs, PREPARED_BURNS={}):
                server.scan_mix27('scan', 'mix', False)
                self.post('/api/mix/accept-duration',
                          {'album': 'mix', 'tracks': ['m', 'e'], 'confirm': True})
                server.analyze_normalization29('norm', 'mix')
                self.assertEqual(self.post('/api/mix/normalize-apply',
                                 {'album': 'mix', 'job': 'norm'})[1], 200)
                server.commit_masters210('commit', 'mix')
                self.assertEqual(jobs['commit']['status'], 'done', jobs['commit'])
                self.assertEqual(e.read_bytes(), before)
                self.assertEqual(server.wavlen(p), 4)
                self.assertIn('e', mix['audio_edits'])
                self.assertNotIn('m', mix['audio_edits'])
                self.assertTrue(qc.readiness(root, mix, tracks)['ready'])
