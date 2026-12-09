"""AVALONian CD Studio, local-only HTTP app. Python 3.10+."""
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import uuid
import wave
import webbrowser
import base64
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlparse, parse_qs
from urllib.parse import unquote
import mimetypes
import urllib.request
import urllib.error
try:
    from . import library211, mastering210, normalize29, audio_edit27, dao27, native_burner, artist_discovery, library_audit, discovery_feeds, music_sources23, artwork23, mix_library25
except ImportError:
    import library211
    import mastering210
    import normalize29
    import audio_edit27
    import dao27
    import native_burner
    import artist_discovery
    import library_audit
    import discovery_feeds
    import music_sources23
    import artwork23
    import mix_library25

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / 'Data'
MEDIA = DATA / 'Media'
EXPORTS = ROOT / 'Exports'
COVERS = DATA / 'Covers'
for p in (DATA, MEDIA, EXPORTS, COVERS):
    p.mkdir(parents=True, exist_ok=True)
DB = DATA / 'library.json'
ONLINE = DATA / 'Online Music Library'
ONLINE.mkdir(parents=True, exist_ok=True)
TRASH = DATA / 'Deleted Online Media'
TRASH.mkdir(parents=True, exist_ok=True)
YT_IMPORTS = ONLINE
CREATED = ONLINE  # Compatibility aliases; no separate sources
# Preserve historic imports from the prior release without moving existing files.
LEGACY_IMPORTS = DATA / 'YouTube Imports'
BUILTIN_SOURCES = [str(ONLINE.resolve())]
LEGACY_ROOTS = [DATA / 'YouTube Downloads', DATA / 'YouTube Imports', DATA / 'Created Albums']
LOCK = threading.RLock()
JOBS = {}
PREPARED_BURNS = {}
ACTIVE_FETCHES = set()
BURN_FLOW = threading.Lock()
MAX_BODY = 1024 * 1024 * 1024
SUPPORTED_MEDIA = {'.mp3', '.wav', '.flac', '.m4a', '.aac', '.ogg', '.opus', '.wma', '.mp4', '.webm', '.aiff', '.aif',
                   '.mkv', '.mov', '.m4v', '.mpg', '.mpeg', '.avi', '.alac', '.ape', '.ac3', '.mp2', '.mka', '.caf', '.wv', '.dsf', '.dff'}


UI_ASSETS = {
    '/ui/v22.js',
    '/ui/v22.css',
    '/ui/v23.js',
    '/ui/v23.css',
    '/ui/v24.js',
    '/ui/v26.js',
    '/ui/v26.css',
    '/ui/v27.js',
    '/ui/v27.css',
    '/ui/v28.js',
    '/ui/v28.css',
    '/ui/v29.js',
    '/ui/v29.css',
    '/ui/v210.js',
    '/ui/v210.css',
    '/ui/v211.js',
    '/ui/v211.css',
    '/ui/v212.js',
    '/ui/v212.css',
    '/ui/v213.js',
    '/ui/v213.css',
    '/ui/cover-placeholder.svg',
}


def uid(): return uuid.uuid4().hex[:12]


def mmss(sec):
    sec = round(sec or 0)
    return f'{sec // 60}:{sec % 60:02d}'


def secs(s):
    try:
        parts = str(s).split(':')
        return int(parts[0]) * 60 + int(parts[1]) if len(parts) == 2 else float(s)
    except (ValueError, IndexError, TypeError):
        return 0


def initial():
    first_mix = {
        'id': uid(),
        'title': 'AVALONian Mix',
        'number': '01',
        'subtitle': 'New Mix',
        'tracks': [],
    }
    return {
        'tracks': [],
        'albums': [first_mix],
        'current': None,
        'library_sources': BUILTIN_SOURCES.copy(),
        'youtube_ids': {},
        'artist_library': [],
        'preferences': {},
    }


def migrate(s):
    """Preserve old records and burn references; consolidate historical auto-created folders.

    Only files whose old paths are referenced by indexed entries are moved; destination
    collisions get unique names. User-managed folders elsewhere are not modified.
    """
    norm = lambda p: os.path.normcase(os.path.realpath(os.path.abspath(str(p)))).casefold()
    safe_name = lambda val: (re.sub(r'[<>:"/\\|?*\x00-\x1f]', '',
                             str(val)).strip('. ')[:90] or 'Untitled')
    s.setdefault('library_sources', [])
    s.setdefault('youtube_ids', {})
    s.setdefault('artist_library', [])
    s.setdefault('preferences', {})
    # Backups may contain previous install roots and repeated references. Never
    # register nested copies of our managed Online Music Library as new sources.

    def is_old_source(root):
        r = Path(str(root))
        return r.name in {'YouTube Downloads', 'YouTube Imports', 'Created Albums'} and r.parent.name == 'Data'

    def is_managed_alias(path):
        path = str(path).replace('\\', '/').casefold().rstrip('/')
        segments = path.split('/')
        if path.endswith('/online music library') or path.endswith('/youtube downloads') or path.endswith('/youtube imports') or path.endswith('/created albums'):
            return True
        return 'online music library' in segments or ('backups' in segments and 'data' in segments)
    new = []
    seen = set()
    for root in s['library_sources']:
        if not root or is_managed_alias(root):
            continue
        key = norm(root)
        # If a broad parent folder contains the managed library, exclude that
        # specific subtree during scans rather than adding duplicate source rows.
        if key not in seen:
            new.append(str(root))
            seen.add(key)
    new.append(str(ONLINE.resolve()))
    s['library_sources'] = new
    # When users copy Data into a new version's installation, rebase references
    # to managed masters already copied with Data, without touching old folders.
    for t in s.get('tracks', []):
        original_ref = t.get('source_path') or t.get('file') or ''
        marker = '/data/online music library/'
        normalized_ref = str(original_ref).replace('\\', '/')
        idx = normalized_ref.casefold().find(marker)
        if idx >= 0:
            relative = normalized_ref[idx + len(marker):]
            candidate = ONLINE.joinpath(*[part for part in relative.split('/') if part])
            try:
                if candidate.is_file() and candidate.resolve().is_relative_to(ONLINE.resolve()):
                    t['source_path'] = str(candidate.resolve())
                    t['file'] = str(candidate.relative_to(ROOT))
            except (OSError, ValueError):
                pass
    for t in s.get('tracks', []):
        old_file = t.get('source_path') or t.get('file') or ''
        if not old_file:
            continue
        original = Path(old_file)
        if not original.is_absolute():
            original = ROOT / original
        # An old library.json may reference the previous app installation. Use the
        # copy in this upgrade's Data directory rather than touching the old install.
        if not any(norm(original) == norm(r) or norm(original).startswith(norm(r) + os.sep) or (r.name in {'YouTube Downloads', 'YouTube Imports', 'Created Albums'} and r.parent.name == 'Data' and norm(original).startswith(norm(r) + os.sep)) for r in LEGACY_ROOTS):
            # Also support prior installation's absolute internal data paths.
            candidates = []
            for name in ('YouTube Downloads', 'YouTube Imports', 'Created Albums'):
                marker = os.sep + 'Data' + os.sep + name + os.sep
                if marker.casefold() in str(original).casefold():
                    tail = str(original).split(marker, 1)[-1]
                    candidates.append(DATA / name / tail)
            if not candidates:
                continue
            original = next((x for x in candidates if x.exists()), candidates[0])
        if original.is_file():
            # Files stay grouped under an artist if known; do not discard previous WAV masters.
            destdir = ONLINE / safe_name(t.get('artist') or 'Unsorted') / \
                safe_name(t.get('album') or 'Legacy Downloads')
            destdir.mkdir(parents=True, exist_ok=True)
            dest = destdir / original.name
            if dest.exists() and norm(dest) != norm(original):
                dest = destdir / (t['id'] + '-' + original.name)
            if norm(dest) != norm(original):
                shutil.move(str(original), str(dest))
            t['file'] = str(dest.relative_to(ROOT))
            t['source_path'] = str(dest.resolve())
            t['import_bucket'] = 'online'
    # Move any other pre-existing imported files, without deleting uncataloged media.
    for root in LEGACY_ROOTS:
        if not root.exists():
            continue
        for file in root.rglob('*'):
            if not file.is_file():
                continue
            sub = file.relative_to(root)
            folder = ONLINE / 'Legacy Imports' / root.name / sub.parent
            folder.mkdir(parents=True, exist_ok=True)
            dest = folder / file.name
            if dest.exists():
                dest = folder / (uid() + '-' + file.name)
            shutil.move(str(file), str(dest))
        # Empty historical source directories can be removed safely.
        for directory in sorted((x for x in root.rglob('*') if x.is_dir()), key=lambda x: len(x.parts), reverse=True):
            try:
                directory.rmdir()
            except OSError:
                pass
        try:
            root.rmdir()
        except OSError:
            pass
    originals = {'Original 01–05', 'Draft 06–10', 'Original Vol. 01–05',
                 'Updated Vol. 06–10', 'Vol 01-05', 'Vol 06-10'}
    in_mix = {tid for a in s.get('albums', []) for tid in a.get('tracks', [])}
    s['tracks'] = [t for t in s.get('tracks', []) if not (not t.get('file') and not t.get(
        'source_path') and t['id'] not in in_mix and (t.get('origin') in originals or t.get('old_volume')))]
    # Merge duplicate artist records by MusicBrainz ID; keep all selected albums.
    artists = {}
    for artist in s['artist_library']:
        aid = str(artist.get('id') or '').casefold()
        if not aid:
            continue
        if aid not in artists:
            artists[aid] = artist
            continue
        current = artists[aid]
        known = {a.get('id') for a in current.get('albums', [])}
        for record in artist.get('albums', []):
            if record.get('id') not in known:
                current.setdefault('albums', []).append(record)
                known.add(record.get('id'))
    s['artist_library'] = list(artists.values())
    # Idempotent catalog de-duplication across backup/restore cycles. Only collapse
    # exact canonical file paths and matching YouTube IDs, never name-only matches.
    existing = {}
    aliases = {}
    kept = []
    for track in s.get('tracks', []):
        fp = track.get('source_path') or track.get('file') or ''
        if fp and not Path(fp).is_absolute():
            fp = str(ROOT / fp)
        key = ('file', norm(fp)) if fp else (('yt', track.get('youtube_id'))
                                             if track.get('youtube_id') else ('id', track.get('id')))
        if key in existing:
            primary = existing[key]
            aliases[track['id']] = primary['id']
            for f in ('url', 'youtube_id', 'artist_album_id'):
                if not primary.get(f) and track.get(f):
                    primary[f] = track[f]
        else:
            existing[key] = track
            kept.append(track)
    s['tracks'] = kept
    if aliases:
        for mix in s.get('albums', []):
            mix['tracks'] = list(dict.fromkeys(aliases.get(t, t) for t in mix.get('tracks', [])))
        for artist in s['artist_library']:
            for rec in artist.get('albums', []):
                for t in rec.get('tracks', []):
                    if t.get('local_track_id') in aliases:
                        t['local_track_id'] = aliases[t['local_track_id']]
        for vid, tid in list(s['youtube_ids'].items()):
            s['youtube_ids'][vid] = aliases.get(tid, tid)
    s['migration_version'] = 20
    # Existing saved artists: don't expose all discovered albums as imported.
    for artist in s['artist_library']:
        artist.setdefault('albums', [])
        for a in artist['albums']:
            a.setdefault('imported', False)
    mix_library25.clean_mix_tracks(s)
    return s


def load():
    if DB.exists():
        try:
            raw = json.loads(DB.read_text(encoding='utf-8'))
            for version in ('18', '25', '27', '28', '210', '211', '212'):
                backup = DB.with_name(f'library.backup_before_v{version}.json')
                if not backup.exists():
                    shutil.copy2(DB, backup)
            s = migrate(raw)
            save(s)
            return s
        except Exception as e:
            raise RuntimeError(
                'Existing music library could not be upgraded safely; original database preserved: ' + str(e)) from e
    x = initial()
    x['current'] = x['albums'][0]['id']
    save(x)
    return x


def save(s):
    t = DB.with_suffix('.tmp')
    t.write_text(json.dumps(s, ensure_ascii=False, indent=2), encoding='utf-8')
    os.replace(t, DB)


STATE = load()


def preserve_backup(reason):
    """Backup the database before deliberate destructive catalog changes."""
    if DB.exists():
        folder = DATA / 'Backups'
        folder.mkdir(exist_ok=True)
        dest = folder / ('library-' + time.strftime('%Y%m%d-%H%M%S') + '-' + uid() + '.json')
        shutil.copy2(DB, dest)
        return str(dest)
    return ''


def online_media_path(track):
    """Only permit moving files actually inside app-owned Online Music Library."""
    v = track.get('source_path') or track.get('file') or ''
    if not v:
        return None
    p = Path(v)
    if not p.is_absolute():
        p = ROOT / p
    p = p.resolve()
    try:
        p.relative_to(ONLINE.resolve())
    except ValueError:
        return None
    return p if p.is_file() else None


def remove_online_track(state, track_id, remove_file=False):
    track = next((t for t in state['tracks'] if t['id'] == track_id), None)
    if not track:
        raise ValueError('Catalog track does not exist.')
    p = online_media_path(track)
    if remove_file and not p:
        raise ValueError(
            'Can only delete app-owned Online Music Library media. Local source files will never be deleted.')
    archived = ''
    if remove_file and p:
        dest = TRASH / (uid() + '-' + p.name)
        shutil.move(str(p), str(dest))
        archived = str(dest)
    for a in state.get('albums', []):
        a['tracks'] = [x for x in a.get('tracks', []) if x != track_id]
    for artist in state.get('artist_library', []):
        for album in artist.get('albums', []):
            for t in album.get('tracks', []):
                if t.get('local_track_id') == track_id:
                    t.pop('local_track_id', None)
    state['tracks'] = [t for t in state['tracks'] if t['id'] != track_id]
    vid = track.get('youtube_id')
    if vid:
        state.setdefault('youtube_ids', {}).pop(vid, None)
    return archived


def which_ffmpeg():
    exe = shutil.which('ffmpeg')
    if exe:
        return exe
    try:
        import imageio_ffmpeg
        return imageio_ffmpeg.get_ffmpeg_exe()
    except Exception:
        return None


def wavlen(p):
    with wave.open(str(p), 'rb') as w:
        return w.getnframes() / w.getframerate()


def convert(src, dst):
    exe = which_ffmpeg()
    if not exe:
        raise RuntimeError('FFmpeg unavailable. Re-run START.bat to install components.')
    dst = Path(dst)
    # Decode beside the destination so a failed import cannot truncate an existing master.
    with tempfile.NamedTemporaryFile(dir=dst.parent, suffix='.wav', delete=False) as stage:
        staged = Path(stage.name)
    try:
        cmd = [exe, '-nostdin', '-hide_banner', '-loglevel', 'error', '-y', '-i', str(src), '-vn',
               '-ac', '2', '-ar', '44100', '-c:a', 'pcm_s16le', str(staged)]
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=3600)
        if r.returncode:
            raise RuntimeError((r.stderr or 'FFmpeg conversion failed')[-900:])
        if not mastering210.cd_pcm(staged):
            raise RuntimeError('Conversion produced no usable CD audio.')
        duration = wavlen(staged)
        os.replace(staged, dst)
        return duration
    finally:
        staged.unlink(missing_ok=True)


