"""Cache approved provider artwork. Does not fetch arbitrary user-supplied hosts."""
import hashlib
import threading
import time
import urllib.parse
import urllib.request
import urllib.error
from pathlib import Path
ROOT = Path(__file__).resolve().parent.parent / 'Data' / 'Covers' / 'Providers'
SEM = threading.BoundedSemaphore(6)
LOCK = threading.Lock()
HOSTS = ('mzstatic.com', 'ytimg.com', 'googleusercontent.com',
         'ggpht.com', 'coverartarchive.org', 'archive.org')


def valid(url):
    try:
        u = urllib.parse.urlsplit(url)
        host = u.hostname or ''
        return u.scheme == 'https' and not u.username and not u.password and u.port in (None, 443) and any(host == x or host.endswith('.' + x) for x in HOSTS)
    except (ValueError, AttributeError):
        return False


class Redirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if not valid(newurl):
            raise ValueError('Unapproved artwork redirect')
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def cache(url):
    if not valid(url) or len(url) > 1800:
        return None
    stem = hashlib.sha256(url.encode()).hexdigest()
    ROOT.mkdir(parents=True, exist_ok=True)

    def existing(): return next((ROOT / (stem + ext)
                                 for ext in ('.jpg', '.png', '.webp') if (ROOT / (stem + ext)).is_file()), None)
    hit = existing()
    if hit:
        return hit
    miss = ROOT / (stem + '.missing')
    try:
        if miss.exists() and time.time() - miss.stat().st_mtime < 1800:
            return None
        with SEM:
            hit = existing()
            if hit:
                return hit
            req = urllib.request.Request(
                url, headers={'User-Agent': 'AVALONian CD Studio/2.3', 'Accept': 'image/jpeg,image/png,image/webp'})
            with urllib.request.build_opener(Redirect()).open(req, timeout=8) as r:
                raw = r.read(5_000_001)
            if len(raw) > 5_000_000:
                raise ValueError('Artwork too large')
            ext = '.jpg' if raw.startswith(b'\xff\xd8\xff') else '.png' if raw.startswith(
                b'\x89PNG\r\n\x1a\n') else '.webp' if raw[:4] == b'RIFF' and raw[8:12] == b'WEBP' else None
            if not ext:
                raise ValueError('Unsupported artwork format')
            path = ROOT / (stem + ext)
            with LOCK:
                tmp = ROOT / (stem + '.tmp')
                tmp.write_bytes(raw)
                tmp.replace(path)
            return path
    except (OSError, ValueError, urllib.error.URLError):
        try:
            miss.touch()
        except OSError:
            pass
        return None
