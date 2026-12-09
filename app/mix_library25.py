"""Non-destructive catalog normalization for online recordings and saved mixes."""
import re
import unicodedata

# Only presentation labels: do not remove 'live', 'remix', acoustic, remaster,
# featured artists, or other version information that identifies the recording.
# Strip presentation-only noise, including doubled/nested brackets and compound labels.
_LABEL = r'(?:official\s+)?(?:music\s+video|lyric(?:s)?\s+video|audio\s+video|visuali[sz]er|video\s+clip|audio|video|lyrics?|m/?v|official|hd|4k|1080p|720p)'
_QUALITY = r'(?:\s+(?:hd|hq|4k|1080p|720p|with lyrics))?'
_BRACKET = re.compile(r'\s*(?:[\[(（【]\s*)+' + _LABEL + _QUALITY + r'(?:\s*[\])）】])+', re.I)
_TAIL = re.compile(r'\s+(?:[-–—|:]\s*)' + _LABEL + _QUALITY + r'\s*$', re.I)
_BARE = re.compile(
    r'\s+(?:official\s+(?:music\s+video|lyric(?:s)?\s+video|audio|video|visuali[sz]er)|lyric(?:s)?\s+video)' + _QUALITY + r'\s*$', re.I)
_VERSION_LABEL = re.compile(
    r'\s*[\[(]\s*((?:live|acoustic|remix|remaster(?:ed)?|radio edit|demo)(?:\s+[^()\[\]]*?)?)\s+(?:official\s+)?(?:music\s+video|lyric(?:s)?\s+video|video|audio)\s*[\])]\s*$', re.I)


def clean_title(value):
    s = str(value or '').strip()
    old = None
    while old != s:
        old = s
        s = _VERSION_LABEL.sub(lambda m: ' (' + re.sub(r'\s+official$', '',
                               m.group(1).strip(), flags=re.I) + ')', s)
        s = _BARE.sub('', _TAIL.sub('', _BRACKET.sub('', s))).strip()
        s = re.sub(r'\s+([-–—|:])\s*$', '', s).strip() if s != old else s
    return s or str(value or '').strip()


def online_track(track):
    return bool(track.get('youtube_id') or track.get('youtube_url') or 'youtube.com/' in str(track.get('url', '')).lower() or 'youtu.be/' in str(track.get('url', '')).lower() or str(track.get('origin', '')).startswith('YouTube') or track.get('import_bucket') == 'online')


def display_track(track):
    """Clean presentation labels in online track displays, even for previously locked tags.
    Do not overwrite manual metadata or mutate the underlying recording."""
    t = track.copy()
    if t.get('master_tags_pending') or t.get('master_tags_reviewed'):
        return t
    if online_track(t):
        t['title'] = preserve_version(clean_title(t.get('title')),
                                      t.get('original_video_title', ''))
        t['artist'] = clean_artist(t.get('artist'))
        parts = re.split(r'\s+[-–—]\s+', t['title'], maxsplit=1)
        if len(parts) == 2 and norm(parts[0]) == norm(t['artist']):
            t['title'] = parts[1].strip()
    return t


_VERSION = re.compile(
    r'\b(live|acoustic|remix|remaster(?:ed)?|demo|instrumental|radio edit|extended|sped up|slowed|cover)\b', re.I)


def version_tokens(title):
    return {x.casefold().replace('remastered', 'remaster') for x in _VERSION.findall(str(title or ''))}


def version_suffix(title):
    """Identify explicit version annotations, not words inside ordinary song names."""
    s = clean_title(title)
    m = re.search(r'\s*(?:[\[(]([^()\[\]]+)[\])]|[-–—|]\s*([^()\[\]]+))\s*$', s)
    if not m:
        return ''
    label = (m.group(1) or m.group(2) or '').strip()
    return label if re.match(r'(?i)(?:live|acoustic|remix|remaster(?:ed)?|demo|instrumental|radio edit|extended|sped up|slowed|cover)\b', label) else ''


def base_title(title):
    s = clean_title(title)
    suffix = version_suffix(s)
    if not suffix:
        return s
    return re.sub(r'\s*(?:[\[(]' + re.escape(suffix) + r'[\])]|[-–—|]\s*' + re.escape(suffix) + r')\s*$', '', s).strip()


