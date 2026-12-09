"""Windows IMAPI2 audio-CD Track-at-Once writer.

Actual audio writing uses Track-at-Once only. The data-format interface is
used solely to read media status; no data discs are created.
Native physical recording needs Windows and an actual writable optical drive.
Disc-at-Once / seamless zero-gap is not implemented by this TAO writer.
"""
import os
import sys
import wave
import threading
import time

CURRENT = {'busy': False, 'cancel_requested': False}
_MUTEX = threading.Lock()


def windows_only():
    if sys.platform != 'win32':
        raise RuntimeError('Physical CD burning requires Windows 10/11.')
    try:
        import pythoncom
        from win32com.client import Dispatch
        return pythoncom, Dispatch
    except ImportError as exc:
        raise RuntimeError('Install pywin32 to use Windows IMAPI2: ' + str(exc))


def error_detail(exc):
    args = getattr(exc, 'args', ())
    code = args[2][-1] if len(args) > 2 and isinstance(args[2],
                                                       tuple) and args[2] and isinstance(args[2][-1], int) else None
    if code is None and args and isinstance(args[0], int):
        code = args[0]
    return (f'0x{code & 0xffffffff:08X} · ' if code is not None else '') + str(exc)


def prepare_with_retry(fmt):
    for attempt in range(3):
        try:
            fmt.PrepareMedia()
            return
        except Exception as exc:
            # A newly inserted disc may still be spinning up or briefly locked.
            detail = error_detail(exc)
            if attempt == 2 or not any(c in detail.upper() for c in ('0XC0AA0205', '0XC0AA0207', '0XC0AA0210')):
                raise
            time.sleep(.8 * (attempt + 1))


def drives():
    pythoncom, Dispatch = windows_only()
    pythoncom.CoInitialize()
    try:
        master = Dispatch('IMAPI2.MsftDiscMaster2')
        result = []
        for i in range(int(master.Count)):
            did = master.Item(i)
            rec = Dispatch('IMAPI2.MsftDiscRecorder2')
            rec.InitializeDiscRecorder(did)
            name = ' '.join(str(x).strip() for x in (rec.VendorId, rec.ProductId) if str(x).strip())
            result.append({'id': str(did), 'name': name or str(did), 'index': i})
        return result
    finally:
        try:
            rec = None
            master = None
        except Exception:
            pass
        pythoncom.CoUninitialize()


# IMAPI2's data-format interface exposes media status and sector counts without
# opening an audio writing session. Use it ONLY for read-only inspection. It is
# never used to construct or write a data disc. Audio capacity remains provisional
# until the actual TAO/DAO writer is prepared after user confirmation.
MEDIA_FLAGS = {0x1: 'overwrite only', 0x2: 'blank', 0x4: 'appendable', 0x8: 'final session',
               0x400: 'damaged', 0x800: 'erase required', 0x1000: 'non-empty session',
               0x2000: 'write protected', 0x4000: 'finalized', 0x8000: 'unsupported media'}


