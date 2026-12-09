import sys
import unittest
import tempfile
from pathlib import Path
from unittest.mock import patch, MagicMock
from isolated_studio import APP_PATH
sys.path.insert(0, str(APP_PATH))
import server
import native_burner as nb
import dao27
import music_sources23 as music
from test_burn_property_regression import FakeCom, FakeRec, FakeDataReader
from test_v210 import tone


class V213(unittest.TestCase):
    def test_dao_detection_no_tao_and_no_write(self):
        writer = MagicMock()
        writer.IsRecorderSupported.return_value = True
        writer.IsCurrentMediaSupported.return_value = True
        writer.LastPossibleStartOfLeadout = 337348
        writer.SupportedWriteSpeeds = [1764]
        reader = FakeDataReader()
        reader.FreeSectorsOnMedia = 337348
        names = []

        def dispatch(name):
            names.append(name)
            return FakeRec() if name.endswith('Recorder2') else reader if name.endswith('Format2Data') else writer
        with patch.object(nb, 'windows_only', return_value=(FakeCom(), dispatch)):
            r = dao27.capacity('drive')
            self.assertEqual(r['available_sectors'], 337348)
            self.assertEqual(r['mode'], 'dao')
            self.assertEqual(names, ['IMAPI2.MsftDiscRecorder2',
                             'IMAPI2.MsftDiscFormat2Data', 'IMAPI2.MsftDiscFormat2RawCD'])
            writer.WriteMedia.assert_not_called()
            writer.PrepareMedia.assert_not_called()
            writer.ReleaseMedia.assert_not_called()
            writer.IsRecorderSupported.return_value = False
            r = dao27.diagnose('drive')
            self.assertFalse(r['writable'])
            self.assertTrue(any(not x['ok'] for x in r['stages']))

    def test_transient_retry(self):
        fmt = MagicMock()
        fmt.PrepareMedia.side_effect = [RuntimeError('0xC0AA0205'), None]
        with patch.object(nb.time, 'sleep'):
            nb.prepare_with_retry(fmt)
        self.assertEqual(fmt.PrepareMedia.call_count, 2)
        fmt = MagicMock()
        fmt.PrepareMedia.side_effect = RuntimeError('0xC0AA0506')
        with self.assertRaises(RuntimeError):
            nb.prepare_with_retry(fmt)
        self.assertEqual(fmt.PrepareMedia.call_count, 1)

    def test_dao_preflight_never_uses_tao_capacity(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            src = tone(root / 'a.wav')
            a = {'id': 'm', 'tracks': ['t']}
            t = {'id': 't', 'title': 'Song', 'artist': 'Artist', 'file': str(src), 'duration': 5}
            state = {'albums': [a], 'tracks': [t]}
            jobs = {'j': {}}
            disc = {'available_sectors': 337348, 'existing_tracks': 0}
            plan = nb.audio_sector_plan([src], 337348)
            plan['disc_available_sectors'] = 337348
            with patch.multiple(server, DATA=root, STATE=state, JOBS=jobs, PREPARED_BURNS={}), patch.object(server, 'save'), patch.object(nb, 'capacity') as tao, patch.object(dao27, 'capacity', return_value=disc), patch.object(dao27, 'run', return_value=plan):
                server.do_preflight('j', 'm', 'd', mode='dao')
                self.assertEqual(jobs['j']['status'], 'ready', jobs['j'])
                tao.assert_not_called()

    def test_genre_era_playlist_dedup(self):
        y = MagicMock()
        y.search.side_effect = [[{'playlistId': 'PL123456789', 'title': 'First'}], [
            {'playlistId': 'PL123456789', 'title': 'Duplicate'}, {'playlistId': 'PL987654321', 'title': 'Second'}], []]
        with tempfile.TemporaryDirectory() as d, patch.object(music, 'CACHE', Path(d)), patch.object(music, 'yt', return_value=y):
            r = music.browse_playlists('Salsa', '1990s', 'co')
            self.assertEqual(len(r['sections']), 2)
            self.assertEqual(sum(len(x['items']) for x in r['sections']), 2)
            self.assertIn('Salsa 1990s', y.search.call_args_list[0].args[0])
            self.assertTrue(r['date_note'])
            music.browse_playlists('Salsa', '1990s', 'co')
            self.assertEqual(y.search.call_count, 3)
            with self.assertRaises(ValueError):
                music.browse_playlists('bogus', '1990s', 'co')

    def test_pdf_99_tracks(self):
        from cd_insert26 import make_insert
        raw = make_insert({'number': '01', 'title': 'Example', 'subtitle': 'Dense disc'}, [
                          {'title': 'Very long title ' + str(i) * 100, 'artist': 'Artist', 'duration': 30} for i in range(99)])
        self.assertTrue(raw.startswith(b'%PDF-'))
        self.assertGreater(len(raw), 10000)
