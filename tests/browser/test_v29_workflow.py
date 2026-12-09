"""v2.9 browser test: shared header, artist credits, normalization, series and theme."""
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
from test_v29 import tone
with tempfile.TemporaryDirectory() as d:
    p = Path(d)
    src = tone(p / 'quiet.wav', 1500)
    src2 = tone(p / 'loud.wav', 22000)
    tracks = [{'id': i, 'title': i, 'artist': 'Actual Artist', 'duration': 4, 'status': 'ready',
               'source_path': str(f), 'file': str(f)} for i, f in [('track1', src), ('track2', src2)]]
    mixes = [{'id': 'mix10', 'number': '10', 'title': 'Universal', 'subtitle': 'Ten', 'tracks': ['track1', 'track2']}, {'id': 'mix02', 'number': '2',
                                                                                                                        'title': 'Universal', 'subtitle': 'Two', 'tracks': []}, {'id': 'mix01', 'number': '01', 'title': 'Christmas', 'subtitle': 'One', 'tracks': []}]
    state = {'tracks': tracks, 'albums': mixes, 'current': 'mix10', 'library_sources': [
        str(p)], 'artist_library': [], 'youtube_ids': {}, 'preferences': {'theme': 'highcontrast'}}
    chart = {'source': 'Mock YouTube feed', 'sections': [{'title': 'Songs', 'items': [
        {'title': 'The Song Name', 'artist_name': 'The Song Name', 'artist': 'Actual Artist', 'type': 'song', 'browse_id': 'UCabcdefghijk', 'video_id': 'b1234567890'}]}]}
    artist = {'id': 'test-artist', 'name': 'Actual Artist'}
    albums = [{'id': 'album1', 'title': 'First album', 'date': '2020-11-01', 'year': '2020'}]
    with patch.multiple(server, STATE=state, DB=p / 'library.json', DATA=p, JOBS={}), patch.object(server.native_burner, 'drives', return_value=[]), patch.object(server.artist_discovery, 'artist_albums', return_value={'artist': artist, 'albums': albums}) as discover, patch.object(server.music_sources23, 'youtube_charts', return_value=chart):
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
            page.expose_function('bridge29', bridge)
            html = (ROOT / 'app/index.html').read_text()
            html = re.sub(r'<script src="/ui/([^" ]+)"></script>', lambda m: '<script>' + (
                ROOT / 'app' / m[1]).read_text().replace('</script>', '<\\/script>') + '</script>', html)
            html = re.sub(r'<link rel="stylesheet" href="/ui/([^" ]+)">', lambda m: '<style>' + (
                ROOT / 'app' / m[1]).read_text() + '</style>', html)
            shim = """<script>const st29=new Map();Object.defineProperty(window,'localStorage',{value:{getItem:k=>st29.get(k)||null,setItem:(k,v)=>st29.set(k,v),removeItem:k=>st29.delete(k)}});window.fetch=async(path,opts={})=>{let r=await window.bridge29({path:String(path),method:opts.method||'GET',body:opts.body||''});return new Response(Uint8Array.from(atob(r.body),x=>x.charCodeAt(0)),{status:r.status,headers:{'Content-Type':r.type}})};</script>"""
            page.set_content(html.replace('<head>', '<head>' + shim))
            page.wait_for_function(
                "S!==null&&document.documentElement.dataset.theme==='highcontrast'")
            page.evaluate("window.originalHeader29=document.querySelector('.studio22-header');window.originalPlayer29=document.querySelector('#integratedPlayer');window.originalFeed29=document.querySelector('#activityFeed22')")
            header = page.locator('.studio22-header')
            before = header.bounding_box()
            page.get_by_role('button', name='Music Discovery', exact=True).click()
            page.wait_for_selector('#discContent')
            assert page.locator('#integratedPlayer').is_visible()
            assert page.evaluate(
                "originalHeader29===document.querySelector('.studio22-header')&&originalPlayer29===document.querySelector('#integratedPlayer')&&originalFeed29===document.querySelector('#activityFeed22')")
            assert abs(header.bounding_box()['height'] - before['height']) < 1
            page.wait_for_function(
                "document.querySelector('#discovery20').getBoundingClientRect().top>=document.querySelector('.studio22-header').getBoundingClientRect().bottom-1")
            page.get_by_role('button', name='Explore artist', exact=True).first.click()
            page.wait_for_function(
                "document.querySelector('#artistResults').textContent.includes('First album')")
            assert discover.call_args.args[0] == 'Actual Artist'
            page.get_by_role('button', name='CD Studio', exact=True).click()
            assert not page.locator('#discovery20').is_visible()
            assert page.locator('#integratedPlayer').is_visible()
            assert page.locator('#savedMix24 optgroup').evaluate_all('(els)=>els.map(e=>[e.label,[...e.querySelectorAll("option")].map(o=>o.value)])') == [
                ['Christmas', ['mix01']], ['Universal', ['mix02', 'mix10']]]
            page.evaluate("openMixFolder25('')")
            assert page.locator(
                '#library .music-album strong').all_inner_texts() == ['MX 01 · One', 'MX 2 · Two', 'MX 10 · Ten']
            page.locator('#folderPicker26').select_option('@series:universal')
            assert page.locator(
                '#library .music-album strong').all_inner_texts() == ['MX 2 · Two', 'MX 10 · Ten']
            assert 'Universal' in page.locator('#folderInfo').inner_text()
            page.get_by_role('button', name='Normalize Sound', exact=True).click()
            page.get_by_role('button', name='Analyze loudness', exact=True).click()
            page.wait_for_function(
                "!document.querySelector('#applyNorm29').disabled", timeout=15000)
            assert page.locator('#normRows29 .norm-row29').count() == 2
            page.get_by_role('button', name='Apply to mix', exact=True).click()
            page.wait_for_function("S.albums.find(a=>a.id===S.current).audio_normalization!=null")
            assert 'Normalization saved' in page.locator('#normBadge29').inner_text()
            page.locator('#normalizeDialog29 button', has_text='Close').click()
            page.evaluate('openSettings20()')
            assert page.locator('#theme26 option').count() == 10
            page.locator('#theme26').select_option('darkterminal')
            page.wait_for_function("document.documentElement.dataset.theme==='darkterminal'")
            page.wait_for_timeout(500)
            assert json.loads((p / 'library.json').read_text()
                              )['preferences']['theme'] == 'darkterminal'
            assert not errors, errors
            page2 = browser.new_page(viewport={'width': 1600, 'height': 900})
            page2.expose_function('bridge29', bridge)
            page2.on('pageerror', lambda e: errors.append(str(e)))
            page2.set_content(html.replace('<head>', '<head>' + shim))
            page2.wait_for_function(
                "S!==null&&document.documentElement.dataset.theme==='darkterminal'")
            assert 'Normalization saved' in page2.locator('#normBadge29').inner_text()
            assert not errors, errors
            print('v2.9: same header/player/feed DOM and geometry; artist credit; numeric series; real normalization persistence; 10 themes and restart passed.')
            browser.close()
        http.shutdown()