def read_only_diagnose(device_id, mode='tao'):
    """Query media and recorder properties only; never PrepareMedia/ReleaseMedia."""
    label = 'DAO' if mode == 'dao' else 'TAO'
    result = {'device_id': str(device_id), 'mode': mode, 'platform': sys.platform,
              'drive_detected': False, 'prepared': False, 'writable': False,
              'capacity_estimated': True, 'capacity_source': 'IMAPI2 read-only data-sector count',
              'stages': [], 'recommendations': []}
    com, dispatch = windows_only()
    com.CoInitialize()
    rec = reader = writer = None

    def stage(name, ok, detail=''):
        result['stages'].append({'step': name, 'ok': bool(ok), 'detail': str(detail)})

    def read(name, fn, optional=False):
        # Retry transient readiness errors on *read-only* queries, not writer setup.
        for attempt in range(3):
            try:
                value = fn()
                stage(name, True, str(value) if isinstance(value, (str, int, bool)) else '')
                return value
            except Exception as exc:
                detail = error_detail(exc)
                if attempt < 2 and any(x in detail.upper() for x in ('0XC0AA0205', '0XC0AA0207', '0XC0AA0210')):
                    time.sleep(.5 * (attempt + 1))
                    continue
                stage(name, False, detail)
                if optional:
                    return None
                result['failed_operation'] = name
                result['error'] = detail
                raise

    def require(name, condition, detail):
        stage(name, condition, detail)
        if not condition:
            result['failed_operation'] = name
            result['error'] = detail
            raise RuntimeError(detail)
    try:
        rec = read('Create optical recorder', lambda: dispatch('IMAPI2.MsftDiscRecorder2'))
        read('Initialize optical recorder', lambda: rec.InitializeDiscRecorder(str(device_id)))
        result['drive_detected'] = True
        stage('Detected drive', True, ' '.join(str(getattr(rec, k, ''))
              for k in ('VendorId', 'ProductId')).strip())
        reader = read('Create read-only media inspector',
                      lambda: dispatch('IMAPI2.MsftDiscFormat2Data'))
        read('Assign inspection recorder', lambda: setattr(reader, 'Recorder', rec))
        media = read('Read physical media type', lambda: int(reader.CurrentPhysicalMediaType))
        result['media_type'] = media
        require('CD-R or CD-RW detected', media in (2, 3), {0: 'No media or unrecognized media',
                1: 'CD-ROM', 2: 'CD-R', 3: 'CD-RW'}.get(media, f'Not a writable CD (media type {media})'))
        flags = read('Read media status bits', lambda: int(reader.CurrentMediaStatus))
        result['media_status'] = flags
        text = ', '.join(name for bit, name in MEDIA_FLAGS.items() if flags & bit) or 'unknown'
        stage('Reported media status', True, f'0x{flags:04X} · {text}')
        physical = read('Physically blank (reported)', lambda: bool(
            reader.MediaPhysicallyBlank), optional=True)
        heuristic = read('Heuristically blank (reported)', lambda: bool(
            reader.MediaHeuristicallyBlank), optional=True)
        result.update(physically_blank=physical, heuristically_blank=heuristic)
        # Do not confuse an empty directory listing with an unused recording disc.
        # A blank status (or a positive physical check when status is unknown)
        # permits provisional planning, never bypasses the actual audio writer.
        blocked = flags & 0xfc00
        blank = not blocked and (bool(flags & 0x2) or (flags == 0 and physical is True))
        writer = read(f'Create {label} audio interface (support check only)', lambda: dispatch(
            'IMAPI2.MsftDiscFormat2RawCD' if mode == 'dao' else 'IMAPI2.MsftDiscFormat2TrackAtOnce'))
        # Query support without setting writer properties or locking media.
        supported = read(f'Check {label} recorder support',
                         lambda: bool(writer.IsRecorderSupported(rec)))
        result['recorder_supported'] = supported
        require(f'{label} recorder supported', supported, f'{label} support: {supported}')
        media_supported = read(f'Check {label} media support (reported)', lambda: bool(
            writer.IsCurrentMediaSupported(rec)), optional=True)
        result['audio_media_supported'] = media_supported
        # DAMAGED alone describes the data format. The audio interface has
        # its own media support check; PrepareMedia still validates the disc.
        audio_only = flags == 0x400 and media_supported is True
        require('Blank media check', blank or audio_only,
                f'{label} media support={media_supported}; data status=0x{flags:04X} ({text}); '
                f'physical blank={physical}, heuristic blank={heuristic}.')
        if audio_only:
            result['recommendations'].append(
                f'{label} accepts this CD for planning. Windows will verify it after confirmation.')
        if media_supported is False:
            stage(f'{label} media support reported by driver', False,
                  'Read-only blank check passed, but the audio interface reports unsupported. Not yet confirmed for recording.')
            result['recommendations'].append(f'{label} reports media unsupported, although the read-only inspector reports blank. The actual audio preparation call remains authoritative. ' + (
                'Try TAO if DAO is unsupported.' if mode == 'dao' else 'Retry with the disc reinserted if writing is rejected.'))
        free = read('Read free data sectors (planning estimate)',
                    lambda: int(reader.FreeSectorsOnMedia), optional=audio_only)
        total = read('Read total data sectors', lambda: int(
            reader.TotalSectorsOnMedia), optional=True)
        if audio_only and not (free and free > 0):
            free = total if total and total > 0 else 80 * 60 * 75
            result['capacity_source'] = 'Provisional total sectors' if total and total > 0 else 'Provisional 80-minute ceiling'
        require('Positive reported capacity', free > 0, f'{free} sectors reported')
        speeds = read('Read supported write speeds (data interface; indicative)', lambda: [
                      int(x) for x in reader.SupportedWriteSpeeds], optional=True) or []
        result.update(writable=True, available_sectors=free, total_sectors=total or free,
                      seconds=free / 75, total_seconds=(total or free) / 75, available_seconds=free / 75,
                      estimated_total_seconds=(total or free) / 75, existing_tracks=0, supported_speeds=speeds)
        stage('Read-only inspection complete', True,
              'No write reservation, preparation, finalization or erase was performed.')
        result['recommendations'].append(
            result['capacity_source'] + '. Capacity is a planning estimate. The audio writer checks its exact available sectors after final confirmation, before writing any track.')
    except Exception as exc:
        result.setdefault('error', error_detail(exc))
        result['recommendations'].append(
            'No writing attempted. Reinsert the disc and retry; compare the physical blank and media-status values. If Windows still reports non-blank, the application will not override the drive or erase the media.')
    finally:
        writer = reader = rec = None
        com.CoUninitialize()
    return result


