"""Durable mix quality control and minimal-footprint PCM rendering."""
import math
import subprocess
import wave
from pathlib import Path


def snapshot(root, mix, tracks, metadata=True):
    """An order-independent fingerprint of the current audio and mastering inputs."""
    edits = mix.get('audio_edits', {})
    result = {}
    for t in tracks:
        tid = t['id']
        path = Path(root) / (t.get('file') or '')
        try:
            st = path.stat()
            if not t.get('file') or not path.is_file():
                raise OSError('missing audio')
            row = {'size': st.st_size, 'mtime_ns': st.st_mtime_ns, 'file': str(
                t.get('file') or ''), 'ranges': edits.get(tid) or []}
        except OSError:
            row = {'missing': True, 'ranges': edits.get(tid) or []}
        if metadata:
            row['metadata'] = [t.get(k) for k in (
                'title', 'artist', 'recording_id', 'reference_duration', 'youtube_id')]
        result[tid] = row
    return result


def readiness(root, mix, tracks):
    ids = mix.get('tracks', [])
    sig = snapshot(root, mix, tracks)
    rows = mix.get('audio_qc210', {})
    current = bool(ids) and set(sig) == set(ids) and rows.get('signature') == sig
    reports = rows.get('rows', []) if current else []
    status = {r['id']: r for r in reports}
    pending = [i for i in ids if i not in status or status[i].get(
        'status') not in ('ok', 'accepted')]
    missing = [i for i in ids if i not in sig or sig[i].get('missing', False)]
    scan = 'not_scanned' if not current else 'review' if pending or missing else 'complete'
    norm = mix.get('audio_normalization') or {}
    normalization = False
    if ids and not missing and norm and set(norm.get('gains', {})) == set(ids):
        # Older normalization records contain absolute paths; compare size and
        # timestamps too, never assume a relocated file is the same recording.
        try:
            from normalize29 import signature
        except ImportError:
            from .normalize29 import signature
        try:
            normalization = signature(root, tracks, mix.get(
                'audio_edits', {})) == norm.get('signature')
        except OSError:
            pass
    return {'scan': scan, 'normalized': normalization, 'ready': bool(ids and scan == 'complete' and normalization and not missing), 'pending': len(pending), 'missing': len(missing), 'track_status': {i: ('missing' if i in missing else status.get(i, {}).get('status', 'not_scanned')) for i in ids}, 'stale': bool(rows and not current)}


def cd_pcm(path):
    try:
        with wave.open(str(path), 'rb') as w:
            return w.getnframes() > 0 and (w.getnchannels(), w.getsampwidth(), w.getframerate(), w.getcomptype()) == (2, 2, 44100, 'NONE')
    except (OSError, EOFError, wave.Error):
        return False


def render(src, dst, ranges, gain, ffmpeg, metadata=None):
    """Apply all trims and static gain in one FFmpeg pass, one output file."""
    if Path(src).resolve() == Path(dst).resolve():
        raise ValueError('Cannot render over open source')
    gain = float(gain or 0)
    if not math.isfinite(gain) or abs(gain) > 100:
        raise ValueError('Invalid gain')
    cmd = [ffmpeg, '-nostdin', '-hide_banner', '-v', 'error', '-y', '-i', str(src)]
    gain_filter = f'volume={gain:.6f}dB:precision=double'
    if ranges:
        base = '[0:a:0]aresample=44100,aformat=sample_fmts=fltp:channel_layouts=stereo'
        f = [base + (',asplit=' + str(len(ranges)) + ''.join('[s%d]' %
                     i for i in range(len(ranges))) if len(ranges) > 1 else '[s0]')]
        for i, (a, b) in enumerate(ranges):
            f.append(
                f'[s{i}]atrim=start_sample={round(a * 44100)}:end_sample={round(b * 44100)},asetpts=PTS-STARTPTS[t{i}]')
        if len(ranges) > 1:
            f.append(''.join('[t%d]' % i for i in range(len(ranges))) +
                     f'concat=n={len(ranges)}:v=0:a=1[joined]')
            label = '[joined]'
        else:
            label = '[t0]'
        f.append(label + gain_filter + '[out]')
        cmd += ['-filter_complex', ';'.join(f), '-map', '[out]']
    else:
        cmd += ['-map', '0:a:0', '-af', gain_filter]
    if metadata is not None:
        for key in ('title', 'artist', 'album'):
            cmd.extend(['-metadata', key + '=' + str(metadata.get(key) or '')])
    cmd += ['-vn', '-ac', '2', '-ar', '44100', '-c:a', 'pcm_s16le', str(dst)]
    r = subprocess.run(cmd, capture_output=True, text=True, timeout=3600)
    if r.returncode:
        raise RuntimeError(r.stderr[-800:])
    if not cd_pcm(dst):
        raise RuntimeError('Invalid PCM output')
    with wave.open(str(dst), 'rb') as w:
        frames = w.getnframes()
        if ranges and abs(frames - sum(round(b * 44100) - round(a * 44100) for a, b in ranges)) > 1:
            raise RuntimeError('Unexpected rendered sample count')
        if not ranges and cd_pcm(src):
            with wave.open(str(src), 'rb') as original:
                if frames != original.getnframes():
                    raise RuntimeError('Normalization changed audio length')
        return frames / 44100
