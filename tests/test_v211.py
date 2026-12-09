import tempfile
import unittest
import sys
from pathlib import Path
from isolated_studio import APP_PATH
sys.path.insert(0, str(APP_PATH))
import library211
import mastering210
import normalize29
from test_v210 import tone


class Publication211(unittest.TestCase):
    def test_publication_gate_and_shared_membership(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            online = root / 'Online Music Library'
            p = tone(online / 'track.wav')
            t = {'id': 't', 'file': str(p), 'source_path': str(
                p), 'artist': 'Artist', 'title': 'Track'}
            m = {'id': 'm', 'title': 'Series', 'number': '05', 'subtitle': 'Five', 'tracks': ['t']}
            other = {'id': 'n', 'title': 'Other', 'number': '01', 'tracks': ['t']}
            s = {'tracks': [t], 'albums': [m, other]}
            def view(): return library211.view(root, online, s, {
                a['id']: mastering210.readiness(root, a, [t]) for a in s['albums']})
            self.assertFalse(view()[0]['t']['online_published'])
            m['audio_qc210'] = {'signature': mastering210.snapshot(
                root, m, [t]), 'rows': [{'id': 't', 'status': 'ok'}]}
            self.assertFalse(view()[0]['t']['online_published'])
            m['audio_normalization'] = {'signature': normalize29.signature(root, [t], {}), 'gains': {
                't': 4}}
            self.assertFalse(view()[0]['t']['online_published'])
            m['audio_normalization']['gains']['t'] = 0
            result, changed = view()
            self.assertTrue(changed)
            self.assertTrue(result['t']['online_published'])
            self.assertEqual(len(result['t']['mix_memberships']), 2)
            self.assertFalse(view()[1])
            s['albums'] = []
            self.assertTrue(view()[0]['t']['online_published'])
            self.assertEqual(view()[0]['t']['mix_memberships'], [])
            self.assertEqual(list(online.glob('*.wav')), [p])
            tone(p, 6)
            self.assertFalse(view()[0]['t']['online_published'])

    def test_external_and_missing_artist(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            online = root / 'Online Music Library'
            p = tone(online / 'track.wav')
            external = tone(root / 'local.wav')
            t = {'id': 't', 'file': str(p), 'artist': 'Unknown Artist'}
            e = {'id': 'e', 'file': str(external), 'artist': 'Local'}
            m = {'id': 'm', 'tracks': ['t', 'e'],
                 'audio_normalization': {'gains': {'t': 0, 'e': 0}}}
            s = {'tracks': [t, e], 'albums': [m]}
            result, _ = library211.view(root, online, s, {'m': {'ready': True}})
            self.assertFalse(result['t']['online_published'])
            self.assertNotIn('e', result)
