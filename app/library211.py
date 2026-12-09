"""Publication is per master, not per playlist; no physical media is copied."""
from pathlib import Path
import os
try:
    from . import mastering210
except ImportError:
    import mastering210

try:
    from .library_audit import suspect_title
except ImportError:
    from library_audit import suspect_title


def signature(root, track):
    row = mastering210.snapshot(root, {}, [track])[track['id']]
    return None if row.get('missing') else row


def managed(root, online, track):
    try:
        # Cheap lexical rejection avoids resolving every external file on each poll.
        candidate = Path(root) / track['file']
        base = os.path.normcase(os.path.abspath(online))
        if os.path.commonpath([os.path.normcase(os.path.abspath(candidate)), base]) != base:
            return False
        p = candidate.resolve()
        p.relative_to(Path(online).resolve())
        return p.is_file()
    except (KeyError, TypeError, ValueError, OSError):
        return False


def view(root, online, state, statuses):
    """Only a reviewed, normalized, committed master earns publication. Durable
    across mix deletion; changes to file or identifying metadata invalidate it."""
    tracks = state['tracks']
    byid = {t['id']: t for t in tracks}
    membership = {}
    eligible = set()
    for mix in state['albums']:
        ids = mix.get('tracks', [])
        norm = mix.get('audio_normalization') or {}
        gains = norm.get('gains', {})
        for tid in ids:
            membership.setdefault(tid, []).append({'id': mix['id'], 'series': mix.get(
                'title', ''), 'number': mix.get('number', ''), 'title': mix.get('subtitle', '')})
            if statuses[mix['id']]['ready'] and not mix.get('audio_edits', {}).get(tid) and abs(float(gains.get(tid, 0))) < 1e-6:
                eligible.add(tid)
    out = {}
    changed = False
    for t in tracks:
        tid = t['id']
        owned = managed(root, online, t)
        if not owned:
            continue
        sig = signature(root, t)
        if tid in eligible and sig and not suspect_title(t) and not t.get('master_tags_pending') and str(t.get('artist', '')).strip().casefold() not in ('', 'unknown', 'unknown artist', 'no artist tag', 'pending metadata', 'artist needs review') and t.get('oml_master211') != sig:
            t['oml_master211'] = sig
            changed = True
        published = bool(not suspect_title(t) and not t.get('master_tags_pending')
                         and sig and t.get('oml_master211') == sig)
        out[tid] = {'online_managed': True, 'online_published': published,
                    'mix_memberships': membership.get(tid, [])}
    return out, changed