def diagnose(device_id):
    return read_only_diagnose(device_id, 'tao')


def read_only_capacity(device_id, mode='tao'):
    result = read_only_diagnose(device_id, mode)
    if not result['writable']:
        raise RuntimeError('Read-only disc check: ' +
                           result.get('error', 'No writable capacity reported'))
    return result


def capacity(device_id):
    return read_only_capacity(device_id, 'tao')


# 588 stereo PCM frames per sector. Reserve 150 sectors per track,
# conservatively including the first track; IMAPI adds gaps between tracks.
# The drive's reported free sectors, not nominal disc size, are authoritative.
TAO_GAP_SECTORS = 150


def audio_sector_plan(wav_paths, free=None, existing_tracks=0):
    rows = []
    for path in wav_paths:
        with wave.open(str(path), 'rb') as f:
            if (f.getnchannels(), f.getsampwidth(), f.getframerate(), f.getcomptype()) != (2, 2, 44100, 'NONE'):
                raise RuntimeError('Bad CD-PCM format: ' + str(path))
            frames = f.getnframes()
            if frames <= 0:
                raise RuntimeError('Empty audio track: ' + str(path))
            sectors = (frames + 587) // 588
            rows.append({'frames': frames, 'seconds': frames / 44100, 'audio_sectors': sectors,
                         'required_sectors': max(300, sectors) + TAO_GAP_SECTORS})
    required = sum(r['required_sectors'] for r in rows)
    audio = sum(r['audio_sectors'] for r in rows)
    remaining = None if free is None else int(free) - required
    count_ok = 0 < len(rows) <= 99 - int(existing_tracks)
    return {'tracks': rows, 'track_count': len(rows), 'audio_seconds': sum(r['seconds'] for r in rows),
            'audio_sectors': audio, 'overhead_sectors': required - audio, 'required_sectors': required,
            'available_sectors': free, 'remaining_sectors': remaining, 'track_limit_ok': count_ok,
            'fits': remaining is not None and remaining >= 0 and count_ok}


def capacity_message(plan):
    if not plan['track_limit_ok']:
        return 'Audio CDs support at most 99 tracks including existing tracks.'
    short = max(0, -plan['remaining_sectors'])
    return f"Over capacity by {short / 75:.2f} seconds ({short:,} sectors). Remove a track or use a larger disc. Required {plan['required_sectors']:,}; available {plan['available_sectors']:,} sectors."


