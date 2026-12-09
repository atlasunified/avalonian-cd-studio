"""Optional discovery adapters. Metadata only; never downloads media."""
import re
import json
import time
import threading
import urllib.parse
from pathlib import Path
from datetime import datetime, timezone
try:
    from . import discovery_feeds
except ImportError:
    import discovery_feeds
CACHE = Path(__file__).resolve().parent.parent / 'Data' / 'Discovery Cache'
LOCK = threading.RLock()
COUNTRIES = discovery_feeds.VALID_COUNTRIES | {
    'kr', 'in', 'za', 'nl', 'it', 'se', 'no', 'nz', 'pt', 'ec', 've', 'do', 'pr', 'ph', 'id', 'th', 'tr'}
BILLBOARD = {'hot-100': 'Hot 100', 'billboard-200': 'Billboard 200', 'billboard-global-200': 'Global 200', 'billboard-global-excl-us': 'Global Excl. US', 'hot-latin-songs': 'Hot Latin Songs',
             'latin-albums': 'Top Latin Albums', 'country-songs': 'Hot Country Songs', 'rock-songs': 'Hot Rock & Alternative Songs', 'r-b-hip-hop-songs': 'Hot R&B/Hip-Hop Songs', 'dance-electronic-songs': 'Hot Dance/Electronic Songs'}


def cached(key, fetch, ttl=1800):
    path = CACHE / (key + '.json')

    def read():
        try:
            return json.loads(path.read_text(encoding='utf-8'))
        except (OSError, ValueError):
            return None
    old = read()
    if old and time.time() - old.get('retrieved_at', 0) < ttl:
        return old
    try:
        result = fetch()
        result['retrieved_at'] = time.time()
        result['reporting_date'] = datetime.now(timezone.utc).strftime('%Y-%m-%d')
        with LOCK:
            CACHE.mkdir(parents=True, exist_ok=True)
            tmp = path.with_suffix('.tmp')
            tmp.write_text(json.dumps(result, ensure_ascii=False), encoding='utf-8')
            tmp.replace(path)
        return result
    except Exception as exc:
        if old:
            return {**old, 'cached': True, 'warning': str(exc)}
        raise


def country(value):
    v = str(value).lower()
    return v if v in COUNTRIES else 'us'


def yt():
    try:
        from ytmusicapi import YTMusic
    except ImportError:
        raise RuntimeError(
            'YouTube Music discovery dependency is missing. Restart using START.bat.')
    return YTMusic()


def image(row):
    thumbs = row.get('thumbnails') or row.get('thumbnail') or []
    if isinstance(thumbs, dict):
        thumbs = thumbs.get('thumbnails', [])
    if isinstance(thumbs, str):
        return thumbs
    return next((t.get('url', '') for t in reversed(thumbs) if isinstance(t, dict) and t.get('url')), '')


def names(row):
    a = row.get('artists') or row.get('artist') or row.get('author') or ''
    if isinstance(a, str):
        return a
    if isinstance(a, dict):
        return a.get('name', '')
    return ', '.join(x.get('name', '') if isinstance(x, dict) else str(x) for x in a)


def clean_credit(value):
    if isinstance(value, str):
        return value.strip()
    if isinstance(value, dict):
        return str(value.get('name') or '').strip()
    if isinstance(value, list):
        return next((name for x in value if (name := clean_credit(x))), '')
    return ''


def artist_credit(video_id, browse_id):
    if re.fullmatch(r'[A-Za-z0-9_-]{11}', str(video_id)):
        result = yt().get_song(video_id)
        details = result.get('videoDetails') or {}
        author = str(details.get('author') or '').strip()
        return {'artist': re.sub(r'\s+-\s+Topic$', '', author).strip() if re.search(r'\s+-\s+Topic$', author, re.I) else ''}
    if re.fullmatch(r'MPRE[A-Za-z0-9_-]{4,150}', str(browse_id)):
        return {'artist': clean_credit(yt().get_album(browse_id).get('artists'))}
    if re.fullmatch(r'UC[A-Za-z0-9_-]{8,150}', str(browse_id)):
        return {'artist': str(yt().get_artist(browse_id).get('name') or '').strip()}
    return {'artist': ''}