def preserve_version(title, original):
    suffix = version_suffix(original)
    if suffix and not version_tokens(suffix).issubset(version_tokens(title)):
        return str(title) + ' (' + suffix + ')'
    return title


def recording_candidates(track, records):
    """Only MusicBrainz candidates with matching artist/title and version markers.
    Candidate identity is not audio fingerprint verification; user approval is required."""
    t = display_track(track)
    title = t.get('title', '')
    artist = t.get('artist', '')
    out = []
    seen = set()
    for r in records:
        name = str(r.get('title') or '')
        credited = ''.join(x.get('name', '') + x.get('joinphrase', '')
                           for x in r.get('artist-credit', []) if isinstance(x, dict))
        rid = r.get('id')
        length = r.get('length') or 0
        if not rid or rid in seen or not name or not credited or norm(credited) != norm(artist) or (norm(name) != norm(title) and norm(base_title(name)) != norm(base_title(title))):
            continue
        if version_tokens(name + ' ' + str(r.get('disambiguation') or '')) != version_tokens(title):
            continue
        seen.add(rid)
        out.append({'id': rid, 'title': preserve_version(name, title), 'artist': credited, 'duration': float(
            length) / 1000 if length else None, 'disambiguation': str(r.get('disambiguation') or '')[:200]})
    return out[:8]


def clean_artist(value):
    return re.sub(r'\s+-\s+Topic\s*$', '', str(value or '').strip(), flags=re.I)


def norm(s):
    return ''.join(c for c in unicodedata.normalize('NFKC', str(s or '')).casefold() if c.isalnum())


def clean_track(track, info=None, artists=()):
    """Use structured music tags or exact saved recording references, never a fuzzy match."""
    if track.get('manual_metadata') or track.get('recording_id') or track.get('artist_album_id') or track.get('verified_metadata') or track.get('origin') == 'Artist Library':
        return False
    if not online_track(track):
        return False
    info = info or {}
    before = track.copy()
    original = str(info.get('title') or track.get('title') or '')
    track.setdefault('original_video_title', original)
    artist = clean_artist(info.get('artist') or info.get('creator')
                          or track.get('artist') or info.get('uploader'))
    if artist.casefold() in {'pending metadata', 'unknown', 'unknown artist', 'no artist tag'} and info.get('uploader'):
        artist = clean_artist(info['uploader'])
    title = preserve_version(clean_title(info.get('track') or original), original)
    if not info.get('track'):
        parts = re.split(r'\s+[-–—]\s+', title, maxsplit=1)
        if len(parts) == 2 and (norm(parts[0]) == norm(artist) or not artist or artist.casefold() in {'pending metadata', 'unknown', 'unknown artist', 'no artist tag'} or (track.get('artist') == 'Pending metadata' and not info.get('artist') and not info.get('creator'))):
            artist = parts[0].strip()
            title = parts[1].strip()
    track['title'] = title[:200]
    track['artist'] = artist[:200]
    if info.get('track') and info.get('artist'):
        track['metadata_source'] = 'YouTube structured music metadata'
    # An explicit linked video ID is stronger than matching titles. Do not
    # attach a recording ID on artist/title/duration similarity alone.
    vid = track.get('youtube_id')
    matches = []
    if vid:
        for a in artists:
            for album in a.get('albums', []):
                for t in album.get('tracks', []):
                    if t.get('youtube_id') == vid and t.get('video_match_verified') and t.get('recording_id'):
                        matches.append((a, album, t))
    if matches and len({x[2]['recording_id'] for x in matches}) == 1:
        a, album, t = matches[0]
        track.update(title=t.get('title') or title, artist=t.get('artist') or a.get('name') or artist,
                     album=album.get('title') or track.get('album', ''), recording_id=t['recording_id'],
                     metadata_source='MusicBrainz / user-verified video link')
    return track != before


def clean_mix_tracks(state, mix=None):
    ids = {tid for a in ([mix] if mix else state.get('albums', [])) for tid in a.get('tracks', [])}
    return sum(clean_track(t, artists=state.get('artist_library', [])) for t in state.get('tracks', []) if t.get('id') in ids)
