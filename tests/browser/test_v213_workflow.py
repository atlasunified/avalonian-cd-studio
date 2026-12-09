"""v2.13 regression: persistent splash, genre/era discovery, direct approvals and reset."""
import sys
import threading
import tempfile
import json
import re
import urllib.request
import urllib.error
import base64
from pathlib import Path
from unittest.mock import patch
from playwright.sync_api import sync_playwright
ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / 'app'), str(ROOT / 'tests')]
import server
import mastering210
import normalize29
from test_v210 import tone
with tempfile.TemporaryDirectory() as d:
    p = Path(d)
    online = p / 'Online Music Library'
    src = tone(online / 'Artist' / 'track.wav')
    incoming = tone(online / 'Other' / 'incoming.wav')
    tracks = [{'id': i, 'title': title, 'artist': artist, 'duration': 5, 'status': 'ready', 'source_path': str(f), 'file': str(
        f)} for i, title, artist, f in [('track1', 'Reviewed song', 'Actual Artist', src), ('track2', 'Raw song', 'Other Artist', incoming)]]
    mix = {'id': 'mix05', 'number': '05', 'title': 'Series',
           'subtitle': 'Five', 'tracks': ['track1']}
    mix['tracks'] = ['track1', 'track2']
    tracks[0]['reference_duration'] = 30
    tracks[0]['duration'] = 0
    tracks[1]['duration'] = 0
    other = {'id': 'mix06', 'number': '06', 'title': 'Series', 'subtitle': 'Six', 'tracks': []}
    state = {'tracks': tracks, 'albums': [mix, other], 'current': 'mix05', 'library_sources': [
        str(online)], 'artist_library': [], 'youtube_ids': {}, 'preferences': {}}
    chart = {'source': 'Mock YouTube charts', 'sections': [{'title': 'Trending videos', 'items': [
        {'title': 'Chart Song', 'artist': 'Chart Artist', 'type': 'song', 'video_id': 'b1234567890'}]}]}
    home = {'source': 'Mock YouTube home', 'sections': [{'title': 'Popular playlists', 'items': [{'title': 'Popular Playlist', 'type': 'playlist', 'playlist_id': 'PLabcdefghijk'}]}, {
        'title': 'Hot artists', 'items': [{'title': 'Artist One', 'artist_name': 'Artist One', 'type': 'artist', 'browse_id': 'UCabcdefghijk'}]}]}
    with patch.multiple(server, STATE=state, DB=p / 'library.json', DATA=p, ONLINE=online, JOBS={}), patch.object(server.native_burner, 'drives', return_value=[]), patch.object(server.music_sources23, 'youtube_charts', return_value=chart), patch.object(server.music_sources23, 'youtube_home', return_value=home), patch.object(server.music_sources23, 'browse_playlists', return_value={'source': 'Mock YouTube search', 'sections': [{'title': 'Essential playlists', 'items': [{'title': 'Salsa Classics', 'type': 'playlist', 'playlist_id': 'PLabcdefghijk'}]}]}) as browse, patch.object(server.artist_discovery, 'get', return_value={'recordings': [{'id': 'recording-id', 'title': 'Reviewed song', 'artist-credit': [{'name': 'Actual Artist'}], 'length': 30000}]}):
        http = server.ThreadingHTTPServer(('127.0.0.1', 0), server.Handler)
        threading.Thread(target=http.serve_forever, daemon=True).start()
        with sync_playwright() as pw:
            browser = pw.chromium.launch(executable_path='/usr/bin/chromium', args=['--no-sandbox'])
            page = browser.new_page(viewport={'width': 1600, 'height': 900})
            errors = []
            page.on('pageerror', lambda e: errors.append(str(e)))

            def bridge(req):
                dest = f'http://127.0.0.1:{http.server_port}' + req['path']
                request = urllib.request.Request(dest, data=req.get('body', '').encode() if req.get(
                    'body') else None, method=req.get('method', 'GET'), headers={'Content-Type': 'application/json'})
                try:
                    response = urllib.request.urlopen(request, timeout=12)
                except urllib.error.HTTPError as exc:
                    response = exc
                return {'status': response.status, 'body': base64.b64encode(response.read()).decode(), 'type': response.headers.get('Content-Type', 'application/json')}
            page.expose_function('bridge211', bridge)
            html = (ROOT / 'app/index.html').read_text()
            html = re.sub(r'<script src="/ui/([^" ]+)"></script>', lambda m: '<script>' + (
                ROOT / 'app' / m[1]).read_text().replace('</script>', '<\\/script>') + '</script>', html)
            html = re.sub(r'<link rel="stylesheet" href="/ui/([^" ]+)">', lambda m: '<style>' + (
                ROOT / 'app' / m[1]).read_text() + '</style>', html)
            shim = """<script>const st211=new Map();Object.defineProperty(window,'localStorage',{value:{getItem:k=>st211.get(k)||null,setItem:(k,v)=>st211.set(k,v),removeItem:k=>st211.delete(k)}});window.fetch=async(path,opts={})=>{let r=await window.bridge211({path:String(path),method:opts.method||'GET',body:opts.body||''});return new Response(Uint8Array.from(atob(r.body),x=>x.charCodeAt(0)),{status:r.status,headers:{'Content-Type':r.type}})};</script>"""
            page.set_content(html.replace('<head>', '<head>' + shim))
            page.wait_for_function("S!==null&&document.querySelector('#startup210')?.open")
            page.wait_for_timeout(4100)
            assert page.locator('#startup210').evaluate('(el)=>el.open')
            page.locator('#startup210 button').evaluate('(el)=>el.click()')
            assert page.locator('#startup210 img').get_attribute('src') == '/ui/janette211.jpg'
            dialogs = []
            page.on('dialog', lambda dlg: (dialogs.append(dlg.type), dlg.accept()))
            # Both assets must be exposed by the live HTTP handler, not just inlined by this harness.
            for file in ('v213.js', 'v213.css'):
                assert urllib.request.urlopen(
                    f'http://127.0.0.1:{http.server_port}/ui/{file}').status == 200
            page.get_by_role('button', name='Music Discovery', exact=True).click()
            page.get_by_role('button', name='Genre Exploration', exact=True).click()
            page.locator('#genre213').select_option('Salsa')
            page.locator('#era213').select_option('1990s')
            page.wait_for_function(
                "document.querySelector('#discContent').textContent.includes('Salsa Classics')")
            assert browse.call_args.args[:2] == ('Salsa', '1990s')
            page.get_by_role('button', name='CD Studio', exact=True).click()
            page.locator('#lookup27').evaluate('(el)=>el.checked=false')
            page.get_by_role('button', name='Audio Mastering', exact=True).click()
            page.wait_for_function(
                "S.albums.find(m=>m.id==='mix05').mastering_status.scan==='review'", timeout=15000)
            assert page.locator('#scanRows27 .sample213').count() == 2
            page.locator('#approveAll212').click()
            page.wait_for_function(
                "S.albums.find(m=>m.id==='mix05').mastering_status.scan==='complete'")
            assert not dialogs, dialogs
            page.locator('#scanRows27 .audit27').first.get_by_role(
                'button', name='Reset', exact=True).click()
            page.wait_for_function(
                "S.albums.find(m=>m.id==='mix05').mastering_status.scan==='review'")
            assert not dialogs, dialogs
            page.get_by_role('button', name='Match song metadata', exact=True).click()
            page.wait_for_function("scans28.get('mix05')?.status==='done'", timeout=15000)
            page.locator('#scanRows27 .audit27').first.get_by_role(
                'button', name='Use selected metadata').click()
            page.wait_for_function("S.tracks[0].recording_id==='recording-id'")
            assert page.locator('#scanRows27 .audit27').first.locator('.scan-match28').count() == 0
            assert not dialogs, dialogs
            assert not errors, errors
            print('v2.13 browser: persistent splash, genre and era playlist search, direct approval/reset, metadata dropdown dismissal passed.')
            browser.close()
        http.shutdown()