def normalize(row):
    if not isinstance(row, dict):
        return None
    p = str(row.get('playlistId') or '')
    v = str(row.get('videoId') or '')
    b = str(row.get('browseId') or '')
    if not p and b.startswith('VL'):
        p = b[2:]
    if p.startswith('VL'):
        p = p[2:]
    if not re.fullmatch(r'[A-Za-z0-9_-]{8,160}', p):
        p = ''
    if not re.fullmatch(r'[A-Za-z0-9_-]{11}', v):
        v = ''
    title = row.get('title') or row.get('name') or (names(row) if not p and not v else '')
    if not isinstance(title, str) or not title:
        return None
    duration = row.get('duration_seconds') or 0
    try:
        duration = float(duration)
    except (TypeError, ValueError):
        duration = 0
    if not duration and isinstance(row.get('duration'), str):
        try:
            for part in row['duration'].split(':'):
                duration = duration * 60 + int(part)
        except ValueError:
            duration = 0
    rank = row.get('rank')
    rank = int(rank) if str(rank).isdigit() else None
    # YouTube Music uses different shapes for home rows, artist search and charts.
    # Never infer an artist from the track title merely because a videoId is absent.
    explicit = str(row.get('resultType') or row.get('type') or '').lower()
    structured = clean_credit(row.get('artists'))
    primary = structured or clean_credit(row.get('artist')) or clean_credit(row.get('author'))
    # Explicit song/video and album identity outrank an artist channel browse ID.
    kind = 'playlist' if p else 'song' if v or explicit in {'song', 'video'} else 'album' if explicit == 'album' or b.startswith('MPRE') else 'artist' if explicit == 'artist' or (
        b.startswith('UC') and not (primary and primary.casefold() != title.casefold())) else 'playlist' if explicit == 'playlist' else 'song' if primary and title != primary else 'unknown'
    artist_name = (structured or title) if kind == 'artist' else primary if primary.casefold(
    ) != title.casefold() else ''
    return {'title': title, 'artist': names(row), 'artist_name': artist_name, 'artist_credit': artist_name if kind != 'playlist' else '', 'artwork': image(row), 'playlist_id': p, 'video_id': v, 'browse_id': b, 'duration': duration, 'rank': rank, 'type': kind, 'url': ('https://music.youtube.com/playlist?list=' + p if p else 'https://www.youtube.com/watch?v=' + v if v else 'https://music.youtube.com/browse/' + urllib.parse.quote(b, safe='') if b else '')}


def yt_sections(data):
    sections = []
    if isinstance(data, dict):
        data = [{'title': k, 'contents': v} for k, v in data.items() if k != 'countries']
    for section in data or []:
        if not isinstance(section, dict):
            continue
        raw = section.get('contents') or []
        if isinstance(raw, dict):
            raw = raw.get('items') or raw.get('contents') or raw.get('playlists') or []
        if not isinstance(raw, list):
            continue
        items = [n for r in raw if (n := normalize(r))]
        if items:
            sections.append({'title': section.get('title', 'Music').replace(
                '_', ' ').title(), 'items': items})
    return sections


def youtube_charts(code):
    code = country(code)
    c = 'ZZ' if code == 'worldwide' else code.upper()

    def load():
        sections = yt_sections(yt().get_charts(c))
        if not sections:
            raise RuntimeError('No chart playlists returned for this region.')
        return {'source': 'YouTube Music charts (unofficial client)', 'country': c, 'sections': sections, 'date_note': 'Retrieved date; playlist order is provided by YouTube, not an independently verified chart rank.', 'url': 'https://charts.youtube.com/'}
    return cached('v29-youtube-charts-' + c, load)


def youtube_home():
    def load():
        sections = yt_sections(yt().get_home(limit=15))
        if not sections:
            raise RuntimeError('YouTube Music did not return a home feed.')
        return {'source': 'YouTube Music public home feed (unofficial client)', 'sections': sections, 'date_note': 'Public feed; not personalized or guaranteed country-specific.', 'url': 'https://music.youtube.com/'}
    return cached('v211-youtube-home', load)


def youtube_search(query, kind):
    query = str(query).strip()[:200]
    if len(query) < 2:
        raise ValueError('Enter at least two characters.')
    kind = kind if kind in {'songs', 'videos', 'albums', 'artists', 'playlists'} else 'playlists'
    return {'source': 'YouTube Music search (unofficial client)', 'items': [n for r in yt().search(query, filter=kind, limit=40) if (n := normalize(r))]}