def probe_duration(path):
    path = Path(path)
    if path.suffix.lower() == '.wav':
        try:
            return wavlen(path)
        except Exception:
            pass
    exe = which_ffmpeg()
    if not exe:
        return 0
    try:
        r = subprocess.run([exe, '-hide_banner', '-i', str(path)],
                           capture_output=True, text=True, errors='replace', timeout=12)
        m = re.search(r'Duration:\s*(\d+):(\d+):(\d+(?:\.\d+)?)', r.stderr)
        if m:
            return 3600 * int(m.group(1)) + 60 * int(m.group(2)) + float(m.group(3))
    except Exception:
        pass
    return 0


def parse_trackname(path):
    """Conservative filename fallback. Never guess artist from ambiguous filenames."""
    name = Path(path).stem
    name = re.sub(r'^\s*\d{1,3}[ ._\-]+', '', name).strip()
    if ' - ' in name:
        artist, title = name.split(' - ', 1)
        if artist.strip() and title.strip():
            return artist.strip()[:200], title.strip()[:200]
    return '', name[:200]


def clean_artist_folder(name):
    return re.sub(r'(?i)\s*[-–]\s*discography.*$', '', name).strip()[:200]


def youtube_id(url):
    u = urlparse(url or '')
    h = (u.hostname or '').lower()
    if h == 'youtu.be':
        return u.path.strip('/').split('/')[0]
    if h in ('www.youtube.com', 'youtube.com', 'm.youtube.com', 'music.youtube.com'):
        if u.path == '/watch':
            return parse_qs(u.query).get('v', [''])[0]
        if u.path.startswith('/shorts/') or u.path.startswith('/live/'):
            return u.path.split('/')[2]
    return ''


def duplicate_match(title, artist, duration, exclude_id=''):
    def clean(v): return re.sub(r'[^a-z0-9]+', '', str(v or '').casefold())
    a, b = clean(artist), clean(title)
    if not a or not b:
        return []
    with LOCK:
        return [{'id': t['id'], 'title': t['title'], 'artist': t['artist'], 'file': t.get('file', '')}
                for t in STATE['tracks'] if t['id'] != exclude_id and clean(t.get('artist')) == a and clean(t.get('title')) == b
                and (not duration or not t.get('duration') or abs(float(duration) - float(t['duration'])) < 8)][:5]


def tagged_track(path):
    """Read embedded tags first; filename and parent folder are fallbacks only.
    MP3/FLAC/MP4/M4A/OGG/WMA/AIFF are handled by Mutagen when supported.
    """
    artist, title = parse_trackname(path)
    album = ''
    source = 'filename' if artist else 'filename (title only)'
    length = 0
    try:
        from mutagen import File
        audio = File(str(path), easy=True)
        if audio:
            info = getattr(audio, 'info', None)
            length = float(getattr(info, 'length', 0) or 0)

            def one(keys):
                for k in keys:
                    value = audio.get(k)
                    if value:
                        if isinstance(value, list):
                            value = value[0]
                        if isinstance(value, bytes):
                            value = value.decode('utf-8', 'replace')
                        return str(value).strip()
                return ''
            tagged_title = one(['title', 'TITLE', '©nam'])
            tagged_artist = one(['artist', 'albumartist', 'ARTIST', '©ART'])
            album = one(['album', 'ALBUM', '©alb'])[:200]
            if tagged_title:
                title = tagged_title[:200]
                source = 'embedded tags'
            if tagged_artist:
                artist = tagged_artist[:200]
                source = 'embedded tags'
            # Repair unmistakably reversed title/artist tags where the actual
            # filename explicitly says 'Artist - Title'. Otherwise honor tags.
            fallback_artist, fallback_title = parse_trackname(path)
            if (fallback_artist and tagged_artist and tagged_title and
                tagged_artist.casefold() == fallback_title.casefold() and
                    tagged_title.casefold() == fallback_artist.casefold()):
                artist, title = fallback_artist, fallback_title
                source = 'corrected reversed tags'
    except Exception:
        pass
    if not artist:
        # Conservative recovery: Artist / Album / Track, but NOT compilation albums.
        parent = Path(path).parent
        candidate = parent.parent.name if album else ''
        if (candidate and candidate.lower() not in {'music', 'albums', 'compilations', 'various artists', 'downloads', 'now thats what i call music'}
            and not re.search(r'(?i)discography|now that.?s what i call|\b(various|compilation|soundtrack)\b|^[a-z]:$', candidate)
                and not re.search(r'(?i)^(cd|disc|disk)\s*\d+$', candidate)):
            artist = clean_artist_folder(candidate)
            source = 'folder inferred · verify'
    if not artist:
        source = 'missing artist · edit to correct'
    return artist, title, length, source, album


def canonical_path(path):
    try:
        return os.path.normcase(str(Path(path).resolve())).casefold()
    except (ValueError, OSError):
        return str(path).replace('\\', '/').casefold()


def media_priority(path):
    # Prefer independently tagged/lossless audio over a video container with the same basename.
    priority = {'.flac': 0, '.wav': 1, '.m4a': 2, '.mp3': 3, '.opus': 4, '.ogg': 5, '.aac': 6, '.wma': 7,
                '.aiff': 8, '.aif': 8, '.ape': 9, '.alac': 9, '.wv': 10, '.mp4': 20, '.mkv': 21, '.webm': 22, '.mov': 23, '.avi': 24, '.m4v': 25}
    return priority.get(Path(path).suffix.lower(), 12)


def duplicate_media_group_key(path):
    # File siblings named "Track.mp3" / "Track.mp4" represent the same recording.
    # Only compare within the SAME exact directory and stem.
    path = Path(path)
    return (canonical_path(path.parent), path.stem.casefold())


def dedupe_scanned_paths(paths):
    best = {}
    for path in paths:
        key = duplicate_media_group_key(path)
        if key not in best or media_priority(path) < media_priority(best[key]):
            best[key] = path
    return sorted(best.values(), key=lambda p: str(p).casefold())


def normalize_existing_catalog(state):
    """Collapse duplicate indexing records, remapping album references before discarding duplicate entries."""
    chosen = {}
    redirects = {}
    remove = set()
    for t in state.get('tracks', []):
        path = t.get('source_path')
        if not path:
            continue
        key = canonical_path(path)
        if key not in chosen:
            chosen[key] = t
            continue
        keep = chosen[key]
        # Keep the track with important manual metadata or burn references; otherwise first record.
        if t.get('manual_metadata') and not keep.get('manual_metadata'):
            keep, t = t, keep
            chosen[key] = keep
        redirects[t['id']] = keep['id']
        remove.add(t['id'])
    # Collapse matching .mp4+.mp3 siblings ONLY for catalog imports.
    groups = {}
    for t in state.get('tracks', []):
        if t['id'] in remove or not t.get('source_path') or t.get('youtube_id'):
            continue
        key = duplicate_media_group_key(t['source_path'])
        if key not in groups:
            groups[key] = t
            continue
        other = groups[key]
        if media_priority(t['source_path']) < media_priority(other['source_path']):
            winner, loser = t, other
            groups[key] = winner
        else:
            winner, loser = other, t
        if winner.get('manual_metadata') is False and loser.get('manual_metadata'):
            for k in ('artist', 'title', 'album', 'metadata_source'):
                if loser.get(k):
                    winner[k] = loser[k]
            winner['manual_metadata'] = True
        redirects[loser['id']] = winner['id']
        remove.add(loser['id'])
    if not remove:
        return 0
    for a in state.get('albums', []):
        ids = []
        for tid in a.get('tracks', []):
            while tid in redirects:
                tid = redirects[tid]
            if tid not in ids:
                ids.append(tid)
        a['tracks'] = ids
    state['tracks'] = [t for t in state['tracks'] if t['id'] not in remove]
    return len(remove)


def do_scan(jid, folder):
    try:
        update_job(jid, status='running', message='Indexing folders…')
        root = Path(folder).expanduser().resolve(strict=True)
        if not root.is_dir():
            raise ValueError('Choose a folder, not a file.')
        paths = []
        for walkbase, dirs, names in os.walk(root):
            dirs[:] = [d for d in dirs if d not in {'.git', '.venv', 'node_modules', '$RECYCLE.BIN', 'Backups', 'backup', 'Deleted Online Media', '__pycache__'}
                       and not (Path(walkbase) / d).resolve().is_relative_to(DATA / 'Backups')
                       and not ((Path(walkbase) / d).resolve().is_relative_to(ONLINE)
                                and d.casefold() == 'online music library')]
            for name in names:
                path = Path(walkbase) / name
                if (path.suffix.lower() in SUPPORTED_MEDIA and not path.resolve().is_relative_to(DATA / 'Backups')
                        and not path.resolve().is_relative_to(TRASH)):
                    paths.append(path)
            if len(paths) > 100000:
                raise ValueError('Library exceeds 100,000 files. Select a narrower folder.')
        paths = dedupe_scanned_paths(paths)
        with LOCK:
            normalize_existing_catalog(STATE)
            existing = {canonical_path(t['source_path'])                        : t for t in STATE['tracks'] if t.get('source_path')}
        added = updated = 0
        for i, path in enumerate(paths):
            key = canonical_path(path)
            artist, title, duration, source, album = tagged_track(path)
            # Fast metadata reading for large libraries; probe only for missing durations
            # on videos (which may lack tag length). Duration is optional until export.
            if not duration and path.suffix.lower() in {'.mp4', '.mkv', '.mov', '.webm', '.m4v'}:
                duration = probe_duration(path)
            with LOCK:
                if key in existing:
                    t = existing[key]
                    t['file'] = str(path)
                    t['status'] = 'ready'
                    t['duration'] = duration or t.get('duration', 0)
                    if not (t.get('manual_metadata') or t.get('youtube_id') or t.get('recording_id') or t.get('import_bucket') == 'online'):
                        t['album'] = album or t.get('album', '')
                    if not (t.get('manual_metadata') or t.get('youtube_id') or t.get('recording_id') or t.get('import_bucket') == 'online'):
                        t.update(title=title, artist=artist, album=album, metadata_source=source)
                    updated += 1
                else:
                    t = {'id': uid(), 'title': title, 'artist': artist, 'duration': duration, 'url': '',
                         'file': str(path), 'source_path': str(path), 'status': 'ready',
                         'origin': 'Folder import', 'album': album, 'metadata_source': source}
                    STATE['tracks'].append(t)
                    existing[key] = t
                    added += 1
                if i % 300 == 0:
                    save(STATE)
            if i % 75 == 0:
                update_job(jid, progress=round((i + 1) / max(len(paths), 1) * 100),
                           message=f'Indexing {i + 1:,}/{len(paths):,} media files…')
        with LOCK:
            sources = STATE.setdefault('library_sources', [])
            if str(root).casefold() not in [x.casefold() for x in sources]:
                sources.append(str(root))
            STATE['catalog_folder'] = str(root)
            normalize_existing_catalog(STATE)
            save(STATE)
        update_job(jid, status='done',
                   message=f'Catalog indexed: {added:,} added, {updated:,} updated.', progress=100, path=str(root))
    except Exception as e:
        update_job(jid, status='error', message=str(e))


def source_for(path, roots):
    p = str(path).replace('\\', '/').casefold()
    for root in sorted(roots, key=len, reverse=True):
        r = str(root).replace('\\', '/').rstrip('/').casefold()
        if p.startswith(r + '/'):
            return root
    return ''


def album_art(track_id):
    with LOCK:
        track = next((t.copy() for t in STATE['tracks'] if t['id'] == track_id), None)
    if not track:
        return None
    src = Path(track.get('source_path') or track.get('file') or '')
    if not src.is_absolute():
        src = ROOT / src
    if not src.is_file():
        return None
    directory = src.parent
    cache = COVERS / (track_id + '.jpg')
    for ext in ('.jpg', '.png', '.webp'):
        if cache.with_suffix(ext).is_file():
            return cache.with_suffix(ext)
    for name in ('cover.jpg', 'folder.jpg', 'front.jpg', 'album.jpg', 'cover.jpeg', 'folder.jpeg', 'front.png', 'cover.png', 'folder.png'):
        candidate = directory / name
        if candidate.is_file():
            return candidate
    try:
        for candidate in directory.iterdir():
            if candidate.is_file() and candidate.suffix.lower() in ('.jpg', '.jpeg', '.png', '.webp') and candidate.stem.casefold() in ('cover', 'folder', 'front', 'album', 'artwork'):
                return candidate
    except OSError:
        pass
    # Some music collections store artwork as embedded tags.
    try:
        from mutagen import File
        audio = File(str(src), easy=False)
        art = None
        tags = getattr(audio, 'tags', None)
        if tags:
            apic = tags.getall('APIC') if hasattr(tags, 'getall') else []
            if apic:
                art = apic[0].data
            if not art:
                for key in ('covr', 'metadata_block_picture'):
                    if key in tags:
                        val = tags[key][0]
                        if key == 'covr':
                            art = bytes(val)
                        else:
                            import base64
                            from mutagen.flac import Picture
                            art = Picture(base64.b64decode(val)).data
                        break
        if not art and hasattr(audio, 'pictures') and audio.pictures:
            art = audio.pictures[0].data
        if art and len(art) < 12 * 1024 * 1024:
            # Keep original format when embedded artwork is PNG.
            if art.startswith(b'\x89PNG'):
                cache = cache.with_suffix('.png')
            elif art[:4] == b'RIFF' and art[8:12] == b'WEBP':
                cache = cache.with_suffix('.webp')
            cache.write_bytes(art)
            return cache
    except Exception:
        pass
    group_id = track.get('artist_album_id')
    if group_id:
        return artist_cover_path(group_id)
    return None

# Cover Art Archive metadata cover retrieval. Cached under Data/Covers and served locally.
# Original music sources are never modified. A failed remote cover is never fabricated.


