"""Version 2 music discovery. Apple promotional RSS charts (attributed), MusicBrainz releases.
Feeds are optional; failures never affect the local CD studio.
"""
import json
import time
import urllib.request
import urllib.parse
import threading
from pathlib import Path
from datetime import datetime, timezone

_CACHE = {}
_LOCK = threading.RLock()
UA = 'AVALONianCDStudio/2.0 (local-first personal media library)'
VALID_COUNTRIES = {'us', 'co', 'gb', 'ca', 'mx', 'es', 'br', 'de', 'fr', 'jp', 'au', 'ar', 'cl', 'pe', 'worldwide',
                   'kr', 'in', 'za', 'nl', 'it', 'se', 'no', 'nz', 'pt', 'ec', 've', 'do', 'pr', 'ph', 'id', 'th', 'tr'}


def _fetch(url, ttl=3600):
    with _LOCK:
        previous = _CACHE.get(url)
        if previous and time.time() - previous[0] < ttl:
            return previous[1]
    req = urllib.request.Request(url, headers={'User-Agent': UA, 'Accept': 'application/json'})
    with urllib.request.urlopen(req, timeout=6) as r:
        data = json.load(r)
    with _LOCK:
        _CACHE[url] = (time.time(), data)
    return data


def _country(code):
    code = (code or 'us').lower()
    return code if code in VALID_COUNTRIES and code != 'worldwide' else 'us'


def chart(country='us', kind='songs', count=50):
    if str(country).lower() == 'worldwide':
        raise ValueError('Apple Music RSS supports regional storefronts only.')
    country = _country(country)
    kind = 'albums' if kind == 'albums' else 'songs'
    count = min(max(int(count), 10), 100)
    urls = [f'https://rss.marketingtools.apple.com/api/v2/{country}/music/most-played/{count}/{kind}.json',
            f'https://rss.applemarketingtools.com/api/v2/{country}/music/most-played/{count}/{kind}.json']
    cache_dir = Path(__file__).resolve().parent.parent / 'Data' / 'Discovery Cache'
    cache_file = cache_dir / f'apple-v23-{country}-{kind}-{count}.json'
    error = None
    for url in urls:
        try:
            data = _fetch(url, ttl=1800)
            if not isinstance(data.get('feed', {}).get('results', None), list):
                raise ValueError('Provider returned an unexpected chart response')
            break
        except Exception as exc:
            error = exc
    else:
        if cache_file.is_file():
            result = json.loads(cache_file.read_text(encoding='utf-8'))
            result['date_note'] = 'Cached results, not live; ' + result.get('date_note', '')
            result['cached'] = True
            return result
        raise RuntimeError(f'Apple Music RSS feeds unavailable: {error}')
    entries = []
    for i, r in enumerate(data.get('feed', {}).get('results', []), 1):
        if not isinstance(r, dict) or not r.get('name'):
            continue
        genres = r.get('genres') or []
        if not isinstance(genres, list):
            genres = []
        entries.append({'rank': i, 'title': r.get('name', ''), 'artist': r.get('artistName') or '', 'album': r.get('name', '') if kind == 'albums' else '',
                        'artwork': r.get('artworkUrl100', ''), 'url': r.get('url', ''), 'genre': ', '.join(g.get('name', '') for g in genres if isinstance(g, dict) and g.get('name')),
                        'date': r.get('releaseDate', ''), 'id': r.get('id', '')})
    result = {'source': 'Apple Music promotional RSS', 'country': country.upper(), 'kind': kind, 'items': entries,
              'reporting_date': datetime.now(timezone.utc).strftime('%Y-%m-%d'),
              'date_note': 'Retrieved date; the feed does not identify a chart-period end date',
              'url': url}
    try:
        cache_dir.mkdir(parents=True, exist_ok=True)
        with _LOCK:
            temp = cache_file.with_suffix('.tmp')
            temp.write_text(json.dumps(result, ensure_ascii=False), encoding='utf-8')
            temp.replace(cache_file)
    except OSError:
        pass
    return result


