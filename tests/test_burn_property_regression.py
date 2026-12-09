import unittest
from pathlib import Path
from unittest.mock import patch
import sys
from isolated_studio import APP_PATH
sys.path.insert(0, str(APP_PATH))
import native_burner


class FakeRec:
    VendorId = 'PLDS'
    ProductId = 'DVD-RW'
    def InitializeDiscRecorder(self, ident): self.ident = ident


class FakeFmt:
    prepared = False
    released = False

    def __setattr__(self, name, value):
        if name == 'DoNotFinalizeMedia':
            raise RuntimeError('0xC0AA0502: media is not prepared')
        object.__setattr__(self, name, value)

    def IsRecorderSupported(self, rec): return True
    def PrepareMedia(self): self.prepared = True
    def ReleaseMedia(self): self.released = True

    @property
    def FreeSectorsOnMedia(self):
        if not self.prepared:
            raise RuntimeError('must prepare')
        return 350000

    @property
    def TotalSectorsOnMedia(self): return 350000
    @property
    def NumberOfExistingTracks(self): return 0
    @property
    def CurrentPhysicalMediaType(self): return 2
    @property
    def SupportedWriteSpeeds(self): return [1764]


class FakeCom:
    def CoInitialize(self): pass
    def CoUninitialize(self): pass


class FakeDataReader:
    CurrentPhysicalMediaType = 2
    CurrentMediaStatus = 2
    MediaPhysicallyBlank = True
    MediaHeuristicallyBlank = True
    FreeSectorsOnMedia = 350000
    TotalSectorsOnMedia = 350000
    SupportedWriteSpeeds = [1764]
    def PrepareMedia(self): raise AssertionError('Inspection must not prepare media')
    def ReleaseMedia(self): raise AssertionError('Inspection must not release media')
    def Write(self, *args): raise AssertionError('Inspection must never write')


class TestNoUnnecessarySessionProperty(unittest.TestCase):
    def check(self, method):
        fmt = FakeFmt()
        reader = FakeDataReader()

        def dispatch(name):
            if name.endswith('Recorder2'):
                return FakeRec()
            if name.endswith('Format2Data'):
                return reader
            return fmt
        with patch.object(native_burner, 'windows_only', return_value=(FakeCom(), dispatch)):
            result = method('drive')
        self.assertTrue(result['writable'], result)
        self.assertFalse(fmt.prepared)
        self.assertFalse(fmt.released)
        self.assertTrue(result['capacity_estimated'])
        return result

    def test_diagnostic(self): self.check(native_burner.diagnose)

    def test_capacity(self): self.assertEqual(self.check(
        native_burner.capacity)['available_sectors'], 350000)


if __name__ == '__main__':
    unittest.main()
