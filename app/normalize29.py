"""Track loudness equalization using FFmpeg EBU R128 measurements and static gain."""
import json
import math
import re
import subprocess
import wave
from pathlib import Path

TARGET = -16.0
PEAK = -1.5


def signature(root, tracks, edits):
    result = {}
    for t in tracks:
        path = Path(root) / t['file']
        st = path.stat()
        result[t['id']] = {'path': str(path.resolve()), 'size': st.st_size,
                           'mtime_ns': st.st_mtime_ns, 'ranges': edits.get(t['id']) or []}
    return result


def measure(path, ffmpeg):
    r = subprocess.run([ffmpeg, '-nostdin', '-hide_banner', '-v', 'info', '-i', str(path), '-map', '0:a:0', '-af',
                       'loudnorm=I=-16:TP=-1.5:LRA=11:print_format=json', '-f', 'null', '-'], capture_output=True, text=True, timeout=600)
    if r.returncode:
        raise RuntimeError((r.stderr or 'Loudness measurement failed')[-600:])
    blocks = re.findall(r'\{[^{}]*"input_i"[^{}]*\}', r.stderr, re.S)
    if not blocks:
        raise RuntimeError('FFmpeg returned no loudness measurement')
    d = json.loads(blocks[-1])
    i = float(d['input_i'])
    tp = float(d['input_tp'])
    if not math.isfinite(i) or not math.isfinite(tp):
        raise ValueError('Silent or too short for a reliable loudness measurement')
    return {'lufs': i, 'peak': tp}


def plan(rows):
    # Common achievable target: never raise any track above peak ceiling.
    # A static gain preserves musical dynamics and playback length.
    if not rows:
        raise ValueError('No measurable tracks')
    target = min(TARGET, min(r['lufs'] + PEAK - r['peak'] for r in rows))
    target = math.floor(target * 100) / 100
    return target, [{**r, 'gain_db': round(target - r['lufs'], 2), 'after_lufs': round(target, 2)} for r in rows]


def apply_gain(path, output, gain, ffmpeg):
    gain = float(gain)
    if not math.isfinite(gain) or abs(gain) > 100:
        raise ValueError('Invalid gain')
    r = subprocess.run([ffmpeg, '-nostdin', '-v', 'error', '-y', '-i', str(path), '-af',
                       f'volume={gain:.4f}dB:precision=double', '-ac', '2', '-ar', '44100', '-c:a', 'pcm_s16le', str(output)], capture_output=True, text=True, timeout=600)
    if r.returncode:
        raise RuntimeError(r.stderr[-600:])
    with wave.open(str(path), 'rb') as a, wave.open(str(output), 'rb') as b:
        if a.getnframes() != b.getnframes() or (b.getframerate(), b.getnchannels(), b.getsampwidth()) != (44100, 2, 2):
            raise RuntimeError('Normalization changed audio length or format')
