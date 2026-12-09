"""Experimental IMAPI2 raw Disc-at-Once audio writer. Explicit opt-in only."""
try:
    from . import native_burner as nb
except ImportError:
    import native_burner as nb


def run(device_id, wavs, write=False, speed=0, eject=False, progress=None, limit=0):
    if not write:
        return plan_read_only(device_id, wavs, limit)
    com, dispatch = nb.windows_only()
    com.CoInitialize()
    rec = writer = image = stream = None
    streams = []
    prepared = False
    try:
        rec = dispatch('IMAPI2.MsftDiscRecorder2')
        rec.InitializeDiscRecorder(device_id)
        writer = dispatch('IMAPI2.MsftDiscFormat2RawCD')
        writer.Recorder = rec
        writer.ClientName = 'AVALONian CD Studio DAO'
        if not writer.IsRecorderSupported(rec) or not writer.IsCurrentMediaSupported(rec):
            raise RuntimeError(
                'Drive/media does not support raw Disc-at-Once. Select standard 2-second TAO.')
        try:
            nb.prepare_with_retry(writer)
            prepared = True
        except Exception as exc:
            raise RuntimeError(
                'DAO writer rejected media at actual preparation (no audio written). ' + nb.error_detail(exc)) from exc
        supported = list(writer.SupportedSectorTypes)
        sector = next((x for x in (1, 3, 2) if x in supported), None)
        if sector is None:
            raise RuntimeError('No supported raw CD sector type')
        writer.RequestedSectorType = sector
        free = int(writer.LastPossibleStartOfLeadout)
        if free <= 0:
            raise RuntimeError('No writable DAO media capacity')
        available = min(free, int(limit)) if limit else free
        image = dispatch('IMAPI2.MsftRawCDImageCreator')
        image.ResultingImageType = sector
        image.DisableGaplessAudio = False
        # Use image's calculated leadout as authority, not subtraction of TAO gaps.
        plan = nb.audio_sector_plan(wavs)
        if not plan['track_limit_ok']:
            raise RuntimeError('Audio CD track limit exceeded')
        for path in wavs:
            s = nb._raw_pcm_stream(com, path)
            streams.append(s)
            image.AddTrack(0, s)
        stream = image.CreateResultImage()
        required = int(image.StartOfLeadout)
        if required <= 0:
            raise RuntimeError('DAO image returned invalid leadout')
        plan.update(required_sectors=required, overhead_sectors=required - plan['audio_sectors'], available_sectors=available,
                    remaining_sectors=available - required, disc_available_sectors=free, fits=required <= available, mode='dao')
        if not write:
            return plan
        if not plan['fits']:
            raise RuntimeError(nb.capacity_message(plan))
        if speed:
            writer.SetWriteSpeed(int(speed), False)
        if progress:
            progress(5, 'Writing raw DAO image (drive controls progress)')
        writer.WriteMedia(stream)
        writer.ReleaseMedia()
        prepared = False
        stream = image = writer = rec = None
        streams.clear()
        warning = ''
        ejected = False
        if eject:
            try:
                rec = dispatch('IMAPI2.MsftDiscRecorder2')
                rec.InitializeDiscRecorder(device_id)
                rec.EjectMedia()
                ejected = True
            except Exception as exc:
                warning = 'CD written; eject manually. ' + str(exc)
        return {'recorded': True, 'finalized': True, 'verified': False, 'mode': 'Disc-at-Once', 'ejected': ejected, 'eject_warning': warning}
    finally:
        if prepared:
            try:
                writer.ReleaseMedia()
            except Exception:
                pass
        stream = image = writer = rec = None
        streams.clear()
        com.CoUninitialize()


def capacity(device_id):
    return nb.read_only_capacity(device_id, 'dao')


def diagnose(device_id):
    return nb.read_only_diagnose(device_id, 'dao')


def plan_read_only(device_id, wavs, limit=0):
    disc = capacity(device_id)
    free = int(disc['available_sectors'])
    available = min(free, int(limit)) if limit else free
    plan = nb.audio_sector_plan(wavs)
    if not plan['track_limit_ok']:
        raise RuntimeError('Audio CD track limit exceeded')
    com, dispatch = nb.windows_only()
    com.CoInitialize()
    image = stream = None
    streams = []
    try:
        # PQ-only is a documented image format. Sector count is measured by the
        # image creator; the actual writer selects its supported subcode format
        # after confirmation, then recalculates and checks the physical limit.
        image = dispatch('IMAPI2.MsftRawCDImageCreator')
        image.ResultingImageType = 1
        image.DisableGaplessAudio = False
        for path in wavs:
            stream = nb._raw_pcm_stream(com, path)
            streams.append(stream)
            image.AddTrack(0, stream)
        stream = image.CreateResultImage()
        required = int(image.StartOfLeadout)
        if required <= 0:
            raise RuntimeError('DAO image returned invalid leadout')
        plan.update(required_sectors=required, overhead_sectors=required - plan['audio_sectors'], available_sectors=available, remaining_sectors=available - required,
                    disc_available_sectors=free, fits=required <= available, mode='dao', capacity_estimated=True, capacity_source=disc.get('capacity_source', 'IMAPI2 read-only media count'))
        return plan
    finally:
        stream = image = None
        streams.clear()
        com.CoUninitialize()