def _raw_pcm_stream(pythoncom, path):
    # IMAPI2 expects raw 44.1kHz 16bit stereo samples, NOT WAV RIFF headers.
    s = pythoncom.CreateStreamOnHGlobal()
    with wave.open(str(path), 'rb') as w:
        if (w.getnchannels(), w.getframerate(), w.getsampwidth(), w.getcomptype()) != (2, 44100, 2, 'NONE'):
            raise RuntimeError('Audio is not 44.1 kHz/16-bit/stereo PCM: ' + str(path))
        frames = w.getnframes()
        written = 0
        while True:
            b = w.readframes(44100)
            if not b:
                break
            s.Write(b)
            written += len(b)
        if written != frames * 4:
            raise RuntimeError('Truncated WAV: ' + str(path))
        # Align the raw stream to CD sectors and pad tracks shorter than 4 seconds.
        padding = max(300, (frames + 587) // 588) * 2352 - written
        if padding:
            s.Write(b'\0' * padding)
    s.Seek(0, 0)
    return s


def burn(device_id, wav_paths, progress=None, speed=0, eject=False, limit=0):
    """Perform IMAPI2 TAO recording; never report verification not actually completed."""
    if not wav_paths:
        raise RuntimeError('No audio tracks selected.')
    pythoncom, Dispatch = windows_only()
    with _MUTEX:
        if CURRENT['busy']:
            raise RuntimeError('Another CD burn is already running.')
        CURRENT.update(busy=True, cancel_requested=False)
    pythoncom.CoInitialize()
    writer = None
    recorder = None
    prepared = False
    stage = 'initialize drive'
    try:
        recorder = Dispatch('IMAPI2.MsftDiscRecorder2')
        recorder.InitializeDiscRecorder(device_id)
        writer = Dispatch('IMAPI2.MsftDiscFormat2TrackAtOnce')
        stage = 'configure audio-CD interface'
        writer.Recorder = recorder
        writer.ClientName = 'AVALONian CD Studio'
        # IMAPI2 defaults DoNotFinalizeMedia to False (finalize on release).
        # Setting this property triggered an unprepared-media error on tested hardware.
        plan = audio_sector_plan(wav_paths)
        if not plan["track_limit_ok"]:
            raise RuntimeError("Audio CD track limit exceeded.")
        if progress:
            progress(1, 'Preparing writable CD media')
        stage = 'prepare blank CD media'
        try:
            prepare_with_retry(writer)
        except Exception as exc:
            raise RuntimeError(
                'TAO writer rejected the disc at actual preparation (no audio tracks written). ' + error_detail(exc)) from exc
        prepared = True
        stage = 'read writable disc capacity'
        free = int(writer.FreeSectorsOnMedia)
        if int(writer.NumberOfExistingTracks) != 0:
            raise RuntimeError('Existing tracks detected after preparation. No audio written.')
        plan = audio_sector_plan(wav_paths, min(free, int(limit)) if limit else free)
        if not plan['fits']:
            raise RuntimeError('Pre-write capacity check blocked recording: ' +
                               capacity_message(plan))
        if speed:
            try:
                writer.SetWriteSpeed(int(speed), False)
            except Exception as e:
                raise RuntimeError('Drive does not support requested write speed: ' + str(e))
        if progress:
            progress(1, 'Locking optical drive and preparing CD')
        try:
            for index, path in enumerate(wav_paths):
                if CURRENT['cancel_requested']:
                    raise RuntimeError('Cancelled before next track. Disc may be unusable.')
                if progress:
                    progress(round(5 + index / len(wav_paths) * 90),
                             f'Writing audio track {index + 1}/{len(wav_paths)}')
                remaining = sum(r['required_sectors'] for r in plan['tracks'][index:])
                if int(writer.FreeSectorsOnMedia) < remaining:
                    raise RuntimeError(
                        'Drive reports insufficient remaining sectors before the next track; recording stopped.')
                stage = f'write track {index + 1}/{len(wav_paths)}'
                stream = _raw_pcm_stream(pythoncom, path)
                try:
                    writer.AddAudioTrack(stream)
                except Exception as exc:
                    raise RuntimeError(
                        f'Audio-CD write failed at track {index + 1} ({os.path.basename(str(path))}). Original IMAPI2 error: {exc}') from exc
                del stream
            if progress:
                progress(97, 'Finalizing audio CD')
        finally:
            # ReleaseMedia closes session when DoNotFinalizeMedia=False.
            if prepared:
                stage = 'finalize and release disc'
                writer.ReleaseMedia()
                prepared = False
        # Drop the writer and its recorder reference after ReleaseMedia, then eject
        # via a fresh recorder. Ejection is optional, never a failed audio burn.
        writer = None
        recorder = None
        ejected = False
        eject_warning = ''
        if eject:
            try:
                import time
                time.sleep(0.5)
                recorder = Dispatch('IMAPI2.MsftDiscRecorder2')
                recorder.InitializeDiscRecorder(device_id)
                recorder.EjectMedia()
                ejected = True
            except Exception as exc:
                eject_warning = 'CD finalized; tray did not eject. Eject manually. ' + str(exc)
        if progress:
            progress(100, 'Recording finalized. Post-burn readability not verified.')
        return {'recorded': True, 'finalized': True, 'verified': False, 'mode': 'Track-at-Once', 'zero_gap': False, 'ejected': ejected, 'eject_warning': eject_warning}
    finally:
        if prepared and writer is not None:
            try:
                writer.ReleaseMedia()
            except Exception:
                pass
        writer = None
        recorder = None
        CURRENT.update(busy=False, cancel_requested=False)
        pythoncom.CoUninitialize()


def request_cancel():
    # IMAPI2 cancellation while writing can render disc unusable; stop between tracks.
    if not CURRENT['busy']:
        return False
    CURRENT['cancel_requested'] = True
    return True
