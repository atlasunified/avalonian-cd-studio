import sys
import unittest
from pathlib import Path
from unittest.mock import patch
from isolated_studio import APP_PATH
sys.path.insert(0, str(APP_PATH))
import native_burner


class MockCOM:
    def __init__(self): self.calls = []
    def CoInitialize(self): self.calls.append('CoInitialize')
    def CoUninitialize(self): self.calls.append('CoUninitialize')


class FakeRecorder:
    def InitializeDiscRecorder(self, did): self.device = did


class FakeTAO:
    def __init__(self): self.prepared = False; self.released = False; self.DoNotFinalizeMedia = None
    def PrepareMedia(self): self.prepared = True
    def ReleaseMedia(self): self.released = True; self.prepared = False

    @property
    def FreeSectorsOnMedia(self):
        if not self.prepared:
            raise RuntimeError('only valid when prepared')
        return 333000

    @property
    def TotalSectorsOnMedia(self):
        if not self.prepared:
            raise RuntimeError('only valid when prepared')
        return 333000

    @property
    def NumberOfExistingTracks(self): return 0
    @property
    def CurrentPhysicalMediaType(self): return 2
    @property
    def SupportedWriteSpeeds(self): return [176400, 352800]


class CapacityTests(unittest.TestCase):
    def test_capacity_is_read_only(self):
        from test_burn_property_regression import FakeDataReader
        com = MockCOM()
        fmt = FakeTAO()
        fmt.IsRecorderSupported = lambda rec: True
        rec = FakeRecorder()
        reader = FakeDataReader()
        reader.FreeSectorsOnMedia = 333000
        with patch.object(native_burner, 'windows_only', return_value=(com, lambda name: fmt if 'TrackAtOnce' in name else reader if name.endswith('Format2Data') else rec)):
            cap = native_burner.capacity('drive0')
        self.assertFalse(fmt.released)
        self.assertFalse(fmt.prepared)
        self.assertIsNone(fmt.DoNotFinalizeMedia)
        self.assertEqual(cap['seconds'], 4440)
        self.assertEqual(rec.device, 'drive0')
        self.assertEqual(com.calls, ['CoInitialize', 'CoUninitialize'])


if __name__ == '__main__':
    unittest.main()
