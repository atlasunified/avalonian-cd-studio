"""Tests for printable mixes, lookup identity and optional eject after finalization."""
import sys
import unittest
import tempfile
import wave
from pathlib import Path
from unittest.mock import patch
from isolated_studio import APP_PATH
sys.path.insert(0, str(APP_PATH))
import server
import native_burner as nb
from cd_insert26 import make_insert
from test_burn_property_regression import FakeCom, FakeRec, FakeFmt


class V26(unittest.TestCase):
    def test_insert_pdf(self):
        data = make_insert({'number': '07', 'title': 'AVALONian', 'subtitle': 'Test Mix'}, [
                           {'title': f'Track {i}', 'artist': 'Artist', 'duration': 200} for i in range(1, 25)])
        self.assertTrue(data.startswith(b'%PDF'))
        self.assertGreater(len(data), 2000)

    def test_selected_artist_id(self):
        h = object.__new__(server.Handler)
        h.path = '/api/artist/discover'
        h.data = lambda: {'artist': 'Example', 'artist_id': 'test-id'}
        h.send = lambda *a: None
        with patch.object(server.artist_discovery, 'artist_albums', return_value={}) as fn:
            h.do_POST()
            fn.assert_called_once_with('Example', artist_id='test-id')

    def test_eject_warning_is_not_burn_failure(self):
        class Rec(FakeRec):
            def EjectMedia(self): raise OSError('tray locked')

        class Fmt(FakeFmt):
            def AddAudioTrack(self, s): pass
        fmt = Fmt()
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / 'track.wav'
            with wave.open(str(p), 'wb') as w:
                w.setparams((2, 2, 44100, 0, 'NONE', ''))
                w.writeframes(b'\0' * (44100 * 4 * 4))
            with patch.object(nb, 'windows_only', return_value=(FakeCom(), lambda n: Rec() if n.endswith('Recorder2') else fmt)), patch.object(nb, '_raw_pcm_stream', return_value=object()):
                res = nb.burn('drive', [p], eject=True)
        self.assertTrue(fmt.released)
        self.assertTrue(res['recorded'])
        self.assertTrue(res['finalized'])
        self.assertFalse(res['ejected'])
        self.assertIn('tray locked', res['eject_warning'])