def artist_cover_path(release_group_id, fallback_url=''):
    if not re.fullmatch(r'[a-fA-F0-9]{8}(?:-[a-fA-F0-9]{4}){3}-[a-fA-F0-9]{12}', str(release_group_id)):
        return None
    with LOCK:
        group = next((b for a in STATE.get('artist_library', []) for b in a.get('albums', [])
                      if b.get('id') == release_group_id and b.get('imported')), None)
    group = group or {}  # discovery covers also work before importing the album
    stem = 'artist-' + release_group_id
    for suffix in ('.jpg', '.png', '.webp'):
        cached = COVERS / (stem + suffix)
        if cached.is_file() and cached.stat().st_size > 1000:
            return cached
    miss = COVERS / (stem + '.missing')
    if miss.exists() and time.time() - miss.stat().st_mtime < 3600:
        return None
    import urllib.request
    import urllib.error
    urls = []
    original = group.get('artwork') or fallback_url or ''
    if original.startswith('https://coverartarchive.org/'):
        urls.append(original)
    urls.append('https://coverartarchive.org/release-group/' + release_group_id + '/front-250')
    # Many releases have cover art but their release group is missing a front-cover mapping.
    # Query the selected release referenced by the imported MusicBrainz tracklist.
    rel = next((t.get('release_id') for t in group.get('tracks', []) if t.get('release_id')), None)
    if rel:
        urls.append('https://coverartarchive.org/release/' + rel + '/front-250')
    urls = list(dict.fromkeys(urls))
    i = 0
    while i < len(urls):
        url = urls[i]
        i += 1
        try:
            request = urllib.request.Request(url, headers={
                                             'User-Agent': 'AVALONianCDStudio/1.9 (artist album artwork)', 'Accept': 'image/jpeg,image/png,image/webp'})
            with urllib.request.urlopen(request, timeout=9) as response:
                typ = response.headers.get('Content-Type', '').split(';')[0]
                if typ not in ('image/jpeg', 'image/png', 'image/webp'):
                    continue
                if int(response.headers.get('Content-Length') or 0) > 5_000_000:
                    continue
                raw = response.read(5_000_001)
            if len(raw) < 1000 or len(raw) > 5_000_000:
                continue
            ext = {'image/jpeg': '.jpg', 'image/png': '.png', 'image/webp': '.webp'}[typ]
            dest = COVERS / (stem + ext)
            tmp = dest.with_suffix('.' + uid() + '.tmp')
            tmp.write_bytes(raw)
            tmp.replace(dest)
            miss.unlink(missing_ok=True)
            return dest
        except (OSError, urllib.error.URLError, TimeoutError, ValueError):
            if i == len(urls) and not rel:
                try:
                    releases = artist_discovery.get(
                        'release-group/' + release_group_id, {'inc': 'releases'}).get('releases', [])
                    official = sorted(releases, key=lambda r: (
                        r.get('status') != 'Official', r.get('date') or '9999'))
                    for r in official[:2]:
                        rid = r.get('id', '')
                        if re.fullmatch(r'[a-fA-F0-9]{8}(?:-[a-fA-F0-9]{4}){3}-[a-fA-F0-9]{12}', rid):
                            urls.append('https://coverartarchive.org/release/' + rid + '/front-250')
                except Exception:
                    pass
                rel = 'attempted'
            continue
    try:
        miss.touch()
    except OSError:
        pass
    return None


def choose_folder():
    if sys.platform != 'win32':
        raise RuntimeError(
            'Windows folder dialog is available on Windows. Enter the folder path manually here.')
    from tkinter import Tk, filedialog
    root = Tk()
    root.withdraw()
    root.attributes('-topmost', True)
    try:
        return filedialog.askdirectory(parent=root, title='Select AVALONian media catalog folder', mustexist=True)
    finally:
        root.destroy()


def launch_player():
    if sys.platform != 'win32':
        raise RuntimeError('Open Media Player is supported only on Windows.')
    candidates = []
    sysroot = Path(os.environ.get('SystemRoot', r'C:\Windows'))
    candidates += [sysroot / 'System32' / 'wmplayer.exe', sysroot / 'SysWOW64' / 'wmplayer.exe']
    pf = os.environ.get('ProgramFiles', r'C:\Program Files')
    pf86 = os.environ.get('ProgramFiles(x86)', r'C:\Program Files (x86)')
    candidates += [Path(pf) / 'Windows Media Player' / 'wmplayer.exe',
                   Path(pf86) / 'Windows Media Player' / 'wmplayer.exe']
    detected = shutil.which('wmplayer.exe')
    if detected:
        candidates.insert(0, Path(detected))
    errors = []
    for exe in candidates:
        if exe.is_file():
            try:
                subprocess.Popen([str(exe)], close_fds=True)
                return {'ok': True, 'program': str(exe)}
            except OSError as exc:
                errors.append(str(exc))
    raise RuntimeError('Windows Media Player Legacy was not found. Install/enable it under Settings → Apps → Optional features → Windows Media Player Legacy. ' +
                       (' '.join(errors) if errors else ''))


def yt_host(url):
    u = urlparse(url)
    h = (u.hostname or '').lower()
    return u.scheme == 'https' and (h in ('youtube.com', 'www.youtube.com', 'm.youtube.com', 'music.youtube.com', 'youtu.be', 'www.youtube-nocookie.com'))


def youtube_search(term, mode='artist'):
    """Search only; yt-dlp may fail when YouTube changes their endpoints."""
    term = str(term).strip()[:120]
    if len(term) < 2:
        raise ValueError('Enter an artist or search phrase (at least two characters).')
    try:
        import yt_dlp
    except ImportError:
        raise RuntimeError('yt-dlp not installed; restart with START.bat.')
    query = (term + ' official music') if mode == 'artist' else term
    opts = {'quiet': True, 'no_warnings': True, 'extract_flat': 'in_playlist', 'skip_download': True,
            'ignoreerrors': True, 'socket_timeout': 18, 'retries': 1, 'noplaylist': False}
    with yt_dlp.YoutubeDL(opts) as ydl:
        data = ydl.extract_info('ytsearch30:' + query, download=False)
    results = []
    seen = set()
    for entry in (data or {}).get('entries', []):
        if not isinstance(entry, dict):
            continue
        vid = str(entry.get('id') or youtube_id(entry.get('url', '')))
        if not re.fullmatch(r'[a-zA-Z0-9_-]{11}', vid) or vid in seen:
            continue
        seen.add(vid)
        channel = str(entry.get('channel') or entry.get('uploader') or '')
        title = str(entry.get('title') or 'Untitled video')
        duration = entry.get('duration')
        try:
            duration = float(duration or 0)
        except (ValueError, TypeError):
            duration = 0
        match = str(term).casefold() in channel.casefold() and bool(channel)
        with LOCK:
            existing = next((t for t in STATE['tracks'] if t.get(
                'youtube_id') == vid or youtube_id(t.get('url')) == vid), None)
        results.append({'id': vid, 'url': 'https://www.youtube.com/watch?v=' + vid,
                        'title': title[:200], 'channel': channel[:160], 'duration': duration,
                        'thumbnail': 'https://i.ytimg.com/vi/' + vid + '/mqdefault.jpg',
                        'artist_match': match, 'imported': bool(existing), 'track_id': existing['id'] if existing else ''})
    # Artist channel matches are ranked first, with other results visible as alternatives.
    if mode == 'artist':
        results.sort(key=lambda r: (not r['artist_match'], r['title'].casefold()))
    return results


def update_job(jid, **kw):
    with LOCK:
        JOBS[jid].update(kw)


def do_fetch(jid, trackid, report=None):
    if report is None:
        def report(**fields):
            update_job(jid, **fields)
    acquired = False
    folder = None
    try:
        with LOCK:
            t = next(x.copy() for x in STATE['tracks'] if x['id'] == trackid)
            if t.get('file') and (ROOT / t['file']).is_file():
                report(status='done', message='Existing audio master reused.', progress=100)
                return
            if trackid in ACTIVE_FETCHES:
                report(status='error', message='This track is already downloading. Wait for the existing job.')
                return
            ACTIVE_FETCHES.add(trackid)
            acquired = True
        if not yt_host(t['url']):
            raise ValueError('Enter a valid HTTPS YouTube video link.')
        try:
            import yt_dlp
        except ImportError:
            raise RuntimeError('yt-dlp is not installed; run START.bat again.')
        report(status='running', message='Downloading audio (if available)…')
        folder = MEDIA / ('download_' + uid())
        folder.mkdir()
        opts = {'format': 'bestaudio/best', 'outtmpl': str(folder / 'track.%(ext)s'), 'noplaylist': True,
                'ffmpeg_location': which_ffmpeg(),
                'quiet': True, 'no_warnings': True, 'retries': 3, 'socket_timeout': 25}
        with yt_dlp.YoutubeDL(opts) as dl:
            info = dl.extract_info(t['url'], download=True)
        if isinstance(info, dict):
            with LOCK:
                track = next(x for x in STATE['tracks'] if x['id'] == trackid)
                track['youtube_id'] = youtube_id(track.get('url')) or track.get('youtube_id', '')
                mix_library25.clean_track(track, info, STATE.get('artist_library', []))
                t = track.copy()  # use normalized metadata for destination filename too
                save(STATE)
        sources = [p for p in folder.iterdir() if p.is_file() and not p.name.endswith('.part')]
        if not sources:
            raise RuntimeError('No audio file was returned from YouTube.')
        report(message='Converting to CD-quality WAV…')
        destfolder = ONLINE / safe(str(t.get('artist') or 'Unsorted')) / \
            safe(str(t.get('album') or 'Singles'))
        destfolder.mkdir(parents=True, exist_ok=True)
        dest = destfolder / (safe(str(t.get('artist') or 'Artist')) + ' - ' +
                             safe(str(t.get('title') or trackid)) + ' [' + trackid + '].wav')
        dur = convert(sources[0], dest)
        # Place a cached official album cover beside downloaded album audio, if available.
        if t.get('artist_album_id'):
            cover = artist_cover_path(t['artist_album_id'])
            if cover and not (destfolder / 'folder.jpg').exists():
                try:
                    shutil.copy2(cover, destfolder / ('folder' + cover.suffix))
                except OSError:
                    pass
        shutil.rmtree(folder, ignore_errors=True)
        with LOCK:
            track = next(x for x in STATE['tracks'] if x['id'] == trackid)
            track.update(file=str(dest.relative_to(ROOT)), source_path=str(
                dest.resolve()), duration=dur, status='ready', import_bucket='online')
            if youtube_id(track.get('url')):
                STATE.setdefault('youtube_ids', {})[youtube_id(track['url'])] = trackid
            save(STATE)
        report(status='done', message='Saved under All Sources / Online Music Library', progress=100)
    except Exception as e:
        with LOCK:
            failed = next((x for x in STATE['tracks'] if x['id'] == trackid), None)
            if failed:
                failed['status'] = 'error'
                save(STATE)
        report(status='error', message=str(e))
    finally:
        if folder is not None:
            shutil.rmtree(folder, ignore_errors=True)
        if acquired:
            with LOCK:
                ACTIVE_FETCHES.discard(trackid)


def do_bulk(jid, ids):
    failures = []
    for i, trackid in enumerate(ids, 1):
        def report(**fields):
            detail = fields.get('message', '')
            if fields.get('status') == 'error':
                failures.append(f'{i}: {detail[:110]}')
            progress = round(((i - 1) + fields.get('progress', 0) / 100) * 100 / len(ids))
            update_job(jid, status='running',
                       message=f'YouTube {i}/{len(ids)} · {detail}', progress=min(progress, 99))
        report(message='Starting download')
        do_fetch(jid, trackid, report)
    message = f'Processed {len(ids)} videos; {len(failures)} failed.'
    if failures:
        message += ' First error: ' + failures[0]
    update_job(jid, status='done' if not failures else 'error', message=message, progress=100)


def do_local(jid, trackid, source):
    try:
        update_job(jid, status='running', message='Converting imported audio…')
        dest = MEDIA / (trackid + '.wav')
        dur = convert(source, dest)
        with LOCK:
            track = next(x for x in STATE['tracks'] if x['id'] == trackid)
            track.update(file=str(dest.relative_to(ROOT)), duration=dur, status='ready')
            save(STATE)
        update_job(jid, status='done', message='Ready', progress=100)
    except Exception as e:
        update_job(jid, status='error', message=str(e))
    finally:
        try:
            source.unlink(missing_ok=True)
        except Exception:
            pass


def safe(s): return re.sub(r'[<>:"/\\|?*\x00-\x1f]', '', s).strip('. ')[:90] or 'Untitled'


def ensure_album_audio(jid, tracks, auto_import=False):
    """Explicit user-initiated import of linked audio before burning.
    Every external download must have a direct URL and be user-enabled.
    """
    for n, track in enumerate(tracks, 1):
        src = track.get('file')
        if src:
            f = Path(src)
            f = f if f.is_absolute() else ROOT / f
            if f.is_file():
                continue
        url = track.get('url') or track.get('youtube_url')
        if not url or not yt_host(url):
            raise RuntimeError('No playable local audio for ' +
                               str(track.get('title')) + '. Link a recording or import a file first.')
        if not auto_import:
            raise RuntimeError('Mix contains an unimported YouTube reference: ' +
                               str(track.get('title')) + '. Import audio separately before burning.')
        update_job(jid, status='running',
                   message=f'Importing linked audio {n}/{len(tracks)}: {track.get("title", "")}', progress=1)
        child = uid()
        with LOCK:
            JOBS[child] = {'id': child, 'status': 'running',
                           'message': 'Importing linked track', 'progress': 0, 'path': ''}
        do_fetch(child, track['id'])
        if JOBS[child]['status'] == 'error':
            raise RuntimeError('YouTube import failed: ' + JOBS[child]['message'])
        with LOCK:
            updated = next((x.copy() for x in STATE['tracks'] if x['id'] == track['id']), None)
        if not updated or not updated.get('file'):
            raise RuntimeError('Imported recording was not saved: ' + str(track.get('title')))
        track.update(updated)


def mix_snapshot(albumid):
    with LOCK:
        a = next((dict(x) for x in STATE['albums'] if x['id'] == albumid), None)
        byid = {x['id']: x.copy() for x in STATE['tracks']}
    if not a:
        raise RuntimeError('Selected mix was not found.')
    ids = list(a.get('tracks', []))
    if not ids:
        raise RuntimeError('The mix contains no tracks.')
    if len(ids) > 99:
        raise RuntimeError('Audio CDs support at most 99 tracks.')
    if any(i not in byid for i in ids):
        raise RuntimeError('Some mix references no longer exist.')
    return a, ids, [byid[i] for i in ids]