def playlist(pid):
    pid = str(pid).removeprefix('VL')
    if not re.fullmatch(r'[A-Za-z0-9_-]{8,160}', pid):
        raise ValueError('Invalid playlist ID.')

    def load():
        try:
            p = yt().get_playlist(pid, limit=100)
        except Exception:
            import yt_dlp
            with yt_dlp.YoutubeDL({'quiet': True, 'no_warnings': True, 'skip_download': True, 'extract_flat': 'in_playlist', 'playlistend': 100, 'socket_timeout': 10, 'retries': 0}) as dl:
                data = dl.extract_info(
                    'https://www.youtube.com/playlist?list=' + pid, download=False) or {}
            p = {'title': data.get('title', 'Playlist'), 'tracks': [{'videoId': v.get('id'), 'title': v.get('title'), 'artist': v.get('channel') or v.get(
                'uploader'), 'duration_seconds': v.get('duration'), 'thumbnails': v.get('thumbnails')} for v in data.get('entries', []) if isinstance(v, dict)]}
        return {'source': 'YouTube Music playlist', 'title': p.get('title', 'Playlist'), 'artwork': image(p), 'url': 'https://music.youtube.com/playlist?list=' + pid, 'items': [n for r in p.get('tracks', []) if (n := normalize(r)) and n['video_id']]}
    return cached('v29-playlist-' + pid, load)


def directory(code):
    code = country(code)
    region = 'global' if code == 'worldwide' else code
    return {'billboard': [{'title': name, 'url': 'https://www.billboard.com/charts/' + slug + '/'} for slug, name in BILLBOARD.items()],
            'spotify': [{'title': 'Spotify daily top songs', 'url': f'https://charts.spotify.com/charts/view/regional-{region}-daily/latest'}, {'title': 'Spotify weekly top songs', 'url': f'https://charts.spotify.com/charts/view/regional-{region}-weekly/latest'}, {'title': 'Spotify all charts', 'url': 'https://charts.spotify.com/'}],
            'samsung': [{'title': 'Samsung Music — Spotify recommendations', 'url': 'https://www.samsung.com/us/support/owners/app/samsung-music'}, {'title': 'Spotify charts', 'url': 'https://charts.spotify.com/'}],
            'other': [{'title': 'Shazam charts', 'url': 'https://www.shazam.com/charts/top-200'}, {'title': 'Official Charts (UK)', 'url': 'https://www.officialcharts.com/charts/'}, {'title': 'Billboard charts directory', 'url': 'https://www.billboard.com/charts/'}, {'title': 'YouTube Charts', 'url': 'https://charts.youtube.com/'}, {'title': 'Apple Music charts', 'url': f'https://music.apple.com/{region if region != "global" else "us"}/charts'}]}


GENRES213 = ('All genres', 'Pop', 'Hip-Hop', 'Rap', 'R&B', 'Soul', 'Rock', 'Classic Rock', 'Alternative Rock', 'Indie Rock', 'Punk', 'Metal', 'Grunge', 'Country', 'Americana', 'Folk', 'Jazz', 'Blues', 'Disco', 'Funk',
             'Electronic', 'House', 'Techno', 'Dance', 'Reggae', 'Ska', 'Latin', 'Reggaeton', 'Salsa', 'Cumbia', 'Vallenato', 'Bachata', 'Merengue', 'Regional Mexican', 'K-Pop', 'J-Pop', 'Classical', 'Gospel', 'Soundtracks')


def browse_playlists(genre, era, market='us'):
    """Search actual provider playlists on demand. Era terms are search terms, not verified release years."""
    from datetime import date
    genre = str(genre)
    era = str(era)
    market = country(market)
    if genre not in GENRES213:
        raise ValueError('Choose a supported genre.')
    if era != 'All years' and not (re.fullmatch(r'(?:19[4-9]0|20[0-2]0)s', era) or re.fullmatch(r'\d{4}', era) and 1940 <= int(era) <= date.today().year):
        raise ValueError('Choose a supported year or decade.')
    base = ' '.join(x for x in (genre if genre != 'All genres' else '',
                    era if era != 'All years' else '') if x) or 'music'
    key = 'v213-playlists-' + re.sub(r'[^a-z0-9]+', '-', base.lower()) + '-' + market

    def load():
        sections = []
        errors = []
        seen = set()
        client = yt()
        for heading, suffix in [('Essential playlists', 'greatest hits'), ('Deep cuts & discoveries', 'deep cuts'), ('Mixes & collections', 'music mix')]:
            query = base + ' ' + suffix
            try:
                rows = client.search(query, filter='playlists', limit=30)
                items = []
                for raw in rows:
                    row = normalize(raw)
                    if row and row['playlist_id'] and row['playlist_id'] not in seen:
                        seen.add(row['playlist_id'])
                        items.append(row)
                if items:
                    sections.append({'title': heading + ' · ' + base, 'items': items})
            except Exception as exc:
                errors.append(heading + ': ' + str(exc))
        if not sections and errors:
            raise RuntimeError('; '.join(errors))
        return {'source': 'YouTube Music playlist search (unofficial client)', 'sections': sections, 'errors': errors, 'query': base, 'date_note': 'Search results, not chart ranks or independently verified release dates. Market selection applies to the separate regional charts.'}
    return cached(key, load)
