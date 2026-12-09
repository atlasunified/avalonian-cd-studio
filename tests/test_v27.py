import sys
import unittest
import tempfile
import wave
import math
import array
import shutil
from pathlib import Path
from unittest.mock import patch
from isolated_studio import APP_PATH
sys.path.insert(0, str(APP_PATH))
import server
import audio_edit27 as ae
import artist_discovery as ad
import native_burner as nb
import dao27
import music_sources23


def source(path):
    with wave.open(str(path), 'wb') as w:
        w.setparams((2, 2, 44100, 0, 'NONE', ''))
        for i in range(7):
            a = array.array('h', [0, 0] * 44100) if i in (0, 6) else array.array(
                'h', [round(10000 * math.sin(j / 44100 * 2 * math.pi * 440)) for j in range(44100) for _ in range(2)])
            w.writeframes(a.tobytes())
    return path


class V27(unittest.TestCase):
    def test_waveform_and_silence_and_pcm(self):
        exe = server.which_ffmpeg()
        self.assertTrue(exe)
        with tempfile.TemporaryDirectory() as d:
            src = source(Path(d) / 'orig.wav')
            before = src.read_bytes()
            dst = Path(d) / 'trim.wav'
            w = ae.waveform(src, exe, 7)
            self.assertGreater(w['suggested'][0], .8)
            self.assertLess(w['suggested'][1], 6.2)
            self.assertAlmostEqual(ae.render_pcm(src, dst, [[1, 3], [4, 6]], exe), 4, places=4)
            self.assertEqual(src.read_bytes(), before)
            self.assertEqual(nb.audio_sector_plan([dst])['required_sectors'], 450)

    def test_range_guard(self):
        for r in ([[2, 1]], [[0, 3], [2, 4]], [[0, 8]], [[float('nan'), 1]], []):
            with self.assertRaises(ValueError):
                ae.validate_ranges(r, 7)

    def test_reference_precedence_and_candidates(self):
        track = {'title': 'A', 'artist': 'B', 'youtube_id': 'v', 'duration': 222}
        a = [{'albums': [{'title': 'LP', 'tracks': [
            {'youtube_id': 'v', 'video_match_verified': True, 'duration': 210}]}]}]
        self.assertEqual(ae.reference(track, a)['seconds'], 210)
        r = ae.reference(track, [], lambda _: [{'title': 'A', 'artist': 'B', 'duration': 180}, {
                         'title': 'A', 'artist': 'B', 'duration': 250}])
        self.assertIsNone(r['seconds'])
        self.assertEqual(r['confidence'], 'ambiguous')

    def test_scan_and_preflight_trim_preserves_master(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            p = source(root / 'a.wav')
            state = {'albums': [{'id': 'a', 'tracks': ['t'], 'audio_edits': {'t': [[1, 6]]}}], 'tracks': [
                {'id': 't', 'title': 'T', 'artist': 'A', 'file': str(p), 'duration': 7, 'reference_duration': 1}], 'artist_library': []}
            jobs = {'scan': {}, 'pre': {}, 'burn': {}}
            disc = {'available_sectors': 800, 'existing_tracks': 0}
            with patch.multiple(server, DATA=root, STATE=state, JOBS=jobs, PREPARED_BURNS={}), patch.object(server, 'save'), patch.object(nb, 'capacity', return_value=disc), patch.object(nb, 'burn') as burn:
                server.scan_mix27('scan', 'a', False)
                self.assertEqual(jobs['scan']['audit'][0]['difference'], 4)
                self.assertEqual(jobs['scan']['audit'][0]['status'], 'review')
                server.do_preflight('pre', 'a', 'drive')
                self.assertEqual(jobs['pre']['status'], 'ready')
                self.assertEqual(jobs['pre']['preflight']['required_sectors'], 525)
                self.assertEqual(state['tracks'][0]['duration'], 7)
                state['albums'][0]['audio_edits'] = {'t': [[2, 6]]}
                server.do_prepared_burn('burn', 'pre', 'a', 'drive')
                burn.assert_not_called()
                self.assertEqual(jobs['burn']['status'], 'error')

    def test_artist_full_dates_and_fallback(self):
        def get(endpoint, params):
            if endpoint == 'artist/':
                return {'artists': [] if params['query'].startswith('artist:') else [{'id': 'artist', 'name': 'A Name'}]}
            return {'release-groups': [{'id': 'a', 'title': 'A', 'primary-type': 'Album', 'first-release-date': '2020-10-01'}, {'id': 'b', 'title': 'B', 'primary-type': 'Album', 'first-release-date': '2020-02-01'}, {'id': 'c', 'title': 'C', 'primary-type': 'Album'}]}
        with patch.object(ad, 'get', side_effect=get):
            r = ad.artist_albums('A Name')
        self.assertEqual([x['id'] for x in r['albums']], ['b', 'a', 'c'])
        self.assertEqual(r['albums'][0]['date'], '2020-02-01')
        self.assertEqual(music_sources23.normalize(
            {'artist': 'Band', 'browseId': 'UC12345678', 'resultType': 'artist'})['title'], 'Band')

    def test_dao_preflight_uses_image_and_blocks_write(self):
        from unittest.mock import MagicMock
        from test_burn_property_regression import FakeCom, FakeRec, FakeDataReader
        writer = MagicMock()
        writer.IsRecorderSupported.return_value = True
        writer.IsCurrentMediaSupported.return_value = True
        writer.SupportedSectorTypes = [1]
        writer.LastPossibleStartOfLeadout = 450
        image = MagicMock()
        image.StartOfLeadout = 500
        reader = FakeDataReader()
        reader.FreeSectorsOnMedia = 450
        with tempfile.TemporaryDirectory() as d:
            p = source(Path(d) / 'a.wav')

            def dispatch(n): return FakeRec() if n.endswith('Recorder2') else image if n.endswith(
                'ImageCreator') else reader if n.endswith('Format2Data') else writer
            with patch.object(nb, 'windows_only', return_value=(FakeCom(), dispatch)), patch.object(nb, '_raw_pcm_stream', return_value=object()):
                plan = dao27.run('drive', [p])
                self.assertFalse(plan['fits'])
                self.assertEqual(plan['required_sectors'], 500)
                writer.WriteMedia.assert_not_called()
                writer.PrepareMedia.assert_not_called()
                writer.ReleaseMedia.assert_not_called()
                with self.assertRaises(RuntimeError):
                    dao27.run('drive', [p], write=True)
                writer.WriteMedia.assert_not_called()
                writer.LastPossibleStartOfLeadout = 600
                result = dao27.run('drive', [p], write=True)
                self.assertTrue(result['recorded'])
                writer.WriteMedia.assert_called_once()
                self.assertFalse(image.DisableGaplessAudio)
