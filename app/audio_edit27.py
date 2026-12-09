"""Non-destructive per-mix audio ranges, waveform and duration audit."""
import math
import subprocess
import wave
import array
import sys
import unicodedata
from pathlib import Path


def normalize(s):
    return ''.join(c for c in unicodedata.normalize('NFKC', str(s or '')).casefold() if c.isalnum())


def reference(track, artists, lookup=None):
    rid = track.get('recording_id')
    vid = track.get('youtube_id')
    matches = []
    for a in artists:
        for b in a.get('albums', []):
            for t in b.get('tracks', []):
                if ((rid and t.get('recording_id') == rid) or (vid and t.get('youtube_id') == vid and t.get('video_match_verified'))) and t.get('duration'):
                    matches.append((float(t['duration']), b.get(
                        'title', ''), t.get('recording_id', '')))
    if matches and max(x[0] for x in matches) - min(x[0] for x in matches) <= 1:
        return {'seconds': matches[0][0], 'source': 'Saved MusicBrainz album · ' + matches[0][1], 'confidence': 'linked recording'}
    if matches:
        return {'seconds': None, 'source': 'Conflicting release lengths', 'confidence': 'ambiguous'}
    if track.get('reference_duration'):
        return {'seconds': float(track['reference_duration']), 'source': 'MusicBrainz tracklist', 'confidence': 'linked recording'}
    if not lookup or not track.get('title') or not track.get('artist'):
        return {'seconds': None, 'source': 'No verified track length', 'confidence': 'unknown'}
    candidates = lookup(track)
    exact = [r for r in candidates if normalize(r.get('title')) == normalize(
        track['title']) and normalize(r.get('artist')) == normalize(track['artist']) and r.get('duration')]
    if exact and max(float(r['duration']) for r in exact) - min(float(r['duration']) for r in exact) <= 1:
        return {'seconds': float(exact[0]['duration']), 'source': 'MusicBrainz exact artist/title match', 'confidence': 'candidate — review version'}
    return {'seconds': None, 'source': 'Multiple versions or no exact match', 'confidence': 'ambiguous' if exact else 'unknown'}


def validate_ranges(ranges, duration):
    duration = float(duration)
    if not math.isfinite(duration) or duration <= 0:
        raise ValueError('Audio duration unavailable')
    if not isinstance(ranges, list) or not 1 <= len(ranges) <= 30:
        raise ValueError('Keep at least one audio range (maximum 30)')
    out = []
    last = 0
    for pair in ranges:
        if not isinstance(pair, list) or len(pair) != 2:
            raise ValueError('Invalid range')
        a, b = map(float, pair)
        if not all(map(math.isfinite, (a, b))) or a < 0 or a >= duration or b <= a or a < last - 0.000001 or b > duration + 0.015:
            raise ValueError('Ranges must be ordered and within the source audio')
        b = min(b, duration)
        out.append([round(a, 6), round(b, 6)])
        last = b
    if sum(b - a for a, b in out) < 0.1:
        raise ValueError('Keep at least 0.1 second of audio')
    return out


def duration_of(ranges): return sum(b - a for a, b in ranges)


def waveform(path, ffmpeg, duration):
    # Low-resolution stereo peaks for editing; exact output frames are measured during burn preflight.
    r = subprocess.run([ffmpeg, '-nostdin', '-v', 'error', '-i', str(path), '-vn', '-ac',
                       '2', '-ar', '8000', '-f', 's16le', 'pipe:1'], capture_output=True, timeout=180)
    if r.returncode:
        raise RuntimeError(r.stderr.decode(errors='replace')[-500:])
    samples = array.array('h')
    samples.frombytes(r.stdout)
    if sys.byteorder != 'little':
        samples.byteswap()
    n = len(samples) // 2
    if not n:
        raise RuntimeError('No audio samples')
    stride = max(1, math.ceil(n / 1600))
    peaks = []
    for i in range(0, n, stride):
        peaks.append(round(max(abs(x) for x in samples[2 * i:2 * min(n, i + stride)]) / 32768, 4))
    # Silence suggestion only: -45 dBFS, at least 0.25s, preserve 0.08s margin.
    threshold = 10**(-45 / 20)
    first = next((i for i, p in enumerate(peaks) if p > threshold), None)
    last = next((i for i in range(len(peaks) - 1, -1, -1) if peaks[i] > threshold), None)
    start = 0
    end = duration
    if first is not None:
        a = first * stride / 8000
        b = min(duration, (last + 1) * stride / 8000)
        if a >= .25:
            start = max(0, a - .08)
        if duration - b >= .25:
            end = min(duration, b + .08)
    return {'peaks': peaks, 'duration': duration, 'suggested': [round(start, 3), round(end, 3)], 'all_silent': first is None}


def render_pcm(src, dst, ranges, ffmpeg):
    # FFmpeg sample-accurate output at CD rate. Never overwrite the source.
    if Path(src).resolve() == Path(dst).resolve():
        raise ValueError('Source and output must differ')
    filters = ['[0:a]aresample=44100,aformat=sample_fmts=s16:channel_layouts=stereo,asplit=' + str(len(ranges)) + ''.join(
        '[s%d]' % i for i in range(len(ranges)))] if len(ranges) > 1 else ['[0:a]aresample=44100,aformat=sample_fmts=s16:channel_layouts=stereo[s0]']
    for i, (a, b) in enumerate(ranges):
        filters.append(
            f'[s{i}]atrim=start_sample={round(a * 44100)}:end_sample={round(b * 44100)},asetpts=PTS-STARTPTS[t{i}]')
    if len(ranges) > 1:
        filters.append(''.join('[t%d]' % i for i in range(len(ranges))) +
                       f'concat=n={len(ranges)}:v=0:a=1[out]')
        label = '[out]'
    else:
        label = '[t0]'
    r = subprocess.run([ffmpeg, '-nostdin', '-v', 'error', '-y', '-i', str(src), '-filter_complex', ';'.join(filters),
                       '-map', label, '-c:a', 'pcm_s16le', '-ar', '44100', '-ac', '2', str(dst)], capture_output=True, timeout=3600)
    if r.returncode:
        raise RuntimeError(r.stderr.decode(errors='replace')[-800:])
    with wave.open(str(dst), 'rb') as w:
        return w.getnframes() / w.getframerate()
