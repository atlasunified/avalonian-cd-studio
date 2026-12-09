import unittest
import tempfile
import wave
import shutil
from pathlib import Path
from unittest.mock import patch
import sys
from isolated_studio import APP_PATH
sys.path.insert(0, str(APP_PATH))
import library_audit
import server
import native_burner


class AuditTests(unittest.TestCase):
    def test_large_compilation_and_duplicates_without_mutating(self):
        fake = {'tracks': []}
        for i in range(4400):
            fake['tracks'].append({'id': str(i), 'title': f'Song {i % 2200}', 'artist': f'Artist {i % 11}', 'album': 'NOW Compilations',
                                   'source_path': f'/nonexisting/NOW/Volume 001/Disc 1/Song-{i}.flac', 'duration': 201})
        before = str(fake)
        outcome = library_audit.audit(fake)
        self.assertEqual(outcome['total'], 4400)
        self.assertEqual(len(outcome['compilation_folders']), 1)
        self.assertGreater(len(outcome['possible_duplicates']), 1)
        self.assertEqual(before, str(fake))

    def test_missing_artist(self):
        r = library_audit.audit({'tracks': [{'id': 'x', 'artist': '', 'title': 'Some song'}]})
        self.assertEqual(r['summary']['missing_artist'], 1)

    def test_reject_ambiguous_metadata(self):
        with self.assertRaises(ValueError):
            library_audit.metadata_candidates({'id': '1', 'title': ''})


class SafeDeletionTests(unittest.TestCase):
    def test_online_media_is_quarantined_mix_remapped(self):
        root = server.ONLINE / 'TEST-FINAL-DELETE'
        root.mkdir(parents=True, exist_ok=True)
        p = root / 't.wav'
        p.write_bytes(b'test')
        state = {'tracks': [{'id': 'x', 'file': str(p), 'source_path': str(p), 'youtube_id': 'abc'}],
                 'albums': [{'tracks': ['x']}], 'artist_library': [{'albums': [{'tracks': [{'local_track_id': 'x'}]}]}],
                 'youtube_ids': {'abc': 'x'}}
        try:
            dest = server.remove_online_track(state, 'x', True)
            self.assertFalse(p.exists())
            self.assertTrue(Path(dest).exists())
            self.assertEqual(state['albums'][0]['tracks'], [])
            self.assertEqual(state['artist_library'][0]['albums'][0]['tracks'][0], {})
            self.assertEqual(state['youtube_ids'], {})
        finally:
            if 'dest' in locals():
                Path(dest).unlink(missing_ok=True)
            root.rmdir()

    def test_external_music_cannot_be_deleted(self):
        with tempfile.TemporaryDirectory() as x:
            p = Path(x) / 'my-recording.flac'
            p.write_bytes(b'original')
            state = {'tracks': [{'id': 'x', 'file': str(p), 'source_path': str(p)}], 'albums': [
            ], 'artist_library': []}
            with self.assertRaises(ValueError):
                server.remove_online_track(state, 'x', True)
            self.assertTrue(p.exists())

    def test_metadata_does_not_touch_original(self):
        with tempfile.TemporaryDirectory() as x:
            p = Path(x) / 'my-recording.flac'
            p.write_bytes(b'preserve')
            state = {'tracks': [{'id': 'x', 'source_path': str(p), 'title': 'first'}]}
            a = library_audit.audit(state)
            self.assertEqual(p.read_bytes(), b'preserve')


if __name__ == '__main__':
    unittest.main()


class BurnerDiagnosticTests(unittest.TestCase):
    def test_diagnostic_uses_read_only_capacity(self):
        from test_burn_property_regression import FakeRec, FakeFmt, FakeCom, FakeDataReader
        fmt = FakeFmt()
        reader = FakeDataReader()

        def fake_dispatch(name):
            return FakeRec() if name.endswith('Recorder2') else reader if name.endswith('Format2Data') else fmt
        with patch.object(native_burner, 'windows_only', return_value=(FakeCom(), fake_dispatch)):
            result = native_burner.diagnose('drive-1')
        self.assertTrue(result['writable'], result)
        self.assertFalse(fmt.prepared)
        self.assertFalse(fmt.released)
        self.assertEqual(result['stages'][-1]['step'], 'Read-only inspection complete')
