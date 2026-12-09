import json
import subprocess
import tempfile
import unittest
import wave
from pathlib import Path
from unittest.mock import MagicMock, patch

from test_burn_property_regression import FakeCom, FakeDataReader, FakeRec
from test_v210 import tone
import native_burner
import server


class CandidateRegression(unittest.TestCase):
    def test_disc_reported_damaged_uses_selected_audio_format(self):
        reader = FakeDataReader()
        reader.CurrentMediaStatus = 0x400
        reader.MediaPhysicallyBlank = reader.MediaHeuristicallyBlank = False
        reader.FreeSectorsOnMedia = reader.TotalSectorsOnMedia = 0
        for mode, cls in [('tao', 'TrackAtOnce'), ('dao', 'RawCD')]:
            writer = MagicMock()
            dispatch = {'IMAPI2.MsftDiscRecorder2': FakeRec(),
                        'IMAPI2.MsftDiscFormat2Data': reader,
                        'IMAPI2.MsftDiscFormat2' + cls: writer}
            writer.IsRecorderSupported.return_value = True
            with patch.object(native_burner, 'windows_only', return_value=(FakeCom(), dispatch.__getitem__)):
                for accepted in (True, False):
                    writer.IsCurrentMediaSupported.return_value = accepted
                    result = native_burner.read_only_diagnose('selected-drive', mode)
                    self.assertEqual(result['writable'], accepted, result)
                    if accepted:
                        self.assertIn('Provisional', result['capacity_source'])
                        self.assertEqual(result['available_sectors'], 360000)
            writer.PrepareMedia.assert_not_called()
            writer.ReleaseMedia.assert_not_called()

    def test_reviewed_title_reaches_real_wav_without_changing_samples(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            online = root / 'Online Music Library'
            src = tone(online / 'old-file.wav')

            def samples():
                with wave.open(str(src)) as f:
                    return f.readframes(f.getnframes())
            original = samples()
            track = dict(id='a', file=str(src), title='Track 01', artist='Band', duration=5)
            state = {'tracks': [track], 'albums': [{'id': 'm', 'tracks': ['a']}]}
            jobs = {'commit': {}}
            with patch.multiple(server, DATA=root, ONLINE=online, DB=root / 'library.json', STATE=state, JOBS=jobs, PREPARED_BURNS={}):
                self.assertEqual(server.library_audit.audit(state)['suspect_title'], [track])
                handler = object.__new__(server.Handler)
                handler.path = '/api/library/apply-metadata'
                handler.data = lambda: dict(id='a', title='Night Drive',
                                            artist='The Band', album='First Mix')
                handler.send = MagicMock()
                handler.do_POST()
                self.assertTrue(handler.send.call_args.args[0]['ok'])
                server.commit_masters210('commit', 'm')
                self.assertEqual(jobs['commit']['status'], 'done', jobs)
                tags = json.loads(subprocess.check_output(
                    ['ffprobe', '-v', 'error', '-show_entries', 'format_tags', '-of', 'json', str(src)]))['format']['tags']
                self.assertEqual([tags[k] for k in ('title', 'artist', 'album')],
                                 ['Night Drive', 'The Band', 'First Mix'])
                self.assertEqual(samples(), original)
                self.assertFalse(track.get('master_tags_pending'))