def scan_mix27(jid, mid, online_lookup=True, match_all=False):
    # Publish local measurements first, then enrich incrementally. A slow or
    # unavailable metadata provider never hides the measured audio durations.
    rows = []
    try:
        a, ids, tracks = mix_snapshot(mid)
        a = json.loads(json.dumps(a))
        before = mastering210.snapshot(ROOT, a, tracks)
        with LOCK:
            artists = json.loads(json.dumps(STATE.get('artist_library', [])))
        for i, t in enumerate(tracks):
            t = mix_library25.display_track(t)
            row = {'id': t['id'], 'title': t.get('title', ''), 'artist': t.get(
                'artist', ''), 'status': 'unavailable', 'candidates': []}
            try:
                paths = [ROOT / p for p in (t.get('file'), t.get('source_path')) if p]
                src = next((p for p in paths if p.is_file()), None)
                if not src:
                    raise ValueError('Audio not downloaded or source file missing')
                actual = probe_duration(src)
                if not actual:
                    raise ValueError('Unable to measure audio duration')
                ranges = a.get('audio_edits', {}).get(t['id'])
                effective = audio_edit27.duration_of(ranges) if ranges else actual
                row.update(actual=actual, effective=effective)
                ref = audio_edit27.reference(t, artists)
                diff = effective - ref['seconds'] if ref['seconds'] is not None else None
                row.update(reference=ref, difference=diff, status='review' if diff is not None and abs(
                    diff) > 3 else 'ok' if diff is not None else 'unknown')
            except Exception as exc:
                row.update(error=str(exc))
            rows.append(row)
            update_job(jid, status='running', progress=round((50 if online_lookup else 99) * (i + 1) / len(tracks)),
                       message=f'Measured {i + 1}/{len(tracks)} mix tracks', audit=json.loads(json.dumps(rows)), mix_id=mid)
        if online_lookup:
            for i, (raw, row) in enumerate(zip(tracks, rows)):
                t = mix_library25.display_track(raw)
                # Explicitly requested lookup also returns identity candidates for review.
                if row['status'] != 'unavailable' and t.get('title') and t.get('artist') and (match_all or row.get('reference', {}).get('seconds') is None):
                    try:
                        q = 'recording:"' + str(t['title']).replace('"', '') + \
                            '" AND artist:"' + str(t['artist']).replace('"', '') + '"'
                        data = artist_discovery.get(
                            'recording/', {'query': q, 'limit': 20}).get('recordings', [])
                        row['candidates'] = mix_library25.recording_candidates(t, data)
                        base = mix_library25.base_title(t['title'])
                        if not row['candidates'] and base != t['title']:
                            baseq = 'recording:"' + \
                                base.replace('"', '') + '" AND artist:"' + \
                                str(t['artist']).replace('"', '') + '"'
                            raw = artist_discovery.get(
                                'recording/', {'query': baseq, 'limit': 20}).get('recordings', [])
                            row['candidates'] = mix_library25.recording_candidates(t, raw)
                        if row.get('reference', {}).get('seconds') is None:
                            candidates = [{'title': c['title'], 'artist': c['artist'],
                                           'duration': c['duration']} for c in row['candidates']]
                            ref = audio_edit27.reference(t, artists, lambda _: candidates)
                            diff = row['effective'] - \
                                ref['seconds'] if ref['seconds'] is not None else None
                            row.update(reference=ref, difference=diff, status='review' if diff is not None and abs(
                                diff) > 3 else 'ok' if diff is not None else 'unknown')
                    except Exception as exc:
                        row['lookup_error'] = str(exc)
                        if row.get('reference', {}).get('seconds') is None:
                            row['reference'] = {
                                'seconds': None, 'source': 'Metadata lookup unavailable', 'confidence': 'unknown'}
                update_job(jid, status='running', progress=min(99, 50 + round(50 * (i + 1) / len(tracks))),
                           message=f'Metadata review {i + 1}/{len(tracks)}', audit=json.loads(json.dumps(rows)), mix_id=mid)
        with LOCK:
            current, _, latest = mix_snapshot(mid)
            if mastering210.snapshot(ROOT, current, latest) != before:
                raise RuntimeError('Mix audio or metadata changed during scan. Scan again.')
            record = next(x for x in STATE['albums'] if x['id'] == mid)
            # Store only audit results, not audio or transient search candidates.
            prior = record.get('audio_qc210', {})
            accepted = {r['id'] for r in prior.get('rows', []) if r.get('status') == 'accepted'}
            catalog = {t['id']: t for t in STATE['tracks']}
            for row in rows:
                tid = row['id']
                if row.get('actual') is not None:
                    catalog[tid]['duration'] = row['actual']
                    if tid in accepted and prior.get('signature', {}).get(tid) == before.get(tid) and row['status'] != 'unavailable':
                        row.update(status='accepted', reviewed_by_user=True)
            record['audio_qc210'] = {'signature': before, 'rows': [
                {k: v for k, v in row.items() if k != 'candidates'} for row in rows]}
            save(STATE)
        update_job(jid, status='done', progress=100,
                   message=f'Mix audio scan complete · {len(rows)} tracks', audit=rows, mix_id=mid)
    except Exception as exc:
        update_job(jid, status='error', message=str(exc), audit=rows, mix_id=mid)


def normalization_snapshot29(mid):
    a, ids, tracks = mix_snapshot(mid)
    edits = json.loads(json.dumps(a.get('audio_edits', {})))
    return a, ids, tracks, edits, normalize29.signature(ROOT, tracks, edits)


def analyze_normalization29(jid, mid):
    rows = []
    try:
        a, ids, tracks, edits, sig = normalization_snapshot29(mid)
        if not which_ffmpeg():
            raise RuntimeError('FFmpeg unavailable')
        with tempfile.TemporaryDirectory(prefix='avalonian-loudness-') as tmp:
            pcm = Path(tmp) / 'analysis.wav'
            for i, t in enumerate(tracks):
                update_job(jid, status='running', progress=round(i * 95 / len(tracks)),
                           message=f'Analyzing loudness {i + 1}/{len(tracks)} · ' + t.get('title', ''))
                src = ROOT / t['file']
                ranges = edits.get(t['id'])
                if not ranges and mastering210.cd_pcm(src):
                    analysis = src
                else:
                    analysis = pcm
                    if ranges:
                        audio_edit27.render_pcm(src, pcm, audio_edit27.validate_ranges(
                            ranges, probe_duration(src)), which_ffmpeg())
                    else:
                        convert(src, pcm)
                measured = normalize29.measure(analysis, which_ffmpeg())
                rows.append({'id': t['id'], 'title': mix_library25.display_track(
                    t).get('title', ''), 'artist': t.get('artist', ''), **measured})
                update_job(jid, normalization_rows=rows.copy())
        _, _, _, _, now = normalization_snapshot29(mid)
        if now != sig:
            raise RuntimeError('Mix changed during analysis; analyze again.')
        target, rows = normalize29.plan(rows)
        update_job(jid, status='done', progress=100,
                   message=f'Loudness analysis complete · target {target:.2f} LUFS', normalization_rows=rows, normalization_target=target, normalization_signature=sig, mix_id=mid)
    except Exception as e:
        update_job(jid, status='error', message='Loudness analysis stopped: ' +
                   str(e), normalization_rows=rows, mix_id=mid)


def commit_masters210(jid, mid):
    """Explicitly replace owned WAV masters; never modify external music.

    One scratch file at a time, on the same filesystem for atomic replacement.
    A partially completed batch is reported honestly and each committed track's
    recipes are cleared immediately so gain/trim cannot be applied twice.
    """
    if not BURN_FLOW.acquire(blocking=False):
        update_job(jid, status='error', message='Another disc or mastering operation is active.')
        return
    completed = 0
    tmp = None
    try:
        with LOCK:
            a, ids, tracks = mix_snapshot(mid)
            a = json.loads(json.dumps(a))
            edits = a.get('audio_edits', {})
            norm = a.get('audio_normalization') or {}
            if norm and normalize29.signature(ROOT, tracks, edits) != norm.get('signature'):
                raise ValueError('Normalization is stale. Analyze again before committing.')
            gains = norm.get('gains', {})
            targets = []
            for t in tracks:
                tid = t['id']
                ranges = edits.get(tid)
                gain = float(gains.get(tid, 0))
                if not ranges and abs(gain) < .000001 and not t.get('master_tags_pending'):
                    continue
                src = online_media_path(t)
                if not src or src.suffix.lower() != '.wav' or not mastering210.cd_pcm(src):
                    continue
                if (ROOT / t.get('file', '')).resolve() != src:
                    raise ValueError('Audio path is inconsistent. Rescan first.')
                for other in STATE['albums']:
                    if other['id'] != mid and tid in other.get('tracks', []) and other.get('audio_edits', {}).get(tid):
                        raise ValueError('Another mix has a different pending trim for ' + t.get(
                            'title', tid) + '. Resolve that edit before replacing a shared master.')
                for ref in STATE['tracks']:
                    if ref['id'] != tid and ref.get('file') and (ROOT / ref['file']).resolve() == src:
                        raise ValueError(
                            'Duplicate file reference. Resolve in Library Audit before replacing master.')
                if library_audit.suspect_title(t):
                    raise ValueError(
                        'Review the title in Repair Tags before committing: ' + str(t.get('title') or tid))
                targets.append((t, src, ranges, gain))
            if not targets:
                raise ValueError(
                    'No pending edits on managed CD-PCM WAV masters. External files remain protected; their mix recipes are applied when burning.')
            # Do not retain prepared plans that reference a soon-to-change master.
            for token, plan in list(PREPARED_BURNS.items()):
                if set(plan.get('ids', [])).intersection(t['id'] for t, _, _, _ in targets):
                    PREPARED_BURNS.pop(token)
                    shutil.rmtree(DATA / 'Burn Staging' / token, ignore_errors=True)
            preserve_backup('mastering')  # metadata only, not duplicate audio
            original_qc = a.get('audio_qc210', {})
            qc_valid = original_qc.get('signature') == mastering210.snapshot(ROOT, a, tracks)
            expected = mastering210.snapshot(ROOT, a, tracks, metadata=False)
            # Hold lock through this explicitly destructive operation: other edits
            # must not race the replace. Job status is updated after each track.
            for t, src, ranges, gain in targets:
                tid = t['id']
                tmp = src.with_name('.avalonian-master-' + uid() + '.wav')
                if mastering210.snapshot(ROOT, a, [t], metadata=False).get(tid) != expected[tid]:
                    raise ValueError('Source changed during mastering; stop and rescan.')
                valid = audio_edit27.validate_ranges(
                    ranges, probe_duration(src)) if ranges else None
                duration = mastering210.render(src, tmp, valid, gain, which_ffmpeg(), metadata=t)
                # Validate and replace, with no permanent copy. The previous
                # master is not deleted until the replacement has rendered.
                os.replace(tmp, src)
                tmp = None
                actual = next(x for x in STATE['tracks'] if x['id'] == tid)
                actual['duration'] = duration
                actual['master_tags_reviewed'] = bool(actual.pop(
                    'master_tags_pending', False) or actual.get('master_tags_reviewed'))
                for m in STATE['albums']:
                    if tid not in m.get('tracks', []):
                        continue
                    m.pop('audio_qc210', None)
                    if m['id'] == mid:
                        m.get('audio_edits', {}).pop(tid, None)
                        if m.get('audio_normalization'):
                            # Keep still-pending gain for uncommitted tracks only.
                            m['audio_normalization']['gains'][tid] = 0
                            _, _, currenttracks = mix_snapshot(mid)
                            m['audio_normalization']['signature'] = normalize29.signature(
                                ROOT, currenttracks, m.get('audio_edits', {}))
                    else:
                        m.pop('audio_normalization', None)
                completed += 1
                save(STATE)
                update_job(jid, status='running', progress=round(95 * completed / len(targets)),
                           message=f'Committed {completed}/{len(targets)} audio masters')
            # Preserve a completed scan when it describes the same effective
            # audio; recompute lengths from the newly committed master.
            current, _, latest = mix_snapshot(mid)
            record = next(x for x in STATE['albums'] if x['id'] == mid)
            if qc_valid:
                affected = {t['id'] for t, _, _, _ in targets}
                byid = {t['id']: t for t in latest}
                rows = []
                for r in original_qc.get('rows', []):
                    row = r.copy()
                    if row['id'] in affected:
                        old = float(row.get('effective') or 0)
                        new = float(byid[row['id']]['duration'])
                        row.update(actual=new, effective=new)
                        if row.get('reference', {}).get('seconds') is not None:
                            row['difference'] = new - row['reference']['seconds']
                        if abs(old - new) > .05:
                            row['status'] = 'review'
                    rows.append(row)
                record['audio_qc210'] = {'signature': mastering210.snapshot(
                    ROOT, current, latest), 'rows': rows}
            save(STATE)
        update_job(jid, status='done', progress=100,
                   message=f'Committed {completed} managed audio masters. Shared mixes require fresh review; no retained audio copies.')
    except Exception as e:
        update_job(jid, status='error',
                   message=f'Mastering stopped after {completed} completed replacements: {e}. Completed replacements remain in the library; recheck the mix.')
    finally:
        if tmp:
            try:
                tmp.unlink(missing_ok=True)
            except OSError:
                pass
        BURN_FLOW.release()


def do_preflight(jid, albumid, device_id, auto_import=False, disc_target=0, mode='tao'):
    """No AddAudioTrack here. Convert, measure and report before confirmation."""
    work = DATA / 'Burn Staging' / jid
    if not BURN_FLOW.acquire(blocking=False):
        update_job(jid, status='error', message='Another CD preparation or burn is active.')
        return
    keep = False
    try:
        a, ids, tracks = mix_snapshot(albumid)
        edits = json.loads(json.dumps(a.get('audio_edits', {})))
        normalization = json.loads(json.dumps(a.get('audio_normalization', {})))
        if normalization and normalize29.signature(ROOT, tracks, edits) != normalization.get('signature'):
            raise RuntimeError(
                'Mix audio changed since normalization. Analyze again or reset normalization.')
        update_job(jid, status='running',
                   message='Reading inserted disc before downloads or conversion')
        disc = dao27.capacity(device_id) if mode == 'dao' else native_burner.capacity(device_id)
        if disc['available_sectors'] <= 0:
            raise RuntimeError('Inserted disc has no writable audio sectors.')
        if len(ids) + disc['existing_tracks'] > 99:
            raise RuntimeError('Audio CD track limit exceeded.')
        ensure_album_audio(jid, tracks, auto_import)
        source_signature = mastering210.snapshot(ROOT, a, tracks, metadata=False)
        work.mkdir(parents=True, exist_ok=True)
        wavs = []
        for i, t in enumerate(tracks, 1):
            src = ROOT / t['file']
            if not src.is_file():
                raise RuntimeError('Source missing: ' + str(src))
            dst = work / (f'{i:02d}.wav')
            update_job(jid, status='running', progress=round((i - 1) / len(tracks) * 85),
                       message=f'Preflight: preparing exact CD PCM {i}/{len(tracks)}')
            ranges = edits.get(t['id'])
            gain = normalization.get('gains', {}).get(t['id'], 0)
            if not ranges and not gain and mastering210.cd_pcm(src):
                dst = src
            elif ranges or gain:
                mastering210.render(src, dst, audio_edit27.validate_ranges(
                    ranges, probe_duration(src)) if ranges else None, gain, which_ffmpeg())
            else:
                convert(src, dst)
            wavs.append(dst)
        if mastering210.snapshot(ROOT, a, tracks, metadata=False) != source_signature:
            raise RuntimeError('Source audio changed during preparation. Run preflight again.')
        if normalization and normalize29.signature(ROOT, tracks, edits) != normalization.get('signature'):
            raise RuntimeError(
                'Source audio changed during preparation. Analyze normalization again.')
        # Refresh actual capacity after slow downloads/conversions. A smaller manual
        # planning target is honored, but never overrides the actual inserted disc.
        if mode == 'dao':
            plan = dao27.run(device_id, wavs, limit=int(disc_target) * 75 if disc_target else 0)
        else:
            disc = native_burner.capacity(device_id)
            free = int(disc['available_sectors'])
            limit = min(free, int(disc_target) * 75) if disc_target else free
            plan = native_burner.audio_sector_plan(wavs, limit, disc['existing_tracks'])
            plan['disc_available_sectors'] = free
            plan['capacity_estimated'] = disc.get('capacity_estimated', True)
            plan['capacity_source'] = disc.get('capacity_source', 'IMAPI2 read-only media count')
        plan['mode'] = mode
        plan['titles'] = [t.get('title', '') for t in tracks]
        # Persist measured durations (not audio files) for a correct refreshed estimate.
        with LOCK:
            current = next((x for x in STATE['albums'] if x['id'] == albumid), None)
            if not current or current.get('tracks') != ids or current.get('audio_edits', {}) != edits or current.get('audio_normalization', {}) != normalization:
                raise RuntimeError('Mix changed during preparation. Run preflight again.')
            for t, row in zip(tracks, plan['tracks']):
                record = next((r for r in STATE['tracks'] if r['id'] == t['id']), None)
                if record and record.get('file') == t.get('file') and not edits.get(t['id']):
                    record['duration'] = row['seconds']
            save(STATE)
            if plan['fits']:
                # Keep one prepared plan per mix; old staging is disposable, not user audio.
                for old, record in list(PREPARED_BURNS.items()):
                    if record['album'] == albumid:
                        PREPARED_BURNS.pop(old)
                        shutil.rmtree(DATA / 'Burn Staging' / old, ignore_errors=True)
                PREPARED_BURNS[jid] = {'album': albumid, 'ids': ids, 'device': device_id, 'wavs': wavs, 'plan': plan,
                                       'disc_target': disc_target, 'mode': mode, 'edits': edits, 'normalization': normalization, 'source_signature': source_signature}
                keep = True
        update_job(jid, status='ready' if keep else 'blocked', progress=100, preflight=plan,
                   message='PCM plan fits estimated disc capacity. No writing session opened. Exact audio capacity will be checked after confirmation.' if keep else native_burner.capacity_message(plan))
    except Exception as e:
        update_job(jid, status='error', message='Preflight stopped before writing: ' + str(e))
    finally:
        if not keep:
            shutil.rmtree(work, ignore_errors=True)
        BURN_FLOW.release()


