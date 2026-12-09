import io
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

from test_v210 import tone
import server


class ReleaseRegression(unittest.TestCase):
    def test_interrupted_conversion_keeps_previous_master(self):
        with tempfile.TemporaryDirectory() as directory:
            path = tone(Path(directory) / 'master.wav')
            original = path.read_bytes()

            def fail(cmd, **options):
                Path(cmd[-1]).write_bytes(b'incomplete')
                return SimpleNamespace(returncode=1, stderr='interrupted')
            with patch.object(server.subprocess, 'run', side_effect=fail):
                with self.assertRaisesRegex(RuntimeError, 'interrupted'):
                    server.convert('source.mp3', path)
            self.assertEqual(path.read_bytes(), original)
            self.assertEqual(list(path.parent.iterdir()), [path])

    def test_partial_upload_never_launches_import(self):
        with tempfile.TemporaryDirectory() as directory:
            handler = object.__new__(server.Handler)
            handler.path = '/api/upload/a'
            handler.headers = {'X-Filename': 'song.wav', 'Content-Length': '100'}
            handler.rfile = io.BytesIO(b'cut short')
            handler.send = Mock()
            with patch.multiple(server, STATE={'tracks': [{'id': 'a'}]}, MEDIA=Path(directory)), patch.object(server, 'launch') as launch:
                handler.do_POST()
            self.assertEqual(handler.send.call_args.args[1], 400)
            launch.assert_not_called()
            self.assertEqual(list(Path(directory).iterdir()), [])

    def test_batch_remains_running_until_all_items_finish(self):
        with tempfile.TemporaryDirectory() as directory:
            recording = tone(Path(directory) / 'track.wav')
            state = {'tracks': [{'id': 'a', 'file': str(recording)}, {'id': 'b', 'url': ''}]}
            events = []
            with patch.multiple(server, STATE=state), patch.object(server, 'save'), patch.object(server, 'update_job', side_effect=lambda jid, **event: events.append(event)):
                server.do_bulk('job', ['a', 'b'])
            self.assertTrue(all(event['status'] == 'running' for event in events[:-1]))
            self.assertEqual(events[-1]['status'], 'error')
            self.assertIn('1 failed', events[-1]['message'])

    def test_audit_finds_import_placeholders(self):
        for title in ('YouTube import', 'YouTube import 1', 'YouTube import 34'):
            self.assertTrue(server.library_audit.suspect_title({'title': title}))
        self.assertFalse(server.library_audit.suspect_title({'title': 'The Import Song'}))
