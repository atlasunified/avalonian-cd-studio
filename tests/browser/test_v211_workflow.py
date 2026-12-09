"""Offline browser regression: compact UI, mastered artist view, independent feeds."""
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
    mix['audio_qc210'] = {'signature': mastering210.snapshot(p, mix, [tracks[0]]), 'rows': [
        {'id': 'track1', 'status': 'ok'}]}
    mix['audio_normalization'] = {'signature': normalize29.signature(
        p, [tracks[0]], {}), 'gains': {'track1': 0}}
    state = {'tracks': tracks, 'albums': [mix], 'current': 'mix05', 'library_sources': [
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
            page.wait_for_function("S.tracks[0].online_published===true")
            assert not page.locator('#folderPicker26').count()
            assert not page.locator('#sourceList').is_visible()
            page.get_by_role('button', name='Sources', exact=True).click()
            assert page.locator('#sourceList').is_visible()
            page.locator('#sources211 button', has_text='Close').click()
            page.evaluate("chooseTreeNode('%40incoming')")
            assert 'Raw song' in page.locator('#library').inner_text()
            assert 'Reviewed song' not in page.locator('#library').inner_text()
            page.evaluate(
                "chooseTreeNode(encodeURIComponent(normalized(roots()[0])));switchCatalog('songs')")
            assert 'Reviewed song' in page.locator('#library').inner_text()
            assert 'Series MX 05' in page.locator('#library').inner_text()
            assert 'Raw song' not in page.locator('#library').inner_text()
            geom = page.evaluate("""()=>({lib:document.querySelector('#library').getBoundingClientRect().bottom,panel:document.querySelector('.catalog-panel210').getBoundingClientRect().bottom,art:document.querySelector('#mixArtwork21').getBoundingClientRect().toJSON(),burn:document.querySelector('.burn-setup').getBoundingClientRect().bottom,list:document.querySelector('#burnList').getBoundingClientRect().top})""")
            print('geometry', geom)
            assert abs(geom['lib'] - geom['panel']) < 5
            assert abs(geom['art']['width'] - geom['art']['height']) < 3
            assert geom['burn'] <= geom['list']
            page.get_by_role('button', name='Music Discovery', exact=True).click()
            page.wait_for_function(
                "document.querySelector('#discContent').textContent.includes('Popular Playlist')&&document.querySelector('#discContent').textContent.includes('Chart Song')")
            assert page.evaluate(
                "D23.feedRows.some(x=>x.title==='Popular Playlist')&&D23.feedRows.some(x=>x.title==='Chart Song')")
            assert not errors, errors
            print('v2.11 browser: publication, MX annotations, sources, full-height catalog, square art, condensed controls, startup and combined feeds passed.')
            browser.close()
        http.shutdown()
