"""Browser workflow with a real FFmpeg waveform and simulated external providers."""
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
from test_v27 import source
with tempfile.TemporaryDirectory() as d:
    p = Path(d)
    src = source(p / 'Sample.wav')
    state = {'tracks': [{'id': 'track1', 'title': 'Test song', 'artist': 'Test Band', 'duration': 7, 'reference_duration': 5, 'status': 'ready', 'source_path': str(src), 'file': str(
        src)}], 'albums': [{'id': 'abcdefabcdef', 'number': '01', 'title': 'AVALONian Mix', 'subtitle': 'Test Mix', 'tracks': ['track1']}], 'current': 'abcdefabcdef', 'library_sources': [str(p)], 'artist_library': [], 'youtube_ids': {}}
    artist = {'id': 'test-artist', 'name': 'Test Band'}
    albums = [{'id': 'album1', 'title': 'Later album', 'date': '2020-11-01', 'year': '2020'},
              {'id': 'album2', 'title': 'Earlier album', 'date': '2020-01-01', 'year': '2020'}]
    chart = {'source': 'Mock YouTube feed', 'sections': [{'title': 'Artists', 'items': [
        {'title': 'Test Band', 'type': 'artist', 'artist': 'Wrong generic subtitle', 'browse_id': 'UCabcdef'}]}]}
    with patch.multiple(server, STATE=state, DB=p / 'library.json', DATA=p), patch.object(server.native_burner, 'drives', return_value=[]), patch.object(server.artist_discovery, 'artist_albums', return_value={'artist': artist, 'albums': albums}) as discover, patch.object(server.music_sources23, 'youtube_charts', return_value=chart):
        http = server.ThreadingHTTPServer(('127.0.0.1', 0), server.Handler)
        threading.Thread(target=http.serve_forever, daemon=True).start()
        with sync_playwright() as pw:
            browser = pw.chromium.launch(executable_path='/usr/bin/chromium', args=['--no-sandbox'])
            page = browser.new_page(viewport={'width': 1600, 'height': 900})
            errors = []
            page.on('pageerror', lambda e: errors.append(str(e)))
            page.on('dialog', lambda x: x.accept())

            def bridge(req):
                dest = f'http://127.0.0.1:{http.server_port}' + req['path']
                request = urllib.request.Request(dest, data=req.get('body', '').encode() if req.get(
                    'body') else None, method=req.get('method', 'GET'), headers={'Content-Type': 'application/json'})
                try:
                    response = urllib.request.urlopen(request, timeout=12)
                except urllib.error.HTTPError as exc:
                    response = exc
                return {'status': response.status, 'body': base64.b64encode(response.read()).decode(), 'type': response.headers.get('Content-Type', 'application/json')}
            page.expose_function('bridge27', bridge)
            html = (ROOT / 'app/index.html').read_text()
            html = re.sub(r'<script src="/ui/([^" ]+)"></script>', lambda m: '<script>' + (
                ROOT / 'app' / m[1]).read_text().replace('</script>', '<\\/script>') + '</script>', html)
            html = re.sub(r'<link rel="stylesheet" href="/ui/([^" ]+)">', lambda m: '<style>' + (
                ROOT / 'app' / m[1]).read_text() + '</style>', html)
            shim = """<script>const st27=new Map();Object.defineProperty(window,'localStorage',{value:{getItem:k=>st27.get(k)||null,setItem:(k,v)=>st27.set(k,v),removeItem:k=>st27.delete(k)}});window.fetch=async(path,opts={})=>{let r=await window.bridge27({path:String(path),method:opts.method||'GET',body:opts.body||''});return new Response(Uint8Array.from(atob(r.body),x=>x.charCodeAt(0)),{status:r.status,headers:{'Content-Type':r.type}})};</script>"""
            page.set_content(html.replace('<head>', '<head>' + shim))
            page.wait_for_function('S!==null')
            page.get_by_role('button', name='Music Discovery', exact=True).click()
            page.get_by_role('button', name='Explore artist', exact=True).first.click()
            page.wait_for_function(
                "document.querySelector('#artistResults').textContent.includes('Earlier album')")
            assert discover.call_args.args[0] == 'Test Band'
            assert page.locator('#artistDialog').evaluate('(e)=>e.tagName') == 'SECTION'
            assert page.locator(
                '.artist-album strong').all_inner_texts() == ['Earlier album', 'Later album']
            assert page.locator('.artist-album img').count() == 2
            page.locator('#artistAlbumOrder').select_option('year-desc')
            assert page.locator(
                '.artist-album strong').all_inner_texts() == ['Later album', 'Earlier album']
            page.locator('.disc-side button', has_text='YouTube Scanner').click()
            assert page.locator('#youtubeDialog').is_visible()
            assert page.locator('#youtubeDialog').evaluate('(e)=>e.tagName') == 'SECTION'
            page.get_by_role('button', name='CD Studio').click()
            page.get_by_role('button', name='Scan Mix Audio').click()
            page.wait_for_function(
                "document.querySelector('#scanRows27').textContent.includes('PASS')")
            page.get_by_role('button', name='Edit waveform').click()
            page.wait_for_function('AUD27.data!==null')
            page.get_by_role('button', name='Trim edge silence').click()
            page.get_by_role('button', name='Save edit to this mix').click()
            page.wait_for_function("!document.querySelector('#audioDialog27').open")
            assert 'track1' in state['albums'][0]['audio_edits']
            assert state['tracks'][0]['duration'] == 7
            page.locator('#scanDialog27 button', has_text='Close').click()
            page.locator('#discPreset').select_option('74')
            page.locator('#gapMode27').select_option('dao')
            assert 'DAO' in page.locator('#discPlan24').inner_text()
            assert not errors, errors
            print('v2.7: in-page discovery, artist identity, full-date sorting, scan, waveform trim, saved ranges and gap mode passed; no JS errors.')
            browser.close()
        http.shutdown()
