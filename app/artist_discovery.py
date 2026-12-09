"""Artist/album information from MusicBrainz (no downloads or fabricated video IDs)."""
import json
import urllib.request
import urllib.parse
import urllib.error
import time
import re
import threading

_request_lock = threading.Lock()
_last_request = 0.0
UA = 'AVALONianCDStudio/2.7 (local music catalog; user-initiated discovery)'


def get(endpoint, params):
    global _last_request
    url = 'https://musicbrainz.org/ws/2/' + endpoint + '?' + \
        urllib.parse.urlencode({**params, 'fmt': 'json'})
    req = urllib.request.Request(url, headers={'User-Agent': UA, 'Accept': 'application/json'})
    for attempt in range(3):
        try:
            with _request_lock:
                time.sleep(max(0, 1.05 - (time.monotonic() - _last_request)))
                _last_request = time.monotonic()
                with urllib.request.urlopen(req, timeout=22) as r:
                    return json.load(r)
        except urllib.error.HTTPError as e:
            if e.code not in (429, 500, 502, 503, 504) or attempt == 2:
                raise
            time.sleep(1.1 * (attempt + 1))
    return {}


def artist_albums(query, artist_id=''):
    query = query.strip()
    if len(query) < 2:
        raise ValueError('Search for an artist name.')
    if artist_id and re.fullmatch(r'[a-fA-F0-9]{8}(?:-[a-fA-F0-9]{4}){3}-[a-fA-F0-9]{12}', artist_id):
        artists = [get('artist/' + artist_id, {})]
    else:
        result = get('artist/', {'query': 'artist:"' + query.replace('"', '') + '"', 'limit': 8})
        artists = result.get('artists', [])
        if not artists:
            # Search aliases and punctuation variants when the quoted artist query misses.
            artists = get('artist/', {'query': query, 'limit': 8}).get('artists', [])
    if not artists:
        return {'artist': None, 'albums': []}
    artist = next((a for a in artists if a.get(
        'name', '').casefold() == query.casefold()), artists[0])
    groups = []
    for offset in range(0, 500, 100):
        result = get(
            'release-group/', {'artist': artist['id'], 'type': 'album|single|ep', 'limit': 100, 'offset': offset})
        batch = result.get('release-groups', [])
        groups.extend(batch)
        if len(batch) < 100:
            break
    albums = [{'id': a['id'], 'title': a.get('title', ''), 'year': (a.get('first-release-date') or '')[:4], 'date': a.get('first-release-date') or '',
               'artist': artist['name'], 'tracks': [], 'artwork': 'https://coverartarchive.org/release-group/' + a['id'] + '/front-250',
               'type': a.get('primary-type', 'Album'), 'source': 'MusicBrainz', 'verified_metadata': True} for a in groups if a.get('primary-type') in ('Album', 'Single', 'EP')]
    albums.sort(key=lambda a: (not bool(a['date']), a['date'], a['title'].casefold()))
    return {'artist': {'id': artist['id'], 'name': artist['name']}, 'albums': albums}


def album_tracks(release_group_id):
    """Fetch one authoritative MusicBrainz official release and all medium tracks.

    MusicBrainz release-group browse returns basic release records, which must
    be expanded via release/<MBID>?inc=recordings+artist-credits.
    """
    if not release_group_id:
        raise ValueError('Missing release-group ID.')
    groups = get('release-group/' + urllib.parse.quote(release_group_id), {'inc': 'releases'})
    releases = groups.get('releases', [])
    if not releases:
        releases = get('release/', {'release-group': release_group_id,
                       'limit': 100}).get('releases', [])
    if not releases:
        return []
    # Prefer official releases, standard audio media and more complete track counts.

    def quality(x):
        official = x.get('status') == 'Official'
        country = x.get('country') in ('US', 'GB', 'XE', 'CA', 'JP')
        return (not official, not country, x.get('date', '9999'))
    release = sorted(releases, key=quality)[0]
    full = get('release/' + urllib.parse.quote(release['id']), {'inc': 'recordings+artist-credits'})
    tracks = []
    for disc, medium in enumerate(full.get('media', []), 1):
        for ix, item in enumerate(medium.get('tracks', []), 1):
            recording = item.get('recording') or {}
            artist_credit = recording.get('artist-credit') or []
            artist = ''.join(x if isinstance(x, str) else x.get('name', '') for x in artist_credit)
            tracks.append({'title': item.get('title') or recording.get('title', ''),
                           'artist': artist, 'duration': round((item.get('length') or recording.get('length') or 0) / 1000, 2),
                           'number': str(item.get('number') or ix), 'disc': disc,
                           'recording_id': recording.get('id', ''), 'youtube_id': '',
                           'youtube_url': '', 'video_match_verified': False,
                           'verified_metadata': True, 'metadata_source': 'MusicBrainz',
                           'release_id': release['id']})
    return tracks
