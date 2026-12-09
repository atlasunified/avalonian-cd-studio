"""v2.12 offline browser integration: adjacent resizing, mix selection and actual mastering."""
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
    with patch.multiple(server, STATE=state, DB=p / 'library.json', DATA=p, ONLINE=online, JOBS={}), patch.object(server.native_burner, 'drives', return_value=[]), patch.object(server.music_sources23, 'youtube_charts', return_value=chart), patch.object(server.music_sources23, 'youtube_home', return_value=home):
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
            page.locator('#startup210 button').evaluate('(el)=>el.click()')
            assert page.locator('#startup210 img').get_attribute('src') == '/ui/janette211.jpg'
            page.on('dialog', lambda dlg: dlg.accept())
            page.evaluate("openMixFolder25('mix06')")
            page.wait_for_function("S.current==='mix06'")
            assert mix.get('saved_at')
            page.evaluate("openMixFolder25('mix05')")
            page.wait_for_function("S.current==='mix05'")
            assert other.get('saved_at')
            widths = lambda: page.locator('#studioLayout > .panel').evaluate_all(
                '(els)=>els.map(e=>e.getBoundingClientRect().width)')
            first = widths()
            h = page.locator('#studioLayout .splitter').first.bounding_box()
            page.mouse.move(h['x'] + 3, h['y'] + 50)
            page.mouse.down()
            page.mouse.move(h['x'] - 70, h['y'] + 50, steps=5)
            page.mouse.up()
            second = widths()
            assert abs(second[2] - first[2]) < 2, (first, second)
            assert abs(second[0] - first[0]) > 20
            h = page.locator('#studioLayout .splitter').last.bounding_box()
            page.mouse.move(h['x'] + 3, h['y'] + 50)
            page.mouse.down()
            page.mouse.move(h['x'] - 45, h['y'] + 50, steps=5)
            page.mouse.up()
            third = widths()
            assert abs(third[0] - second[0]) < 2, (second, third)
            assert abs(third[2] - second[2]) > 20
            page.locator('#lookup27').evaluate('(el)=>el.checked=false')
            page.get_by_role('button', name='Audio Mastering', exact=True).click()
            page.wait_for_function(
                "S.albums.find(m=>m.id==='mix05').mastering_status.scan==='review'", timeout=15000)
            assert page.locator('#scanRows27 .audit27').count() == 2
            assert page.evaluate('S.tracks[0].duration') == 5
            page.locator('#approveAll212').click()
            page.wait_for_function(
                "S.albums.find(m=>m.id==='mix05').mastering_status.scan==='complete'")
            assert page.locator('#scanRows27').inner_text().count('PASS') == 2
            page.locator('#normTab212').click()
            page.get_by_role('button', name='Analyze & save normalization', exact=True).click()
            page.wait_for_function(
                "S.albums.find(m=>m.id==='mix05').mastering_status.normalized", timeout=15000)
            page.locator('#commitTab212').click()
            page.wait_for_function(
                "!document.querySelector('#commitAction212').disabled", timeout=5000)
            before = src.read_bytes()
            page.locator('#commitAction212').click()
            page.wait_for_function("S.tracks[0].online_published===true", timeout=20000)
            assert src.read_bytes() != before
            assert len(list(online.rglob('*.wav'))) == 2
            assert not errors, errors
            print('v2.12 browser: independent dividers, mix autosave, actual scan and bulk pass, normalization and committed masters passed.')
            browser.close()
        http.shutdown()
