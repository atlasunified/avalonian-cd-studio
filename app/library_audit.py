"""Read-only audit and opt-in metadata lookups. Never rewrites tagged media."""
import json
import re
import shutil
import subprocess
import urllib.parse
import urllib.request
from collections import defaultdict
from pathlib import Path

USER_AGENT = 'AVALONianCDStudio/1.9.2 (local personal catalog; manual verification)'


def compact(value):
    return re.sub(r'[^a-z0-9]+', '', str(value or '').casefold())


def suspect_title(track):
    title = str(track.get('title') or '').strip()
    return (not title or bool(re.fullmatch(r'(?:untitled|youtube import(?: [0-9]+)?|unknown(?: title)?|(?:audio|track|song)[ _-]*\d+)(?:\.\w+)?', title, re.I))
            or title == track.get('youtube_id') or bool(re.search(r'https?://|\b(?:official (?:music )?(?:video|audio)|lyrics? video)\b', title, re.I)))


def audit(state):
    tracks = state.get('tracks', [])
    missing = []
    absent = []
    duplicates = []
    comp = []
    unknown = []
    folder_groups = defaultdict(list)
    group = defaultdict(list)
    for t in tracks:
        ident = t.get('id')
        art = str(t.get('artist') or '').strip()
        title = str(t.get('title') or '').strip()
        if not art or art.casefold() in ('unknown', 'unknown artist', 'pending metadata', 'no artist tag', 'various artists'):
            missing.append({'id': ident, 'title': title, 'artist': art, 'path': str(
                t.get('source_path') or ''), 'reason': 'Missing or generic artist'})
        path = t.get('source_path') or t.get('file')
        if path:
            f = Path(path)
            if not f.is_absolute():
                f = Path(state.get('_root', '')) / f
            if not f.exists():
                absent.append({'id': ident, 'path': str(path), 'title': title})
            if t.get('source_path'):
                folder_groups[str(f.parent).casefold()].append(t)
        if art and title:
            group[(compact(art), compact(title), round(float(t.get('duration') or 0) / 5))].append(t)
    for key, items in group.items():
        if len(items) > 1:
            duplicates.append({'reason': 'Possible same recording (not automatically removed)', 'tracks': [{'id': t['id'], 'title': t['title'], 'artist': t.get(
                'artist'), 'path': t.get('source_path') or t.get('file'), 'duration': t.get('duration')} for t in items[:15]]})
    for path, items in folder_groups.items():
        artists = {compact(t.get('artist')) for t in items if compact(t.get('artist')) and compact(
            t.get('artist')) not in {'variousartists', 'unknownartist'}}
        if len(items) >= 8 and len(artists) >= 4:
            comp.append({'folder': path, 'tracks': len(items), 'distinct_artists': len(
                artists), 'reason': 'Possible compilation; preserve per-track artist and group by folder'})
    titles = [t for t in tracks if suspect_title(t)]
    return {'suspect_title': titles, 'total': len(tracks), 'missing_artist': missing, 'missing_file': absent, 'possible_duplicates': duplicates, 'compilation_folders': comp,
            'summary': {'suspect_title': len(titles), 'missing_artist': len(missing), 'missing_file': len(absent), 'possible_duplicate_groups': len(duplicates), 'compilation_folders': len(comp)},
            'policy': 'Read-only suggestions. Nothing deleted, renamed, retagged, or moved.'}


def request_json(url, headers=None):
    req = urllib.request.Request(
        url, headers={'User-Agent': USER_AGENT, 'Accept': 'application/json', **(headers or {})})
    with urllib.request.urlopen(req, timeout=18) as response:
        return json.load(response)


