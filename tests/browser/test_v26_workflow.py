import sys
import threading
import tempfile
import json
from pathlib import Path
import os
os.chdir(Path(__file__).resolve().parents[2])
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from isolated_studio import APP_PATH
sys.path.insert(0, str(APP_PATH))
import server
from playwright.sync_api import sync_playwright
from unittest.mock import patch
with tempfile.TemporaryDirectory() as d:
    p = Path(d)
    src = p / 'Music'
    src.mkdir()
    f = src / 'Song.wav'
    f.write_bytes(b'test')
    online = p / 'Online Music Library'
    online.mkdir()
    state = {'tracks': [{'id': 'track1', 'title': 'Test Song', 'artist': 'Test Artist', 'album': 'Test Album', 'duration': 205, 'status': 'ready', 'source_path': str(f), 'file': str(f)}, {'id': 'track2', 'title': 'Second Song', 'artist': 'Test Artist', 'album': 'Test Album', 'duration': 210, 'status': 'ready', 'source_path': str(
        src / 'Second.wav'), 'file': str(f)}], 'albums': [{'id': 'abcdefabcdef', 'number': '01', 'title': 'AVALONian Mix', 'subtitle': 'Test Mix', 'tracks': []}], 'current': 'abcdefabcdef', 'library_sources': [str(src), str(online)], 'artist_library': [], 'youtube_ids': {}}
    with patch.multiple(server, STATE=state, DB=p / 'library.json', DATA=p), patch.object(server.native_burner, 'drives', return_value=[]), patch.object(server.discovery_feeds, 'artist_search', return_value={'artists': [{'id': 'test-id', 'name': 'Test Artist', 'disambiguation': 'Band', 'country': 'US'}]}), patch.object(server.artist_discovery, 'artist_albums', return_value={'artist': {'id': 'test-id', 'name': 'Test Artist'}, 'albums': []}), patch.object(server.music_sources23, 'youtube_charts', return_value={'source': 'YouTube Music', 'sections': []}), patch.object(server.music_sources23, 'youtube_home', return_value={'source': 'YouTube Music', 'sections': []}):
        http = server.ThreadingHTTPServer(('127.0.0.1', 0), server.Handler)
        threading.Thread(target=http.serve_forever, daemon=True).start()
        with sync_playwright() as pw:
            browser = pw.chromium.launch(executable_path='/usr/bin/chromium', args=['--no-sandbox'])
            page = browser.new_page(viewport={'width': 1600, 'height': 900}, accept_downloads=True)
            errors = []
            page.on('pageerror', lambda e: errors.append(str(e)))
            page.on('dialog', lambda dialog: dialog.accept())
            import urllib.request
            import urllib.error
            import urllib.parse

            def bridge(req):
                import base64
                dest = f'http://127.0.0.1:{http.server_port}' + req['path']
                request = urllib.request.Request(dest, data=req.get('body', '').encode() if req.get(
                    'body') else None, method=req.get('method', 'GET'), headers={'Content-Type': 'application/json'})
                try:
                    response = urllib.request.urlopen(request, timeout=8)
                except urllib.error.HTTPError as exc:
                    response = exc
                return {'status': response.status, 'body': base64.b64encode(response.read()).decode(), 'type': response.headers.get('Content-Type', 'application/json')}
            page.expose_function('bridge26', bridge)
            import re
            html = Path('app/index.html').read_text()
            html = re.sub(r'<script src="/ui/([^" ]+)"></script>', lambda m: '<script>' + Path(
                'app', m[1]).read_text().replace('</script>', '<\\/script>') + '</script>', html)
            html = re.sub(r'<link rel="stylesheet" href="/ui/([^" ]+)">', lambda m: '<style>' + Path(
                'app', m[1]).read_text() + '</style>', html)
            shim = """<script>const m26=new Map();Object.defineProperty(window,'localStorage',{value:{getItem:k=>m26.get(k)||null,setItem:(k,v)=>m26.set(k,v),removeItem:k=>m26.delete(k)}});window.fetch=async(path,opts={})=>{let r=await window.bridge26({path:String(path),method:opts.method||'GET',body:opts.body||''});return new Response(Uint8Array.from(atob(r.body),x=>x.charCodeAt(0)),{status:r.status,headers:{'Content-Type':r.type}})};</script>"""
            page.set_content(html.replace('<head>', '<head>' + shim))
            page.wait_for_selector('#folderTree .tree-select')
            page.locator('#modeSongs').click()
            page.wait_for_selector('.catalogrow')
            print('catalog', page.locator('.catalogrow').count())
            page.locator('.catalogrow').filter(
                has_text='Test Song').drag_to(page.locator('#burnDrop'))
            page.wait_for_function(
                "document.querySelector('#burnList').textContent.includes('Test Song')")
            print('drag success', state['albums'][0]['tracks'])
            page.locator('.catalogrow').filter(
                has_text='Second Song').drag_to(page.locator('#burnDrop'))
            page.wait_for_function(
                "document.querySelector('#burnList').textContent.includes('Second Song')")
            print('second drag success', state['albums'][0]['tracks'])
            page.locator('#burnList .burnrow').filter(
                has_text='Test Song').drag_to(page.locator('#burnDrop'))
            page.wait_for_function(
                "document.querySelector('#burnList .burnrow').textContent.includes('Second Song')")
            assert state['albums'][0]['tracks'] == ['track2', 'track1']
            print('reorder success')
            page.locator('#discPreset').select_option('74')
            assert page.locator('#remaining26').inner_text() != '—'
            print('remaining', page.locator('#remaining26').inner_text())
            assert page.locator('#playerVolume').is_visible()
            assert page.locator('#repeatBtn').is_visible()
            assert page.locator('button[onclick="playMix()"]').is_visible()
            assert page.locator('button[onclick="toggleQueuePanel()"]').is_visible()
            assert not page.locator('#queuePanel').is_visible()
            page.locator('button', has_text='Settings').first.click()
            page.locator('#theme26').select_option('barney')
            assert page.locator('html').get_attribute('data-theme') == 'barney'
            page.locator('#settings20 button', has_text='Close').first.click()
            page.locator('button', has_text='Music Discovery').first.click()
            page.wait_for_selector('#discContent')
            assert 'Apple Music' not in page.locator('#discContent').inner_text()
            page.locator('.disc-side button', has_text='YouTube Artist Library').click()
            page.locator('#artistQuery').fill('Test')
            page.wait_for_selector('#artistSuggestions26 button')
            page.locator('#artistSuggestions26 button').first.click()
            page.wait_for_function(
                "document.querySelector('#artistResults').textContent.includes('Test Artist')")
            print('suggestions pass')
            page.locator('button', has_text=re.compile('^CD Studio$')).click()
            with page.expect_download() as download:
                page.locator('button', has_text='Print CD case PDF').click()
            file = download.value.path()
            assert Path(file).read_bytes().startswith(b'%PDF')
            print('PDF download pass')
            print('ERRORS', errors)
            assert not errors
            browser.close()
        http.shutdown()
