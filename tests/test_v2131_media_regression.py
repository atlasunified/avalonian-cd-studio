"""Check the actual 0xC0AA0506 path without opening any recording sessions in preflight."""
import unittest
import tempfile
from pathlib import Path
from unittest.mock import MagicMock, patch
from test_burn_property_regression import FakeCom, FakeRec, FakeDataReader
from test_v24 import wav
import native_burner as nb
import dao27
import server

NOT_BLANK = Exception(-2147352567, 'Exception occurred.', (0, None,
                      'Only blank CD-R/RW media is supported.\r\n', None, 0, -1062599418), None)


class DiscRegression(unittest.TestCase):
    def setUp(self):
        self.reader = FakeDataReader()
        self.writer = MagicMock()
        self.writer.IsRecorderSupported.return_value = True
        self.writer.IsCurrentMediaSupported.return_value = True
        self.writer.PrepareMedia.side_effect = NOT_BLANK
        self.names = []

    def dispatch(self, name):
        self.names.append(name)
        if name.endswith('Recorder2'):
            return FakeRec()
        if name.endswith('Format2Data'):
            return self.reader
        return self.writer

    def com(self): return patch.object(nb, 'windows_only', return_value=(FakeCom(), self.dispatch))

    def assert_no_session(self):
        self.writer.PrepareMedia.assert_not_called()
        self.writer.ReleaseMedia.assert_not_called()
        self.writer.AddAudioTrack.assert_not_called()
        self.writer.WriteMedia.assert_not_called()

    def test_exact_user_error_does_not_break_read_only_detection(self):
        with self.com():
            for _ in range(5):
                r = nb.capacity('PLDS')
                self.assertTrue(r['writable'])
                self.assertFalse(r['prepared'])
                self.assertEqual(r['available_sectors'], 350000)
                self.assertTrue(r['capacity_estimated'])
                self.assertTrue(nb.diagnose('PLDS')['writable'])
        self.assert_no_session()

    def test_data_blank_but_audio_media_support_disagrees(self):
        self.writer.IsCurrentMediaSupported.return_value = False
        with self.com():
            r = nb.diagnose('PLDS')
        self.assertTrue(r['writable'])
        self.assertFalse(r['audio_media_supported'])
        self.assertFalse(r['prepared'])
        self.assertTrue(any(not s['ok'] and 'media support reported' in s['step']
                        for s in r['stages']))
        self.assert_no_session()

    def test_nonblank_and_unsupported_media_are_not_overridden(self):
        for flags in [0x4, 0x4000, 0x1002, 0x2002, 0x800]:
            self.reader.CurrentMediaStatus = flags
            with self.com():
                r = nb.diagnose('PLDS')
                self.assertFalse(r['writable'], r)
                self.assertEqual(r['media_status'], flags)
                with self.assertRaises(RuntimeError):
                    nb.capacity('PLDS')
        self.reader.CurrentMediaStatus = 2
        self.reader.CurrentPhysicalMediaType = 9
        with self.com():
            self.assertFalse(nb.diagnose('PLDS')['writable'])
        self.assert_no_session()

    def test_blank_cdrw_and_combined_flags(self):
        self.reader.CurrentPhysicalMediaType = 3
        self.reader.CurrentMediaStatus = 0x6
        self.reader.MediaPhysicallyBlank = False
        with self.com():
            r = nb.capacity('PLDS')
        self.assertEqual(r['media_type'], 3)
        self.assertTrue(r['writable'])
        self.assert_no_session()

    def test_confirmed_prepare_error_not_retried_or_masked(self):
        with tempfile.TemporaryDirectory() as d, self.com():
            p = wav(Path(d) / 'test.wav', 44100 * 5)
            with self.assertRaisesRegex(RuntimeError, '0xC0AA0506'):
                nb.burn('PLDS', [p])
        self.writer.PrepareMedia.assert_called_once()
        self.writer.AddAudioTrack.assert_not_called()
        self.writer.ReleaseMedia.assert_not_called()
        self.assertFalse(nb.CURRENT['busy'])

    def test_preflight_and_final_capacity_guard(self):
        # Repeated probes never invoke PrepareMedia; only the confirmed burn does.
        with tempfile.TemporaryDirectory() as d, self.com():
            root = Path(d)
            p = wav(root / 'test.wav', 44100 * 5)
            self.reader.FreeSectorsOnMedia = 337348
            state = {'albums': [{'id': 'm', 'tracks': ['t']}], 'tracks': [
                {'id': 't', 'title': 'Track', 'file': str(p), 'duration': 5}]}
            jobs = {'pre': {}, 'burn': {}}
            with patch.multiple(server, DATA=root, STATE=state, JOBS=jobs, PREPARED_BURNS={}), patch.object(server, 'save'):
                server.do_preflight('pre', 'm', 'PLDS')
                self.assertEqual(jobs['pre']['status'], 'ready', jobs['pre'])
                self.assertTrue(jobs['pre']['preflight']['capacity_estimated'])
                self.assert_no_session()
                self.writer.PrepareMedia.side_effect = None
                self.writer.FreeSectorsOnMedia = 400
                self.writer.NumberOfExistingTracks = 0
                server.do_prepared_burn('burn', 'pre', 'm', 'PLDS')
                self.assertEqual(jobs['burn']['status'], 'error')
                self.assertIn('Pre-write capacity check blocked', jobs['burn']['message'])
                self.writer.PrepareMedia.assert_called_once()
                self.writer.AddAudioTrack.assert_not_called()
                self.writer.ReleaseMedia.assert_called_once()


if __name__ == '__main__':
    unittest.main()