def metadata_candidates(track, *, discogs_token='', acoustid_key='', fingerprint_exe=''):
    """Return SOURCE-LABELED candidates only. Each provider failure stays explicit."""
    name = str(track.get('title') or '').strip()
    artist = str(track.get('artist') or '').strip()
    if len(name) < 2:
        raise ValueError('Select a track with a title.')
    result = {'track_id': track['id'], 'candidates': [], 'errors': {}, 'providers': [
        'embedded tags', 'MusicBrainz', 'Discogs (optional token)', 'AcoustID (optional key + fpcalc)']}
    # MusicBrainz recording search; do not confuse artist name with track title.
    query = 'recording:"' + name.replace('"', '') + '"'
    if artist and artist.casefold() not in ('unknown', 'unknown artist', 'no artist tag'):
        query += ' AND artist:"' + artist.replace('"', '') + '"'
    try:
        url = 'https://musicbrainz.org/ws/2/recording/?' + \
            urllib.parse.urlencode({'query': query, 'fmt': 'json', 'limit': 8})
        data = request_json(url)
        for r in data.get('recordings', []):
            credits = r.get('artist-credit', [])
            credits_artist = ''.join(x.get('name', '') if isinstance(
                x, dict) else str(x) for x in credits).strip()
            result['candidates'].append({'provider': 'MusicBrainz', 'id': r.get('id'), 'title': r.get('title'), 'artist': credits_artist, 'album': (r.get(
                'releases') or [{}])[0].get('title', ''), 'score': r.get('score'), 'duration': round(r.get('length', 0) / 1000, 1) if r.get('length') else None})
    except Exception as e:
        result['errors']['MusicBrainz'] = str(e)
    if discogs_token:
        try:
            params = {'q': (artist + ' ' + name).strip(), 'type': 'release', 'per_page': 8}
            data = request_json('https://api.discogs.com/database/search?' + urllib.parse.urlencode(params),
                                headers={'Authorization': 'Discogs token=' + discogs_token})
            for r in data.get('results', []):
                result['candidates'].append({'provider': 'Discogs', 'id': r.get('id'), 'title': name, 'artist': r.get('title', '').split(
                    ' - ')[0], 'album': r.get('title', ''), 'year': r.get('year'), 'score': None, 'note': 'Release candidate; confirm track before applying'})
        except Exception as e:
            result['errors']['Discogs'] = str(e)
    if acoustid_key:
        exe = fingerprint_exe or shutil.which('fpcalc')
        filename = track.get('source_path') or track.get('file')
        if not exe:
            result['errors']['AcoustID'] = 'Install Chromaprint fpcalc and select its path.'
        elif not filename or not Path(filename).is_file():
            result['errors']['AcoustID'] = 'Local media file unavailable for fingerprint.'
        else:
            try:
                r = subprocess.run([exe, '-json', str(filename)],
                                   capture_output=True, text=True, timeout=65, check=True)
                data = json.loads(r.stdout)
                params = {'client': acoustid_key, 'duration': data['duration'],
                          'fingerprint': data['fingerprint'], 'meta': 'recordings+releasegroups'}
                request = urllib.request.Request('https://api.acoustid.org/v2/lookup',
                                                 data=urllib.parse.urlencode(
                                                     params).encode('utf-8'),
                                                 headers={'User-Agent': USER_AGENT, 'Accept': 'application/json',
                                                          'Content-Type': 'application/x-www-form-urlencoded'}, method='POST')
                with urllib.request.urlopen(request, timeout=25) as response:
                    matches = json.load(response)
                if matches.get('status') != 'ok':
                    raise RuntimeError(str(matches.get('error') or matches.get('status')))
                for match in matches.get('results', [])[:8]:
                    for rec in match.get('recordings', [])[:3]:
                        names = ', '.join(a.get('name', '') for a in rec.get('artists', []))
                        result['candidates'].append({'provider': 'AcoustID', 'id': rec.get('id'), 'title': rec.get('title', ''), 'artist': names, 'album': (
                            rec.get('releasegroups') or [{}])[0].get('title', ''), 'score': round(float(match.get('score', 0)) * 100, 1)})
            except Exception as e:
                result['errors']['AcoustID'] = str(e)
    return result
