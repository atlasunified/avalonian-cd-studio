import unittest
import tempfile
import wave
import io
import sys
import shutil
from pathlib import Path
from unittest.mock import patch
from isolated_studio import APP_PATH
sys.path.insert(0, str(APP_PATH))
import native_burner as nb
import server


def wav(path, frames):
    with wave.open(str(path), 'wb') as w:
        w.setnchannels(2)
        w.setsampwidth(2)
        w.setframerate(44100)
        w.writeframes(b'\0' * (frames * 4))
    return path


class TestPreflight(unittest.TestCase):
    def test_reported_overflow(self):
        # Reproduce the reported total using synthetic frame counts, without allocating 796 MB.
        from unittest.mock import MagicMock
        with patch.object(nb.wave, 'open') as o:
            w = o.return_value.__enter__.return_value
            w.getnchannels.return_value = 2
            w.getsampwidth.return_value = 2
            w.getframerate.return_value = 44100
            w.getcomptype.return_value = 'NONE'
            w.getnframes.return_value = (338411 - 150) * 588
            p = nb.audio_sector_plan(['test.wav'], 337348)
            self.assertEqual(p['required_sectors'], 338411)
            self.assertEqual(p['remaining_sectors'], -1063)
            self.assertFalse(p['fits'])

    def test_sector_rounding_and_minimum(self):
        with tempfile.TemporaryDirectory() as d:
            a = wav(Path(d) / 'a.wav', 44100 * 4 + 1)
            b = wav(Path(d) / 'b.wav', 1)
            p = nb.audio_sector_plan([a, b], 901)
            self.assertEqual(p['required_sectors'], 901)
            self.assertTrue(p['fits'])
            self.assertFalse(nb.audio_sector_plan([a, b], 900)['fits'])
            self.assertFalse(nb.audio_sector_plan([a, b], 901, 98)['fits'])

            class Com:
                def CreateStreamOnHGlobal(self):
                    class Stream(io.BytesIO):
                        def Write(self, b): self.write(b)
                        def Seek(self, a, b): self.seek(a, b)
                    return Stream()
            self.assertEqual(len(nb._raw_pcm_stream(Com(), a).getvalue()), 301 * 2352)
            self.assertEqual(len(nb._raw_pcm_stream(Com(), b).getvalue()), 300 * 2352)

    def test_blocked_preflight_never_burns_and_keeps_source(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            src = wav(root / 'a.wav', 44100 * 5)
            state = {'albums': [{'id': 'a', 'tracks': ['t']}], 'tracks': [
                {'id': 't', 'title': 'T', 'file': str(src), 'duration': 1}]}
            jobs = {'j': {}}
            disc = {'available_sectors': 500, 'existing_tracks': 0}
            with patch.multiple(server, DATA=root, STATE=state, JOBS=jobs, PREPARED_BURNS={}), patch.object(server, 'save'), patch.object(server, 'convert', side_effect=lambda a, b: shutil.copy2(a, b)), patch.object(nb, 'capacity', return_value=disc), patch.object(nb, 'burn') as burn:
                server.do_preflight('j', 'a', 'drive')
                burn.assert_not_called()
                self.assertEqual(jobs['j']['status'], 'blocked')
                self.assertEqual(jobs['j']['preflight']['remaining_sectors'], -25)
                self.assertEqual(state['tracks'][0]['duration'], 5)
                self.assertTrue(src.exists())
                self.assertFalse((root / 'Burn Staging/j').exists())

    def test_preparation_and_confirmed_burn(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            src = wav(root / 'a.wav', 44100 * 5)
            state = {'albums': [{'id': 'a', 'tracks': ['t']}],
                     'tracks': [{'id': 't', 'title': 'T', 'file': str(src)}]}
            jobs = {'j': {}, 'b': {}, 'c': {}}
            disc = {'available_sectors': 525, 'existing_tracks': 0}
            with patch.multiple(server, DATA=root, STATE=state, JOBS=jobs, PREPARED_BURNS={}), patch.object(server, 'save'), patch.object(server, 'convert', side_effect=lambda a, b: shutil.copy2(a, b)), patch.object(nb, 'capacity', return_value=disc), patch.object(nb, 'burn', return_value={'recorded': True}) as burn:
                server.do_preflight('j', 'a', 'drive')
                self.assertEqual(jobs['j']['status'], 'ready')
                burn.assert_not_called()
                state['albums'][0]['tracks'] = []
                server.do_prepared_burn('b', 'j', 'a', 'drive')
                self.assertEqual(jobs['b']['status'], 'error')
                burn.assert_not_called()
                state['albums'][0]['tracks'] = ['t']
                server.do_prepared_burn('c', 'j', 'a', 'drive')
                burn.assert_called_once()
                self.assertEqual(jobs['c']['status'], 'done')

    def test_native_final_guard_no_write_on_smaller_disc(self):
        from test_burn_property_regression import FakeCom, FakeRec, FakeFmt

        class Fmt(FakeFmt):
            FreeSectorsOnMedia = 400
            def AddAudioTrack(self, stream): raise AssertionError('must not write')
        fmt = Fmt()
        with tempfile.TemporaryDirectory() as d:
            a = wav(Path(d) / 'a.wav', 44100 * 5)
            with patch.object(nb, 'windows_only', return_value=(FakeCom(), lambda name: FakeRec() if name.endswith('Recorder2') else fmt)):
                with self.assertRaisesRegex(RuntimeError, 'Pre-write capacity check blocked'):
                    nb.burn('d', [a])
            self.assertTrue(fmt.released)


class TestSavedMix(unittest.TestCase):
    def test_save_and_reopen_mix(self):
        import json
        with tempfile.TemporaryDirectory() as d:
            state = {'albums': [{'id': 'a', 'title': 'Series', 'number': '01', 'subtitle': 'Draft', 'tracks': [
                't2', 't1'], 'artwork': True}, {'id': 'b', 'tracks': []}], 'tracks': [], 'current': 'a'}
            db = Path(d) / 'library.json'
            with patch.multiple(server, STATE=state, DB=db):
                def post(path, data):
                    handler = object.__new__(server.Handler)
                    handler.path = path
                    handler.data = lambda: data
                    result = []
                    handler.send = lambda obj, status=200: result.append((obj, status))
                    handler.do_POST()
                    self.assertEqual(result[0][1], 200)
                    return result[0][0]
                post('/api/albums/save', {'id': 'a', 'title': 'Series',
                     'number': '06', 'subtitle': 'Saved Mix'})
                post('/api/albums/selection', {'id': 'b'})
                post('/api/albums/selection', {'id': 'a'})
                restored = json.loads(db.read_text())
                a = restored['albums'][0]
                self.assertEqual(restored['current'], 'a')
                self.assertEqual(a['tracks'], ['t2', 't1'])
                self.assertEqual(a['subtitle'], 'Saved Mix')
                self.assertTrue(a['artwork'])
                self.assertTrue(a['saved_at'])
                self.assertEqual(len(restored['albums']), 2)


if __name__ == '__main__':
    unittest.main()