def recent_releases(period='30', count=40, release_type='album'):
    from artist_discovery import get
    days = {'7': 7, '30': 30, '90': 90, '365': 365}.get(str(period), 30)
    import datetime as dt
    cutoff = (dt.date.today() - dt.timedelta(days=days)).isoformat()
    release_type = release_type.lower() if str(release_type).lower() in {
        'album', 'single', 'ep'} else 'album'
    query = f'firstreleasedate:[{cutoff} TO *] AND primarytype:{release_type}'
    result = get('release-group/', {'query': query, 'limit': min(100, int(count))})
    items = []
    for a in result.get('release-groups', []):
        names = ''.join(x if isinstance(x, str) else x.get('name', '')
                        for x in a.get('artist-credit', []))
        items.append({'id': a.get('id', ''), 'title': a.get('title', ''), 'artist': names, 'date': a.get('first-release-date', ''),
                      'artwork': 'https://coverartarchive.org/release-group/' + a.get('id', '') + '/front-250', 'url': 'https://musicbrainz.org/release-group/' + a.get('id', ''), 'type': a.get('primary-type', 'Album')})
    items.sort(key=lambda r: r['date'], reverse=True)
    return {'source': 'MusicBrainz release groups', 'reporting_date': datetime.now(timezone.utc).strftime('%Y-%m-%d'),
            'items': items, 'period_days': days, 'release_type': release_type}


def artist_search(term, count=15):
    from artist_discovery import get
    term = term.strip()
    if len(term) < 2:
        raise ValueError('Enter at least two characters.')
    records = get('artist/', {'query': 'artist:"' + term.replace('"', '') +
                  '"', 'limit': min(30, int(count))}).get('artists', [])
    return {'source': 'MusicBrainz', 'artists': [{'id': a.get('id'), 'name': a.get('name', ''),
                                                  'country': a.get('country', ''), 'type': a.get('type', ''), 'score': a.get('score', 0),
                                                  'genres': [g.get('name', '') for g in a.get('genres', [])], 'disambiguation': a.get('disambiguation', '')}
                                                 for a in records]}


def album_search(term, count=30):
    from artist_discovery import get
    term = term.strip()
    if len(term) < 2:
        raise ValueError('Enter at least two characters.')
    records = get('release-group/', {'query': 'releasegroup:"' + term.replace('"',
                  '') + '"', 'limit': min(50, int(count))}).get('release-groups', [])
    return {'source': 'MusicBrainz', 'albums': [{'id': a.get('id'), 'title': a.get('title', ''),
                                                 'artist': ''.join(x if isinstance(x, str) else x.get('name', '') for x in a.get('artist-credit', [])),
                                                 'year': (a.get('first-release-date') or '')[:4], 'type': a.get('primary-type', ''),
                                                 'artwork': 'https://coverartarchive.org/release-group/' + a.get('id', '') + '/front-250'} for a in records]}


def song_search(term, count=25):
    from artist_discovery import get
    term = term.strip()
    if len(term) < 2:
        raise ValueError('Enter at least two characters.')
    records = get('recording/', {'query': 'recording:"' + term.replace('"',
                  '') + '"', 'limit': min(50, int(count))}).get('recordings', [])
    items = []
    for r in records:
        artist = ''.join(x if isinstance(x, str) else x.get('name', '')
                         for x in r.get('artist-credit', []))
        items.append({'id': r.get('id', ''), 'title': r.get('title', ''), 'artist': artist,
                     'duration': (r.get('length') or 0) / 1000, 'score': r.get('score', 0)})
    return {'source': 'MusicBrainz recording search', 'songs': items}


def genre_search(term, count=25):
    from artist_discovery import get
    term = term.strip()
    if len(term) < 2:
        raise ValueError('Enter a genre.')
    records = get('artist/', {'query': 'tag:"' + term.replace('"', '') +
                  '"', 'limit': min(50, int(count))}).get('artists', [])
    return {'source': 'MusicBrainz artist tags', 'artists': [{'id': a.get('id', ''), 'name': a.get('name', ''), 'country': a.get('country', ''), 'score': a.get('score', 0)} for a in records]}