def do_prepared_burn(jid, token, albumid, device_id, speed=0, eject=False):
    if not BURN_FLOW.acquire(blocking=False):
        update_job(jid, status='error', message='Another CD preparation or burn is active.')
        return
    record = None
    try:
        with LOCK:
            record = PREPARED_BURNS.get(token)
            current = next((x for x in STATE['albums'] if x['id'] == albumid), None)
            if not record or not current or record['album'] != albumid or record['device'] != device_id or current.get('tracks') != record['ids'] or current.get('audio_edits', {}) != record.get('edits', {}) or current.get('audio_normalization', {}) != record.get('normalization', {}):
                raise RuntimeError('Prepared mix or drive changed. Run preflight again.')
            _, _, latest = mix_snapshot(albumid)
            if record.get('source_signature') is not None and mastering210.snapshot(ROOT, current, latest, metadata=False) != record['source_signature']:
                raise RuntimeError('Source audio changed after preflight. Check again.')
            PREPARED_BURNS.pop(token)

        def progress(pct, msg): update_job(jid, status='running', progress=pct, message=msg)
        # native_burner checks the newly prepared physical disc AGAIN before the first write.
        if record.get('mode') == 'dao':
            result = dao27.run(device_id, record['wavs'], write=True, progress=progress,
                               speed=speed, eject=eject, limit=int(record.get('disc_target') or 0) * 75)
        else:
            result = native_burner.burn(device_id, record['wavs'], progress=progress, speed=speed, eject=eject, limit=int(
                record.get('disc_target') or 0) * 75)
        update_job(jid, status='done', progress=100, message='Audio CD written and finalized (' + ('DAO' if record.get('mode') == 'dao' else 'TAO') + '). Post-burn verification not performed.' +
                   (' Eject warning: ' + result['eject_warning'] if result.get('eject_warning') else ' Disc ejected.' if result.get('ejected') else ''), path='')
        shutil.rmtree(DATA / 'Burn Staging' / token, ignore_errors=True)
    except Exception as e:
        update_job(jid, status='error', message='Burn stopped: ' + str(e))
    finally:
        # Clean staging on completed/failed writes; preserve a still-valid plan
        # when the user changes a selection before confirming.
        if record is not None and token not in PREPARED_BURNS:
            shutil.rmtree(DATA / 'Burn Staging' / token, ignore_errors=True)
        BURN_FLOW.release()


def launch(fn, *args):
    jid = uid()
    with LOCK:
        JOBS[jid] = {'id': jid, 'status': 'queued', 'message': 'Queued', 'progress': 0, 'path': ''}
    threading.Thread(target=fn, args=(jid, *args), daemon=True).start()
    return jid


class Handler(BaseHTTPRequestHandler):
    def log_message(self, fmt, *args): pass

    def send(self, obj, status=200):
        b = json.dumps(obj, ensure_ascii=False).encode('utf-8')
        self.send_response(status)
        self.send_header('Content-Type', 'application/json; charset=utf-8')
        self.send_header('Cache-Control', 'no-store')
        self.send_header('Content-Length', str(len(b)))
        self.end_headers()
        self.wfile.write(b)

    def body(self):
        n = int(self.headers.get('Content-Length', '0'))
        if n > MAX_BODY:
            raise ValueError('Upload exceeds 1 GB limit.')
        return self.rfile.read(n)

    def data(self): return json.loads(self.body())

    def stream_local(self, trackid):
        with LOCK:
            t = next((x.copy() for x in STATE['tracks'] if x['id'] == trackid), None)
        if not t or not t.get('file'):
            self.send({'error': 'Import this audio before playback.'}, 404)
            return
        src = Path(t['file'])
        if not src.is_absolute():
            src = ROOT / src
        if not src.is_file():
            self.send({'error': 'Media file missing.'}, 404)
            return
        ext = src.suffix.lower()
        native = {'.mp3': 'audio/mpeg', '.wav': 'audio/wav', '.m4a': 'audio/mp4', '.mp4': 'video/mp4', '.webm': 'video/webm',
                  '.ogg': 'audio/ogg', '.oga': 'audio/ogg', '.aac': 'audio/aac', '.mov': 'video/quicktime'}
        if ext in native:
            size = src.stat().st_size
            begin = 0
            end = size - 1
            partial = False
            raw = self.headers.get('Range', '')
            if raw.startswith('bytes='):
                import re
                match = re.fullmatch(r'bytes=(\d*)-(\d*)', raw.strip())
                if match:
                    left, right = match.groups()
                    if left:
                        begin = int(left)
                        end = min(size - 1, int(right)) if right else size - 1
                    elif right:
                        begin = max(0, size - int(right))
                    partial = True
            if begin >= size or begin > end:
                self.send_response(416)
                self.send_header('Content-Range', f'bytes */{size}')
                self.end_headers()
                return
            self.send_response(206 if partial else 200)
            self.send_header('Content-Type', native[ext])
            self.send_header('Accept-Ranges', 'bytes')
            self.send_header('Cache-Control', 'private, max-age=120')
            self.send_header('Content-Length', str(end - begin + 1))
            if partial:
                self.send_header('Content-Range', f'bytes {begin}-{end}/{size}')
            self.end_headers()
            with src.open('rb') as f:
                f.seek(begin)
                remaining = end - begin + 1
                try:
                    while remaining > 0:
                        b = f.read(min(262144, remaining))
                        if not b:
                            break
                        self.wfile.write(b)
                        remaining -= len(b)
                except (BrokenPipeError, ConnectionResetError):
                    pass
            return
        ff = which_ffmpeg()
        if not ff:
            self.send({'error': 'FFmpeg is required for this codec.'}, 503)
            return
        # Stream audio only for unsupported audio formats; fragmented MP4 for video.
        video = ext in ('.mkv', '.avi', '.m4v', '.mpg', '.mpeg')
        start = max(0, float(parse_qs(urlparse(self.path).query).get('start', ['0'])[0] or 0))
        cmd = [ff, '-nostdin', '-hide_banner', '-loglevel', 'error']
        if start:
            cmd += ['-ss', str(start)]
        cmd += ['-i', str(src)]
        if video:
            cmd += ['-map', '0:v:0', '-map', '0:a:0?', '-c:v', 'libx264', '-preset', 'ultrafast', '-pix_fmt', 'yuv420p', '-c:a', 'aac',
                    '-movflags', 'frag_keyframe+empty_moov+default_base_moof', '-f', 'mp4', 'pipe:1']
            mime = 'video/mp4'
        else:
            cmd += ['-vn', '-c:a', 'libmp3lame', '-b:a', '192k', '-f', 'mp3', 'pipe:1']
            mime = 'audio/mpeg'
        proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
        self.send_response(200)
        self.send_header('Content-Type', mime)
        self.send_header('Cache-Control', 'no-store')
        self.end_headers()
        try:
            while True:
                b = proc.stdout.read(65536)
                if not b:
                    break
                self.wfile.write(b)
        except (BrokenPipeError, ConnectionResetError):
            pass
        finally:
            if proc.poll() is None:
                proc.kill()
            try:
                proc.wait(timeout=5)
            except Exception:
                pass

    def do_GET(self):
        p = urlparse(self.path).path
        if p in UI_ASSETS:
            filename = p.rsplit('/', 1)[-1]
            b = (ROOT / 'app' / filename).read_bytes()
            mime = 'image/svg+xml' if filename.endswith(
                '.svg') else 'text/css' if filename.endswith('.css') else 'application/javascript'
            self.send_response(200)
            self.send_header('Content-Type', mime + '; charset=utf-8')
            self.send_header('Content-Length', str(len(b)))
            self.end_headers()
            self.wfile.write(b)
            return
        if p == '/ui/v21.js':
            b = (ROOT / 'app' / 'v21.js').read_bytes()
            self.send_response(200)
            self.send_header('Content-Type', 'application/javascript; charset=utf-8')
            self.send_header('Content-Length', str(len(b)))
            self.end_headers()
            self.wfile.write(b)
            return
        if p in ('/ui/logo211.png', '/ui/janette211.jpg'):
            b = (ROOT / 'app' / p.rsplit('/', 1)[-1]).read_bytes()
            self.send_response(200)
            self.send_header('Content-Type', mimetypes.guess_type(p)[0])
            self.send_header('Content-Length', str(len(b)))
            self.end_headers()
            self.wfile.write(b)
            return
        if p == '/api/startup-photo':
            image = ROOT / 'app' / 'janette211.jpg'
            if not image.is_file():
                self.send({'error': 'No startup photo'}, 404)
                return
            b = image.read_bytes()
            self.send_response(200)
            self.send_header('Content-Type', 'image/jpeg')
            self.send_header('Cache-Control', 'no-store')
            self.send_header('Content-Length', str(len(b)))
            self.end_headers()
            self.wfile.write(b)
            return
        if p.startswith('/api/mix-insert/'):
            try:
                from cd_insert26 import make_insert
                mid = p.rsplit('/', 1)[-1]
                with LOCK:
                    mix = next((a for a in STATE['albums'] if a['id'] == mid), None)
                    if not mix:
                        raise ValueError('Mix not found')
                    mix = json.loads(json.dumps(mix))
                    lookup = {t['id']: t.copy() for t in STATE['tracks']}
                    tracks = [mix_library25.display_track(lookup.get(
                        i, {'title': 'Missing track', 'artist': ''})) for i in mix['tracks']]
                    for t in tracks:
                        ranges = mix.get('audio_edits', {}).get(t.get('id'))
                        if ranges:
                            t['duration'] = audio_edit27.duration_of(ranges)
                cover = next((DATA / 'Mix Covers' / f'{mid}{ext}' for ext in (
                    '.jpg', '.png', '.webp') if (DATA / 'Mix Covers' / f'{mid}{ext}').is_file()), None)
                b = make_insert(mix, tracks, cover)
                self.send_response(200)
                self.send_header('Content-Type', 'application/pdf')
                self.send_header('Content-Disposition',
                                 'attachment; filename="AVALONian_CD_insert_' + mid + '.pdf"')
                self.send_header('Content-Length', str(len(b)))
                self.end_headers()
                self.wfile.write(b)
            except Exception as e:
                self.send({'error': str(e)}, 400)
            return
        if p.startswith('/api/mix-cover/'):

            mid = p.rsplit('/', 1)[-1]
            if not re.fullmatch(r'[a-f0-9]{12}', mid):
                self.send({'error': 'Invalid cover ID'}, 400)
                return
            image = next((DATA / 'Mix Covers' / f'{mid}{ext}' for ext in (
                '.jpg', '.png', '.webp') if (DATA / 'Mix Covers' / f'{mid}{ext}').is_file()), None)
            if not image:
                self.send({'error': 'Artwork not found'}, 404)
                return
            b = image.read_bytes()
            self.send_response(200)
            self.send_header('Content-Type', mimetypes.guess_type(str(image))[0] or 'image/jpeg')
            self.send_header('Cache-Control', 'no-cache')
            self.send_header('Content-Length', str(len(b)))
            self.end_headers()
            self.wfile.write(b)
            return
        if p == '/ui/discovery20.js':
            b = (ROOT / 'app' / 'discovery20.js').read_bytes()
            self.send_response(200)
            self.send_header('Content-Type', 'application/javascript; charset=utf-8')
            self.send_header('Content-Length', str(len(b)))
            self.end_headers()
            self.wfile.write(b)
            return
        if p == '/ui/design20.css':
            b = (ROOT / 'app' / 'design20.css').read_bytes()
            self.send_response(200)
            self.send_header('Content-Type', 'text/css; charset=utf-8')
            self.send_header('Content-Length', str(len(b)))
            self.end_headers()
            self.wfile.write(b)
            return
        if p.startswith('/api/discovery/music/'):
            q = parse_qs(urlparse(self.path).query)
            arg = lambda key, default='': q.get(key, [default])[0]
            try:
                op = p.rsplit('/', 1)[-1]
                if op == 'charts':
                    result = music_sources23.youtube_charts(arg('country', 'us'))
                elif op == 'home':
                    result = music_sources23.youtube_home()
                elif op == 'search':
                    result = music_sources23.youtube_search(arg('query'), arg('kind', 'playlists'))
                elif op == 'browse-playlists':
                    result = music_sources23.browse_playlists(
                        arg('genre', 'All genres'), arg('era', 'All years'), arg('country', 'us'))
                elif op == 'playlist':
                    result = music_sources23.playlist(arg('id'))
                elif op == 'artist-credit':
                    result = music_sources23.artist_credit(arg('video_id'), arg('browse_id'))
                elif op == 'directory':
                    result = music_sources23.directory(arg('country', 'us'))
                else:
                    self.send({'error': 'Unknown discovery operation'}, 404)
                    return
                self.send(result)
            except Exception as e:
                self.send({'error': str(e)}, 503)
            return
        if p == '/api/discovery/artwork':
            url = parse_qs(urlparse(self.path).query).get('url', [''])[0]
            art = artwork23.cache(url)
            if not art:
                self.send_response(404)
                self.end_headers()
                return
            b = art.read_bytes()
            self.send_response(200)
            self.send_header('Content-Type', mimetypes.guess_type(str(art))[0] or 'image/jpeg')
            self.send_header('Cache-Control', 'private, max-age=86400')
            self.send_header('Content-Length', str(len(b)))
            self.end_headers()
            self.wfile.write(b)
            return
        if p == '/api/discovery/health':
            self.send({'ok': True, 'version': '1.0.0', 'providers': [
                      'MusicBrainz', 'YouTube Music']})
            return
        if p == '/api/discovery/charts':
            q = parse_qs(urlparse(self.path).query)
            try:
                self.send(discovery_feeds.chart(
                    q.get('country', ['us'])[0], q.get('kind', ['songs'])[0]))
            except Exception as e:
                self.send({'error': str(e), 'offline': True}, 503)
            return
        if p == '/api/discovery/new':
            q = parse_qs(urlparse(self.path).query)
            try:
                self.send(discovery_feeds.recent_releases(q.get('period', ['30'])[
                          0], release_type=q.get('type', ['album'])[0]))
            except Exception as e:
                self.send({'error': str(e), 'offline': True}, 503)
            return
        if p == '/':
            b = (ROOT / 'app' / 'index.html').read_bytes()
            self.send_response(200)
            self.send_header('Content-Type', 'text/html; charset=utf-8')
            self.send_header('Content-Length', str(len(b)))
            self.end_headers()
            self.wfile.write(b)
            return
        if p.startswith('/api/artist-cover/'):
            groupid = unquote(p.rsplit('/', 1)[-1])
            art = artist_cover_path(groupid)
            if not art:
                self.send_response(404)
                self.end_headers()
                return
            self.send_response(200)
            self.send_header('Content-Type', mimetypes.guess_type(str(art))[0] or 'image/jpeg')
            self.send_header('Cache-Control', 'private, max-age=86400')
            self.send_header('Content-Length', str(art.stat().st_size))
            self.end_headers()
            with art.open('rb') as f:
                shutil.copyfileobj(f, self.wfile)
            return
        if p.startswith('/api/cover/'):
            trackid = p.rsplit('/', 1)[-1]
            path = album_art(trackid)
            if not path:
                self.send_response(404)
                self.end_headers()
                return
            self.send_response(200)
            self.send_header('Content-Type', mimetypes.guess_type(str(path))[0] or 'image/jpeg')
            self.send_header('Cache-Control', 'private, max-age=3600')
            self.send_header('Content-Length', str(path.stat().st_size))
            self.end_headers()
            with path.open('rb') as f:
                shutil.copyfileobj(f, self.wfile)
            return
        if p.startswith('/api/full/'):
            try:
                self.stream_local(p.rsplit('/', 1)[-1])
            except Exception as e:
                print('Stream failed:', e)
            return
        if p == '/api/burn/drives':
            try:
                self.send({'drives': native_burner.drives()})
            except Exception as e:
                self.send({'error': str(e)}, 503)
            return
        if p == '/api/library/audit':
            with LOCK:
                snapshot = {**STATE, '_root': str(ROOT)}
                self.send(library_audit.audit(snapshot))
            return
        if p == '/api/artist-library':
            with LOCK:
                self.send({'artists': STATE.get('artist_library', [])})
            return
        if p == '/api/state':
            with LOCK:
                trackmap = {t['id']: t for t in STATE['tracks']}
                statuses = {a['id']: mastering210.readiness(
                    ROOT, a, [trackmap[i] for i in a.get('tracks', []) if i in trackmap]) for a in STATE['albums']}
                publication, changed = library211.view(ROOT, ONLINE, STATE, statuses)
                if changed:
                    save(STATE)
                view = {**STATE, 'tracks': [{**mix_library25.display_track(t), 'title_needs_review': library_audit.suspect_title(t), **publication.get(t['id'], {})} for t in STATE['tracks']],
                        'albums': [{**a, 'mastering_status': statuses[a['id']]} for a in STATE['albums']]}
                self.send({'state': view, 'jobs': list(JOBS.values())
                          [-30:], 'ffmpeg': bool(which_ffmpeg())})
                return
        if p == '/api/youtube/search':
            q = parse_qs(urlparse(self.path).query)
            try:
                self.send({'results': youtube_search(
                    q.get('q', [''])[0], q.get('mode', ['artist'])[0])})
            except Exception as e:
                self.send({'error': str(e)}, 503)
            return
        if p.startswith('/api/jobs/'):
            jid = p.rsplit('/', 1)[-1]
            with LOCK:
                job = JOBS.get(jid)
            self.send({'job': job} if job else {'error': 'Job not found'}, 200 if job else 404)
            return
        if p == '/api/jobs':
            with LOCK:
                self.send({'jobs': list(JOBS.values())[-30:]})
                return
        if p == '/api/open-exports':
            if sys.platform == 'win32':
                os.startfile(str(EXPORTS))
            self.send({'ok': True, 'folder': str(EXPORTS)})
            return
        if p.startswith('/api/preview/'):
            trackid = p.rsplit('/', 1)[-1]
            with LOCK:
                track = next((t.copy() for t in STATE['tracks'] if t['id'] == trackid), None)
            if not track or not track.get('file'):
                self.send({'error': 'No local audio available for preview.'}, 404)
                return
            src = Path(track['file'])
            if not src.is_absolute():
                src = ROOT / src
            if not src.is_file():
                self.send({'error': 'Audio file not found.'}, 404)
                return
            ff = which_ffmpeg()
            if not ff:
                self.send({'error': 'FFmpeg is not installed.'}, 503)
                return
            try:
                options = parse_qs(urlparse(self.path).query)
                offset = max(0, min(float(options.get('start', ['0'])[0]), max(
                    0, float(track.get('duration') or 0) - 1)))
                cmd = [ff, '-nostdin', '-hide_banner', '-loglevel', 'error',
                       '-ss', str(offset), '-i', str(src), '-vn', '-t', '45',
                       '-ar', '44100', '-ac', '2', '-codec:a', 'libmp3lame', '-b:a', '160k',
                       '-f', 'mp3', 'pipe:1']
                proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
                self.send_response(200)
                self.send_header('Content-Type', 'audio/mpeg')
                self.send_header('Cache-Control', 'no-store')
                self.send_header('Accept-Ranges', 'none')
                self.end_headers()
                try:
                    while True:
                        chunk = proc.stdout.read(32768)
                        if not chunk:
                            break
                        self.wfile.write(chunk)
                except (BrokenPipeError, ConnectionResetError):
                    pass
                finally:
                    if proc.poll() is None:
                        proc.kill()
                    proc.wait(timeout=5)
            except (ValueError, OSError) as e:
                # Invalid offset or failed decoder; response may already be in flight.
                print('Preview error:', e)
            return
        if p == '/api/open-player':
            try:
                self.send(launch_player())
            except Exception as e:
                self.send({'error': str(e)}, 400)
            return
        self.send({'error': 'Not found'}, 404)

    def do_POST(self):
        p = urlparse(self.path).path
        try:
            if p.startswith('/api/upload/'):
                trackid = p.rsplit('/', 1)[-1]
                with LOCK:
                    if not any(t['id'] == trackid for t in STATE['tracks']):
                        raise ValueError('Unknown track.')
                ext = Path(self.headers.get('X-Filename', 'audio.bin')).suffix.lower()
                if ext not in ('.mp3', '.wav', '.flac', '.m4a', '.aac', '.ogg', '.opus', '.wma', '.mp4', '.webm', '.aiff', '.mkv'):
                    raise ValueError('Unsupported file type.')
                remaining = int(self.headers.get('Content-Length', '0'))
                if not 0 < remaining <= MAX_BODY:
                    raise ValueError('Upload must contain between 1 byte and 1 GB.')
                raw = MEDIA / ('temp_' + uid() + ext)
                try:
                    with raw.open('xb') as f:
                        while remaining:
                            chunk = self.rfile.read(min(1024 * 1024, remaining))
                            if not chunk:
                                raise ValueError(
                                    'Upload interrupted before the complete file arrived.')
                            f.write(chunk)
                            remaining -= len(chunk)
                    jid = launch(do_local, trackid, raw)
                except Exception:
                    raw.unlink(missing_ok=True)
                    raise
                self.send({'job': jid})
                return
            d = self.data()
            if p == '/api/burn/diagnose':
                if not BURN_FLOW.acquire(blocking=False):
                    raise ValueError('CD operation active; retry diagnostics after completion.')
                try:
                    device = str(d.get('device_id', ''))
                    self.send(dao27.diagnose(device) if d.get('mode') ==
                              'dao' else native_burner.diagnose(device))
                finally:
                    BURN_FLOW.release()
                return
            if p == '/api/library/candidates':
                with LOCK:
                    t = next((dict(x) for x in STATE['tracks'] if x['id'] == d.get('id')), None)
                if not t:
                    raise ValueError('Select a valid track.')
                f = t.get('source_path') or t.get('file')
                if f and not Path(f).is_absolute():
                    t['file'] = str(ROOT / f)
                if f and not Path(f).is_absolute():
                    t['source_path'] = str(ROOT / f)
                self.send(library_audit.metadata_candidates(t, discogs_token=str(d.get('discogs_token', '')),
                                                            acoustid_key=str(d.get('acoustid_key', '')), fingerprint_exe=str(d.get('fpcalc', ''))))
                return
            if p == '/api/library/apply-metadata':
                with LOCK:
                    t = next((x for x in STATE['tracks'] if x['id'] == d.get('id')), None)
                    if not t:
                        raise ValueError('Track unavailable.')
                    updates = {k: str(d[k]).strip()[:200]
                               for k in ('title', 'artist', 'album') if k in d}
                    if not updates or not updates.get('title', t.get('title')):
                        raise ValueError('Enter a title.')
                    backup = preserve_backup('metadata')
                    t.update(updates, master_tags_pending=True, manual_metadata=True,
                             metadata_source='Reviewed and approved by user')
                    save(STATE)
                self.send({'ok': True, 'backup': backup})
                return
            if p == '/api/library/delete-track':
                if d.get('confirm') != 'DELETE':
                    raise ValueError('Type DELETE to confirm deleting this catalog item.')
                with LOCK:
                    backup = preserve_backup('track-delete')
                    moved = remove_online_track(STATE, str(
                        d.get('id', '')), bool(d.get('delete_audio', False)))
                    save(STATE)
                self.send({'ok': True, 'archived_to': moved, 'backup': backup})
                return
            if p == '/api/library/delete-artist':
                if d.get('confirm') != 'DELETE':
                    raise ValueError('Type DELETE to confirm deleting this artist.')
                with LOCK:
                    artist = next((a for a in STATE.get('artist_library', [])
                                  if a['id'] == d.get('artist_id')), None)
                    if artist is None:
                        raise ValueError('Artist not found.')
                    backup = preserve_backup('artist-delete')
                    ids = {str(t.get('local_track_id')) for a in artist.get('albums', [])
                           for t in a.get('tracks', []) if t.get('local_track_id')}
                    ids.update(t['id']
                               for t in STATE['tracks'] if t.get('artist_id') == artist['id'])
                    archived = []
                    if d.get('delete_audio'):
                        for tid in ids:
                            if any(t['id'] == tid for t in STATE['tracks']):
                                dest = remove_online_track(STATE, tid, remove_file=bool(
                                    online_media_path(next(t for t in STATE['tracks'] if t['id'] == tid))))
                                if dest:
                                    archived.append(dest)
                    STATE['artist_library'] = [
                        a for a in STATE['artist_library'] if a['id'] != artist['id']]
                    save(STATE)
                self.send({'ok': True, 'archived_count': len(archived), 'backup': backup})
                return
            if p == '/api/library/delete-imported-album':
                if d.get('confirm') != 'DELETE':
                    raise ValueError('Type DELETE to confirm removing the saved album.')
                with LOCK:
                    artist = next((a for a in STATE.get('artist_library', [])
                                  if a['id'] == d.get('artist_id')), None)
                    if not artist:
                        raise ValueError('Artist not found.')
                    before = len(artist.get('albums', []))
                    backup = preserve_backup('album-delete')
                    artist['albums'] = [a for a in artist.get(
                        'albums', []) if a['id'] != d.get('album_id')]
                    if before == len(artist['albums']):
                        raise ValueError('Album not found.')
                    save(STATE)
                self.send({'ok': True, 'backup': backup})
                return
            if p == '/api/preferences/theme':
                theme = str(d.get('theme', ''))
                if theme not in {'dark', 'light', 'barney', 'prince', 'midnight', 'terracotta', 'ocean', 'terminal', 'highcontrast', 'darkterminal'}:
                    raise ValueError('Unknown interface theme')
                with LOCK:
                    STATE.setdefault('preferences', {})['theme'] = theme
                    save(STATE)
                self.send({'theme': theme})
                return
            if p == '/api/mix/confirm-metadata':
                jid = str(d.get('job', ''))
                tid = str(d.get('track', ''))
                rid = str(d.get('recording_id', ''))
                with LOCK:
                    job = JOBS.get(jid, {})
                    mix = next((m for m in STATE['albums'] if m['id'] ==
                               job.get('mix_id') and tid in m['tracks']), None)
                    row = next((r for r in job.get('audit', []) if r['id'] == tid), None)
                    candidate = next((c for c in (row or {}).get(
                        'candidates', []) if c['id'] == rid), None)
                    if not mix or not candidate:
                        raise ValueError('Select a current scan candidate first.')
                    t = next(x for x in STATE['tracks'] if x['id'] == tid)
                    if BURN_FLOW.locked():
                        raise ValueError('Wait for the CD operation to finish.')
                    _, _, beforetracks = mix_snapshot(mix['id'])
                    qc = mix.get('audio_qc210', {})
                    qc_valid = qc.get('signature') == mastering210.snapshot(ROOT, mix, beforetracks)
                    preserve_backup('metadata')
                    t.update(title=candidate['title'], artist=candidate['artist'], recording_id=rid, master_tags_pending=True,
                             manual_metadata=True, metadata_source='MusicBrainz candidate approved by user')
                    if candidate.get('duration'):
                        t['reference_duration'] = candidate['duration']
                    row['candidates'] = []
                    row['title'] = t['title']
                    row['artist'] = t['artist']
                    if qc_valid:
                        savedrow = next((r for r in qc.get('rows', []) if r['id'] == tid), None)
                        if savedrow and savedrow.get('effective') is not None:
                            ref = t.get('reference_duration') or None
                            diff = savedrow['effective'] - ref if ref else None
                            savedrow.update(title=t['title'], artist=t['artist'], reference={
                                            'seconds': ref, 'source': 'MusicBrainz candidate approved by user'}, difference=diff, status='unknown' if diff is None else 'review' if abs(diff) > 3 else 'ok', reviewed_by_user=False)
                            _, _, aftertracks = mix_snapshot(mix['id'])
                            qc['signature'] = mastering210.snapshot(ROOT, mix, aftertracks)
                    save(STATE)
                self.send({'ok': True, 'track': mix_library25.display_track(t)})
                return
            if p == '/api/mix/normalize-analyze':
                if BURN_FLOW.locked():
                    raise ValueError('Wait for the CD operation to finish.')
                mid = str(d['album'])
                mix_snapshot(mid)
                self.send({'job': launch(analyze_normalization29, mid)})
                return
            if p in ('/api/mix/normalize-apply', '/api/mix/normalize-reset'):
                mid = str(d['album'])
                with LOCK:
                    if BURN_FLOW.locked():
                        raise ValueError('Wait for the CD operation to finish.')
                    a = next(x for x in STATE['albums'] if x['id'] == mid)
                    if p.endswith('reset'):
                        a.pop('audio_normalization', None)
                    else:
                        j = JOBS.get(str(d.get('job', '')), {})
                        if j.get('status') != 'done' or j.get('mix_id') != mid or not j.get('normalization_signature'):
                            raise ValueError('Complete loudness analysis first.')
                        _, _, _, _, signature = normalization_snapshot29(mid)
                        if signature != j['normalization_signature']:
                            raise ValueError('Mix changed. Analyze loudness again.')
                        a['audio_normalization'] = {'signature': signature, 'target': j['normalization_target'], 'gains': {
                            r['id']: r['gain_db'] for r in j['normalization_rows']}}
                    save(STATE)
                self.send({'ok': True})
                return
            if p == '/api/preferences/startup':
                with LOCK:
                    STATE.setdefault('preferences', {})['startup_tribute'] = bool(d.get('enabled'))
                    save(STATE)
                self.send({'ok': True})
                return
            if p == '/api/preferences/startup-photo':
                import io
                from PIL import Image, ImageOps
                raw = base64.b64decode(d['image'], validate=True)
                if len(raw) > 15 * 1024 * 1024:
                    raise ValueError('Photo is too large.')
                with Image.open(io.BytesIO(raw)) as im:
                    if im.width * im.height > 50000000:
                        raise ValueError('Photo dimensions too large.')
                    im = ImageOps.exif_transpose(im).convert('RGB')
                    im.thumbnail((1600, 1000))
                    im.save(DATA / 'Janette.tmp', 'JPEG', quality=88)
                os.replace(DATA / 'Janette.tmp', DATA / 'Janette.jpg')
                self.send({'ok': True})
                return
            if p == '/api/preferences/album-size':
                size = int(d['size'])
                if not 90 <= size <= 280:
                    raise ValueError('Album size must be 90–280 pixels')
                with LOCK:
                    STATE.setdefault('preferences', {})['album_size'] = size
                    save(STATE)
                self.send({'ok': True})
                return
            if p == '/api/mix/reset-track':
                if BURN_FLOW.locked():
                    raise ValueError('Wait for the current CD operation to finish.')
                mid = str(d['album'])
                tid = str(d['track'])
                with LOCK:
                    a, _, tracks = mix_snapshot(mid)
                    if tid not in a['tracks']:
                        raise ValueError('Track not in this mix.')
                    record = next(x for x in STATE['albums'] if x['id'] == mid)
                    qc = record.get('audio_qc210', {})
                    valid = qc.get('signature') == mastering210.snapshot(ROOT, a, tracks)
                    record.setdefault('audio_edits', {}).pop(tid, None)
                    record.pop('audio_normalization', None)
                    if valid:
                        row = next((r for r in qc.get('rows', []) if r['id'] == tid), None)
                        if row and row.get('actual') is not None:
                            ref = (row.get('reference') or {}).get('seconds')
                            diff = row['actual'] - ref if ref is not None else None
                            row.update(effective=row['actual'], difference=diff, status='unknown' if diff is None else 'review' if abs(
                                diff) > 3 else 'ok', reviewed_by_user=False)
                        qc['signature'] = mastering210.snapshot(ROOT, record, tracks)
                    save(STATE)
                self.send({'ok': True})
                return
            if p == '/api/mix/accept-duration':
                with LOCK:
                    a, _, tracks = mix_snapshot(str(d['album']))
                    record = next(x for x in STATE['albums'] if x['id'] == a['id'])
                    qc = record.get('audio_qc210', {})
                    if qc.get('signature') != mastering210.snapshot(ROOT, a, tracks):
                        raise ValueError('Scan current audio first.')
                    wanted = d.get('tracks') if isinstance(
                        d.get('tracks'), list) else [d.get('track')]
                    candidates = {r['id']: r for r in qc.get('rows', [])}
                    if not wanted or any(i not in candidates or candidates[i].get('status') not in ('review', 'unknown', 'accepted') for i in wanted):
                        raise ValueError('No reviewable measurement for one or more tracks.')
                    if not d.get('confirm'):
                        raise ValueError('Confirm the recording has been reviewed.')
                    for i in wanted:
                        candidates[i].update(status='accepted', reviewed_by_user=True)
                    save(STATE)
                self.send({'ok': True})
                return
            if p == '/api/mix/commit-masters':
                if BURN_FLOW.locked():
                    raise ValueError('Wait for the CD operation to finish.')
                if not d.get('confirm'):
                    raise ValueError('Confirm permanent master replacement.')
                self.send({'job': launch(commit_masters210, str(d['album']))})
                return
            if p == '/api/mix/audio-scan':
                self.send({'job': launch(scan_mix27, str(d['album']), bool(
                    d.get('online_lookup', True)), bool(d.get('match_metadata', False)))})
                return
            if p in ('/api/mix/waveform', '/api/mix/trim'):
                mid = str(d['album'])
                tid = str(d['track'])
                with LOCK:
                    a = next(x for x in STATE['albums'] if x['id'] == mid and tid in x['tracks'])
                    t = next(x.copy() for x in STATE['tracks'] if x['id'] == tid)
                if not t.get('file') or not (ROOT / t['file']).is_file():
                    raise ValueError('Import audio before editing')
                src = ROOT / t['file']
                duration = probe_duration(src)
                if p.endswith('waveform'):
                    result = audio_edit27.waveform(src, which_ffmpeg(), duration)
                    result['ranges'] = a.get('audio_edits', {}).get(tid, [[0, duration]])
                    self.send(result)
                    return
                if BURN_FLOW.locked():
                    raise ValueError('Wait for the current CD operation to finish')
                ranges = audio_edit27.validate_ranges(
                    d['ranges'], duration) if d.get('ranges') is not None else None
                with LOCK:
                    a = next(x for x in STATE['albums'] if x['id'] == mid and tid in x['tracks'])
                    _, _, currenttracks = mix_snapshot(mid)
                    qc = a.get('audio_qc210', {})
                    valid = qc.get('signature') == mastering210.snapshot(ROOT, a, currenttracks)
                    old = a.get('audio_edits', {}).get(tid)
                    if ranges is None:
                        a.setdefault('audio_edits', {}).pop(tid, None)
                    else:
                        a.setdefault('audio_edits', {})[tid] = ranges
                    if old != ranges:
                        a.pop('audio_normalization', None)
                        if valid:
                            row = next((r for r in qc.get('rows', []) if r['id'] == tid), None)
                            if row and row.get('actual') is not None:
                                effective = audio_edit27.duration_of(ranges) if ranges else duration
                                ref = row.get('reference', {}).get('seconds')
                                diff = effective - ref if ref is not None else None
                                row.update(actual=duration, effective=effective, difference=diff, status='unknown' if diff is None else 'review' if abs(
                                    diff) > 3 else 'ok', reviewed_by_user=False)
                                qc['signature'] = mastering210.snapshot(ROOT, a, currenttracks)
                    save(STATE)
                self.send({'ok': True})
                return
            if p == '/api/burn/capacity':
                if not BURN_FLOW.acquire(blocking=False):
                    raise ValueError('CD operation active; retry detection after completion.')
                try:
                    device = d.get('device_id', '')
                    self.send(dao27.capacity(device) if d.get('mode') ==
                              'dao' else native_burner.capacity(device))
                finally:
                    BURN_FLOW.release()
                return
            if p == '/api/burn/preflight':
                if BURN_FLOW.locked():
                    raise ValueError('A CD operation is already active.')
                if not d.get('device_id'):
                    raise ValueError('Select an optical drive.')
                self.send({'job': launch(do_preflight, d['album'], d['device_id'], False, int(
                    d.get('disc_target') or 0), 'dao' if d.get('mode') == 'dao' else 'tao')})
                return
            if p == '/api/burn/discard-preflight':
                token = str(d.get('preflight', ''))
                with LOCK:
                    record = PREPARED_BURNS.pop(token, None)
                if record:
                    shutil.rmtree(DATA / 'Burn Staging' / token, ignore_errors=True)
                self.send({'ok': True})
                return
            if p == '/api/burn/start':
                if BURN_FLOW.locked():
                    raise ValueError('A CD operation is already active.')
                if not d.get('confirm'):
                    raise ValueError('Confirm the prepared disc plan first.')
                token = str(d.get('preflight', ''))
                with LOCK:
                    record = PREPARED_BURNS.get(token)
                    if not record or record['album'] != d.get('album') or record['device'] != d.get('device_id'):
                        raise ValueError('Run disc preflight first.')
                self.send({'job': launch(do_prepared_burn, token, d['album'], d['device_id'], int(
                    d.get('speed') or 0), bool(d.get('eject', False)))})
                return
            if p == '/api/burn/cancel':
                self.send({'requested': native_burner.request_cancel(),
                          'note': 'Cancellation takes effect before the next track, if safe.'})
                return
            if p == '/api/discovery/search':
                category = str(d.get('category', 'artist')).lower()
                phrase = str(d.get('query', '')).strip()
                if category == 'album':
                    self.send(discovery_feeds.album_search(phrase))
                    return
                if category == 'artist':
                    self.send(discovery_feeds.artist_search(phrase))
                    return
                if category == 'song':
                    self.send(discovery_feeds.song_search(phrase))
                    return
                if category == 'genre':
                    self.send(discovery_feeds.genre_search(phrase))
                    return
                raise ValueError('Search by artist, album, song, or genre.')
            if p == '/api/discovery/artist':
                term = str(d.get('artist', '')).strip()
                if not term:
                    raise ValueError('Enter an artist name')
                self.send(artist_discovery.artist_albums(
                    term, artist_id=str(d.get('artist_id', ''))))
                return
            if p == '/api/artist/discover':
                result = artist_discovery.artist_albums(
                    str(d.get('artist', '')), artist_id=str(d.get('artist_id', '')))
                if result.get('artist'):
                    with LOCK:
                        stored = next((a for a in STATE.get('artist_library', [])
                                      if a.get('id') == result['artist'].get('id')), None)
                        if stored:
                            found = {a['id']: a for a in result.get('albums', [])}
                            changed = False
                            for b in stored.get('albums', []):
                                info = found.get(b.get('id'), {})
                                for k in ('date', 'year', 'type', 'artwork'):
                                    if not b.get(k) and info.get(k):
                                        b[k] = info[k]
                                        changed = True
                            if changed:
                                save(STATE)
                self.send(result)
                return
            if p == '/api/artist/album-tracks':
                self.send({'tracks': artist_discovery.album_tracks(
                    str(d.get('release_group_id', '')))})
                return
            if p == '/api/artist/save':
                item = d.get('artist')
                if not isinstance(item, dict) or not item.get('id') or not item.get('name'):
                    raise ValueError('Invalid artist')
                with LOCK:
                    lib = STATE.setdefault('artist_library', [])
                    existing = next((a for a in lib if a.get('id') == item['id']), None)
                    if existing:
                        existing['name'] = item['name']
                    else:
                        lib.append({'id': item['id'], 'name': item['name'], 'albums': []})
                    save(STATE)
                self.send({'ok': True})
                return
            if p == '/api/artist/import-album':
                artist_id = str(d.get('artist_id', ''))
                album = d.get('album') or {}
                if not artist_id or not isinstance(album, dict) or not album.get('id'):
                    raise ValueError('Select a valid artist and album.')
                with LOCK:
                    artist = next((a for a in STATE['artist_library']
                                  if a['id'] == artist_id), None)
                    if not artist:
                        raise ValueError('Import the artist first.')
                    existing = next((a for a in artist.get('albums', [])
                                    if a['id'] == album['id']), None)
                if existing:
                    self.send({'album': existing, 'duplicate': True})
                    return
                tracks = album.get('tracks') or artist_discovery.album_tracks(album['id'])
                if not tracks:
                    raise ValueError('Album has no available verified tracklist.')
                stored = {k: album.get(k)
                          for k in ('id', 'title', 'year', 'date', 'type', 'artwork')}
                stored.update(imported=True, artist=artist['name'], tracks=tracks)
                with LOCK:
                    artist = next(a for a in STATE['artist_library'] if a['id'] == artist_id)
                    existing = next((a for a in artist['albums'] if a['id'] == album['id']), None)
                    if not existing:
                        artist['albums'].append(stored)
                    else:
                        stored = existing
                    save(STATE)
                threading.Thread(target=artist_cover_path, args=(album['id'],), daemon=True).start()
                self.send({'album': stored, 'duplicate': bool(existing)})
                return
            if p == '/api/artist/link':
                with LOCK:
                    hit = None
                    for artist in STATE.setdefault('artist_library', []):
                        for release in artist.get('albums', []):
                            if release.get('id') == d.get('album_id'):
                                hit = next((t for idx, t in enumerate(release.get('tracks', [])) if (d.get('recording_id') and t.get(
                                    'recording_id') == d.get('recording_id')) or (not d.get('recording_id') and idx == int(d.get('track_index', -1)))), None)
                                break
                    if hit is None:
                        raise ValueError('Track not found in saved artist library.')
                    url = str(d.get('url', ''))
                    if url and not youtube_id(url):
                        raise ValueError('Use an actual YouTube video link.')
                    hit.update(youtube_id=youtube_id(url), youtube_url=url,
                               video_match_verified=bool(d.get('verified', False)))
                    save(STATE)
                self.send({'ok': True})
                return
            if p == '/api/artist/import-audio':
                artist_id = str(d.get('artist_id', ''))
                album_id = str(d.get('album_id', ''))
                index = int(d.get('track_index', -1))
                with LOCK:
                    artist = next((a for a in STATE.get('artist_library', [])
                                  if a['id'] == artist_id), None)
                    release = next((a for a in artist.get('albums', []) if a['id']
                                   == album_id), None) if artist else None
                    if not release or not release.get('imported'):
                        raise ValueError('Import the artist and album before importing tracks.')
                    if not 0 <= index < len(release['tracks']):
                        raise ValueError('Track not found.')
                    track = release['tracks'][index]
                    url = str(track.get('youtube_url') or '')
                    vid = youtube_id(url)
                    if not vid or not yt_host(url):
                        raise ValueError('Use Find Video to link a valid YouTube video first.')
                    existing = next((t for t in STATE['tracks']
                                    if t.get('youtube_id') == vid), None)
                    if existing:
                        track['local_track_id'] = existing['id']
                        save(STATE)
                        self.send({'duplicate': True, 'track': existing})
                        return
                    t = {'id': uid(), 'title': str(track.get('title') or 'Untitled')[:200],
                         'artist': artist['name'], 'album': release['title'],
                         'reference_duration': float(track.get('duration') or 0), 'duration': float(track.get('duration') or 0), 'url': url, 'youtube_id': vid,
                         'file': '', 'status': 'downloading', 'origin': 'Artist Library', 'import_bucket': 'online',
                         'artist_album_id': album_id, 'artist_id': artist_id, 'recording_id': track.get('recording_id', '')}
                    STATE['tracks'].append(t)
                    STATE.setdefault('youtube_ids', {})[vid] = t['id']
                    track['local_track_id'] = t['id']
                    save(STATE)
                self.send({'job': launch(do_fetch, t['id']), 'track': t})
                return
            if p == '/api/artist/add-to-mix':
                dtrack = d.get('track') or {}
                with LOCK:
                    existing = next((t for t in STATE['tracks'] if (dtrack.get('local_track_id') and t['id'] == dtrack.get('local_track_id')) or (dtrack.get('recording_id') and t.get(
                        'recording_id') == dtrack.get('recording_id')) or (dtrack.get('youtube_id') and (t.get('youtube_id') == dtrack['youtube_id'] or youtube_id(t.get('url')) == dtrack['youtube_id']))), None)
                    if not existing:
                        existing = {'id': uid(), 'recording_id': dtrack.get('recording_id', ''), 'title': str(dtrack.get('title', '')),
                                    'artist': str(dtrack.get('artist', '')), 'album': str(dtrack.get('album', '')),
                                    'reference_duration': float(dtrack.get('duration') or 0), 'duration': float(dtrack.get('duration') or 0), 'youtube_id': dtrack.get('youtube_id', ''),
                                    'url': dtrack.get('youtube_url', ''), 'source_type': 'youtube_reference',
                                    'status': 'requires audio import', 'file': '', 'origin': 'Artist Library'}
                        STATE['tracks'].append(existing)
                    a = next(x for x in STATE['albums'] if x['id'] == d.get('album_id'))
                    if existing['id'] not in a['tracks']:
                        a['tracks'].append(existing['id'])
                    save(STATE)
                self.send({'track': existing})
                return
            if p == '/api/catalog/remove-source':
                target = str(d.get('folder', '')).strip()
                if canonical_path(target) in {canonical_path(x) for x in BUILTIN_SOURCES}:
                    raise ValueError('Built-in music sources cannot be removed.')
                with LOCK:
                    STATE['library_sources'] = [x for x in STATE.get(
                        'library_sources', []) if x.casefold() != target.casefold()]
                    # Unregister its catalog entries unless currently used by a burn mix. Keep original media untouched.
                    selected = {tid for a in STATE['albums'] for tid in a['tracks']}
                    target_prefix = target.replace('\\', '/').rstrip('/').casefold() + '/'
                    STATE['tracks'] = [t for t in STATE['tracks'] if t['id'] in selected or not str(
                        t.get('source_path', '')).replace('\\', '/').casefold().startswith(target_prefix)]
                    save(STATE)
                self.send({'ok': True})
                return
            if p == '/api/catalog/select-folder':
                path = choose_folder()
                if not path:
                    self.send({'cancelled': True})
                    return
                self.send({'job': launch(do_scan, path), 'folder': path})
                return
            if p == '/api/catalog/scan-folder':
                path = str(d.get('folder', '')).strip()
                if not path:
                    raise ValueError('Enter or choose a folder.')
                if not Path(path).is_dir():
                    raise ValueError('Folder not found: ' + path)
                self.send({'job': launch(do_scan, path), 'folder': path})
                return
            if p == '/api/youtube/import':
                url = str(d.get('url', '')).strip()
                vid = youtube_id(url)
                if not vid or not yt_host(url):
                    raise ValueError('Select a valid YouTube video.')
                with LOCK:
                    existing = next((t for t in STATE['tracks'] if t.get(
                        'youtube_id') == vid or youtube_id(t.get('url')) == vid), None)
                    if existing:
                        self.send({'duplicate': True, 'track': existing})
                        return
                    matches = duplicate_match(d.get('title', ''), d.get(
                        'artist', ''), d.get('duration', 0))
                    if matches and not d.get('allow_duplicate'):
                        self.send({'possible_duplicates': matches, 'requires_confirmation': True})
                        return
                    t = {'id': uid(), 'title': str(d.get('title') or 'YouTube import')[:200],
                         'artist': str(d.get('artist') or '')[:200],
                         'duration': float(d.get('duration') or 0), 'url': url, 'youtube_id': vid,
                         'file': '', 'status': 'downloading', 'origin': 'YouTube discovery', 'import_bucket': 'youtube'}
                    STATE['tracks'].append(t)
                    STATE.setdefault('youtube_ids', {})[vid] = t['id']
                    save(STATE)
                self.send({'job': launch(do_fetch, t['id']), 'track': t})
                return
            if p == '/api/youtube/import-batch':
                videos = d.get('videos')
                if not isinstance(videos, list) or not 1 <= len(videos) <= 100:
                    raise ValueError('Select between 1 and 100 videos.')
                ids = []
                skipped = []
                with LOCK:
                    for video in videos:
                        if not isinstance(video, dict):
                            continue
                        url = str(video.get('url', '')).strip()
                        vid = youtube_id(url)
                        if not vid or not yt_host(url):
                            continue
                        existing = next((t for t in STATE['tracks'] if t.get(
                            'youtube_id') == vid or youtube_id(t.get('url')) == vid), None)
                        if existing:
                            if existing.get('status') == 'error' and not (existing.get('file') and (ROOT / existing['file']).exists()):
                                existing['status'] = 'downloading'
                                ids.append(existing['id'])
                            else:
                                skipped.append(vid)
                            continue
                        t = {'id': uid(), 'title': str(video.get('title') or 'YouTube import')[:200],
                             'artist': str(video.get('artist') or video.get('channel') or '')[:200],
                             'duration': float(video.get('duration') or 0), 'url': url, 'youtube_id': vid,
                             'file': '', 'status': 'downloading', 'origin': 'YouTube discovery', 'import_bucket': 'youtube'}
                        STATE['tracks'].append(t)
                        STATE['youtube_ids'][vid] = t['id']
                        ids.append(t['id'])
                    save(STATE)
                if not ids:
                    self.send({'count': 0, 'skipped': len(skipped),
                              'message': 'All selected videos are already imported.'})
                    return
                self.send({'job': launch(do_bulk, ids), 'count': len(ids), 'skipped': len(skipped)})
                return
            if p == '/api/bulk':
                urls = list(dict.fromkeys(str(d.get('urls', '')).strip().splitlines()))
                urls = [u.strip() for u in urls if u.strip()]
                if not urls or len(urls) > 150:
                    raise ValueError('Paste between 1 and 150 YouTube URLs, one per line.')
                if any(not yt_host(u) for u in urls):
                    raise ValueError('Every line must be a direct HTTPS YouTube URL.')
                ids = []
                mix_ids = []
                with LOCK:
                    for n, u in enumerate(urls, 1):
                        vid = youtube_id(u)
                        existing = next((t for t in STATE['tracks'] if t.get(
                            'youtube_id') == vid or youtube_id(t.get('url')) == vid), None)
                        if existing:
                            mix_ids.append(existing['id'])
                            continue
                        t = {'id': uid(), 'title': f'YouTube import {n}', 'artist': 'Pending metadata',
                             'duration': 0, 'url': u, 'file': '', 'status': 'not imported', 'origin': 'YouTube bulk import', 'youtube_id': vid, 'import_bucket': 'youtube'}
                        STATE['tracks'].append(t)
                        ids.append(t['id'])
                        mix_ids.append(t['id'])
                    if d.get('addToAlbum'):
                        a = next(x for x in STATE['albums'] if x['id'] == d['addToAlbum'])
                        for tid in mix_ids:
                            if tid not in a['tracks']:
                                a['tracks'].append(tid)
                        mix_library25.clean_mix_tracks(STATE, a)
                    save(STATE)
                self.send({'job': launch(do_bulk, ids), 'count': len(ids)} if ids else {
                          'count': 0, 'message': 'All links already imported.'})
                return
            if p == '/api/tracks':
                t = {'id': uid(), 'title': str(d.get('title', 'Untitled')).strip()[:200], 'artist': str(d.get('artist', 'Unknown')).strip()[:200],
                     'duration': float(d.get('duration') or 0), 'url': str(d.get('url', '')).strip(), 'file': '', 'status': 'not imported', 'origin': 'Added in studio'}
                with LOCK:
                    STATE['tracks'].append(t)
                    save(STATE)
                self.send({'track': t})
                return
            if p == '/api/catalog/repair-tags':
                # Re-tag only library tracks lacking an artist, no modification to source files.
                fixed = 0
                with LOCK:
                    for t in STATE['tracks']:
                        if not t.get('source_path') or t.get('manual_metadata') or t.get('artist'):
                            continue
                        artist, title, dur, source, album = tagged_track(t['source_path'])
                        if artist:
                            t.update(artist=artist, metadata_source=source)
                            fixed += 1
                    save(STATE)
                self.send({'fixed': fixed})
                return
            if p == '/api/tracks/edit':
                with LOCK:
                    t = next(x for x in STATE['tracks'] if x['id'] == d['id'])
                    for k in ('title', 'artist', 'url'):
                        if k in d:
                            t[k] = str(d[k])[:300]
                    if any(k in d for k in ('title', 'artist')):
                        t.update(manual_metadata=True, master_tags_pending=True)
                    save(STATE)
                self.send({'ok': True})
                return
            if p == '/api/tracks/fetch':
                with LOCK:
                    t = next(x for x in STATE['tracks'] if x['id'] == d['id'])
                if not yt_host(t.get('url', '')):
                    raise ValueError('Paste a direct HTTPS YouTube watch link first.')
                self.send({'job': launch(do_fetch, t['id'])})
                return
            if p == '/api/mix-artwork':
                mid = str(d.get('id', ''))
                if not re.fullmatch(r'[a-f0-9]{12}', mid):
                    raise ValueError('Invalid mix ID')
                with LOCK:
                    if not any(a['id'] == mid for a in STATE['albums']):
                        raise ValueError('Mix not found')
                covers = DATA / 'Mix Covers'
                covers.mkdir(parents=True, exist_ok=True)
                if d.get('remove'):
                    for f in covers.glob(mid + '.*'):
                        if f.suffix in ('.jpg', '.png', '.webp'):
                            f.unlink()
                    with LOCK:
                        next(a for a in STATE['albums'] if a['id'] == mid).pop('artwork', None)
                        save(STATE)
                    self.send({'ok': True})
                    return
                binary = base64.b64decode(d.get('data', ''), validate=True)
                if len(binary) > 5 * 1024 * 1024:
                    raise ValueError('Art file exceeds 5 MB')
                if binary.startswith(b'\xff\xd8\xff'):
                    ext = '.jpg'
                elif binary.startswith(b'\x89PNG\r\n\x1a\n'):
                    ext = '.png'
                elif binary.startswith(b'RIFF') and binary[8:12] == b'WEBP':
                    ext = '.webp'
                else:
                    raise ValueError('Use JPEG, PNG or WebP artwork')
                for f in covers.glob(mid + '.*'):
                    if f.suffix in ('.jpg', '.png', '.webp'):
                        f.unlink()
                (covers / (mid + ext)).write_bytes(binary)
                with LOCK:
                    next(a for a in STATE['albums'] if a['id'] == mid)['artwork'] = True
                    save(STATE)
                self.send({'ok': True})
                return
            if p == '/api/albums':
                a = {'id': uid(), 'title': str(d.get('title', 'AVALONian Mix'))[:120], 'number': str(d.get('number', '01'))[:8],
                     'subtitle': str(d.get('subtitle', 'New Mix'))[:200], 'tracks': []}
                with LOCK:
                    STATE['albums'].append(a)
                    STATE['current'] = a['id']
                    save(STATE)
                # A CD mix is a database playlist, not a duplicate physical music source.
                self.send({'album': a})
                return
            if p == '/api/albums/duplicate':
                with LOCK:
                    orig = next((x for x in STATE['albums'] if x['id'] == d.get('id')), None)
                    if not orig:
                        raise ValueError('Mix not found')
                    a = {**orig, 'id': uid(), 'number': str(len(STATE['albums']) + 1).zfill(2),
                         'subtitle': orig.get('subtitle', '') + ' (copy)', 'tracks': list(orig.get('tracks', [])), 'audio_edits': json.loads(json.dumps(orig.get('audio_edits', {}))), 'audio_normalization': json.loads(json.dumps(orig.get('audio_normalization', {})))}
                    STATE['albums'].append(a)
                    STATE['current'] = a['id']
                    save(STATE)
                self.send({'album': a})
                return
            if p == '/api/albums/save':
                with LOCK:
                    a = next((x for x in STATE['albums'] if x['id'] == d.get('id')), None)
                    if not a:
                        raise ValueError('Mix not found')
                    for k in ('title', 'number', 'subtitle'):
                        if k in d:
                            a[k] = str(d[k])[:200]
                    mix_library25.clean_mix_tracks(STATE, a)
                    a['saved_at'] = time.strftime('%Y-%m-%d %H:%M:%S')
                    save(STATE)
                self.send({'ok': True, 'album': a})
                return
            if p == '/api/albums/edit':
                with LOCK:
                    a = next(x for x in STATE['albums'] if x['id'] == d['id'])
                    for k in ('title', 'number', 'subtitle'):
                        if k in d:
                            a[k] = str(d[k])[:200]
                    save(STATE)
                self.send({'ok': True})
                return
            if p == '/api/albums/delete':
                with LOCK:
                    STATE['albums'] = [a for a in STATE['albums'] if a['id'] != d['id']]
                    if not STATE['albums']:
                        STATE['albums'] = [{'id': uid(), 'title': 'AVALONian Mix',
                                            'subtitle': 'New Mix', 'number': '01', 'tracks': []}]
                    STATE['current'] = STATE['albums'][0]['id']
                    save(STATE)
                self.send({'ok': True})
                return
            if p == '/api/albums/selection':
                with LOCK:
                    if not any(a['id'] == d['id'] for a in STATE['albums']):
                        raise ValueError('Album not found')
                    STATE['current'] = d['id']
                    save(STATE)
                self.send({'ok': True})
                return
            if p == '/api/albums/track':
                with LOCK:
                    a = next(x for x in STATE['albums'] if x['id'] == d['album'])
                    if not any(t['id'] == d['track'] for t in STATE['tracks']):
                        raise ValueError('Track not found')
                    if d.get('action') == 'add':
                        target = next(t for t in STATE['tracks'] if t['id'] == d['track'])
                        if d['track'] not in a['tracks']:
                            def norm(v): return re.sub(r'[^a-z0-9]+', '', str(v or '').casefold())
                            matches = [x for x in STATE['tracks'] if x['id'] in a['tracks'] and
                                       norm(x.get('title')) == norm(target.get('title')) and
                                       norm(x.get('artist')) == norm(target.get('artist')) and
                                       norm(target.get('title')) and norm(target.get('artist')) and
                                       (not x.get('duration') or not target.get('duration') or abs(float(x['duration']) - float(target['duration'])) < 8)]
                            if matches and not d.get('allow_duplicate'):
                                self.send(
                                    {'possible_duplicate': matches[0]['title'], 'requires_confirmation': True})
                                return
                            mix_library25.clean_track(
                                target, artists=STATE.get('artist_library', []))
                            a['tracks'].append(d['track'])
                    elif d.get('action') == 'remove':
                        a['tracks'] = [i for i in a['tracks'] if i != d['track']]
                        a.get('audio_edits', {}).pop(d['track'], None)
                    elif d.get('action') in ('up', 'down'):
                        pos = a['tracks'].index(d['track'])
                        other = pos + (-1 if d['action'] == 'up' else 1)
                        if 0 <= other < len(a['tracks']):
                            a['tracks'][pos], a['tracks'][other] = a['tracks'][other], a['tracks'][pos]
                    save(STATE)
                self.send({'ok': True})
                return
            if p == '/api/albums/shuffle':
                import random
                with LOCK:
                    a = next(x for x in STATE['albums'] if x['id'] == d['album'])
                    before = list(a['tracks'])
                    random.shuffle(a['tracks'])
                    if len(set(before)) > 1 and a['tracks'] == before:
                        a['tracks'] = before[1:] + before[:1]
                    save(STATE)
                self.send({'ok': True, 'tracks': a['tracks']})
                return
            if p == '/api/albums/reorder':
                with LOCK:
                    a = next(x for x in STATE['albums'] if x['id'] == d['album'])
                    ids = d.get('tracks')
                    if not isinstance(ids, list) or sorted(ids) != sorted(a['tracks']):
                        raise ValueError('Reorder list must match album tracks.')
                    a['tracks'] = ids
                    save(STATE)
                self.send({'ok': True})
                return
            if p == '/api/albums/export':
                self.send({'error': 'WAV folder export was retired. Use Check & Burn CD.'}, 410)
                return
            self.send({'error': 'Not found'}, 404)
        except Exception as e:
            self.send({'error': str(e)}, 400)


def main():
    server = ThreadingHTTPServer(('127.0.0.1', 0), Handler)
    addr = f'http://127.0.0.1:{server.server_port}/'
    print('AVALONian CD Studio:', addr, flush=True)

    def launch():
        if sys.platform == 'win32':
            try:
                import winsound
                winsound.PlaySound(str(ROOT / 'app' / 'startup211.wav'),
                                   winsound.SND_FILENAME | winsound.SND_ASYNC | winsound.SND_NODEFAULT)
            except Exception as exc:
                print('Startup sound:', exc, flush=True)
        webbrowser.open(addr)
    threading.Timer(1.0, launch).start()
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == '__main__':
    main()
