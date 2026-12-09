"""Exercise the v2.8 regressions with a real browser, WAV file and simulated services."""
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
    state = {'tracks': [{'id': 'track1', 'title': 'Track One ((OFFICIAL LYRIC VIDEO))', 'artist': 'Actual Artist', 'youtube_id': 'a1234567890', 'duration': 7, 'status': 'ready', 'source_path': str(src), 'file': str(src)}], 'albums': [
        {'id': 'abcdefabcdef', 'number': '01', 'title': 'AVALONian Mix', 'subtitle': 'Test Mix', 'tracks': ['track1']}], 'current': 'abcdefabcdef', 'library_sources': [str(p)], 'artist_library': [], 'youtube_ids': {}, 'preferences': {'theme': 'ocean'}}
    artist = {'id': 'test-artist', 'name': 'Actual Artist'}
    albums = [{'id': 'album1', 'title': 'First album', 'date': '2020-11-01', 'year': '2020'}]
    chart = {'source': 'Mock YouTube feed', 'sections': [{'title': 'Songs', 'items': [{'title': 'Track Two', 'artist': 'Actual Artist', 'type': 'song',
                                                                                       'video_id': 'b1234567890', 'duration': 200}, {'title': 'Missing ID song', 'artist': 'Actual Artist', 'type': 'song', 'duration': 180}]}]}
    recordings = {'recordings': [{'id': 'recording-id', 'title': 'Track One',
                                  'artist-credit': [{'name': 'Actual Artist'}], 'length': 9000}]}
    result = {'id': 'c1234567890', 'url': 'https://www.youtube.com/watch?v=c1234567890', 'title': 'Missing ID song',
              'channel': 'Actual Artist', 'duration': 180, 'imported': False, 'thumbnail': '', 'artist_match': True}
    with patch.multiple(server, STATE=state, DB=p / 'library.json', DATA=p, JOBS={}), patch.object(server.native_burner, 'drives', return_value=[{'id': 'drive', 'name': 'Mock CD drive'}]), patch.object(server.native_burner, 'capacity', return_value={'seconds': 4400, 'available_sectors': 330000, 'supported_speeds': [], 'existing_tracks': 0}), patch.object(server.native_burner, 'diagnose', return_value={'stages': [{'step': 'Mock recorder', 'ok': True, 'detail': 'OK'}], 'writable': True, 'available_seconds': 4400}), patch.object(server.artist_discovery, 'artist_albums', return_value={'artist': artist, 'albums': albums}) as discover, patch.object(server.artist_discovery, 'get', return_value=recordings), patch.object(server.music_sources23, 'youtube_charts', return_value=chart), patch.object(server, 'youtube_search', return_value=[result]) as search:
        http = server.ThreadingHTTPServer(('127.0.0.1', 0), server.Handler)
        threading.Thread(target=http.serve_forever, daemon=True).start()
        with sync_playwright() as pw:
            browser = pw.chromium.launch(executable_path='/usr/bin/chromium', args=['--no-sandbox'])
            page = browser.new_page(viewport={'width': 1600, 'height': 900})
            errors = []
            dialogs = []
            page.on('pageerror', lambda e: errors.append(str(e)))
            page.on('dialog', lambda x: (dialogs.append(x.type), x.accept()))

            def bridge(req):
                dest = f'http://127.0.0.1:{http.server_port}' + req['path']
                request = urllib.request.Request(dest, data=req.get('body', '').encode() if req.get(
                    'body') else None, method=req.get('method', 'GET'), headers={'Content-Type': 'application/json'})
                try:
                    response = urllib.request.urlopen(request, timeout=12)
                except urllib.error.HTTPError as exc:
                    response = exc
                return {'status': response.status, 'body': base64.b64encode(response.read()).decode(), 'type': response.headers.get('Content-Type', 'application/json')}
            page.expose_function('bridge28', bridge)
            html = (ROOT / 'app/index.html').read_text()
            html = re.sub(r'<script src="/ui/([^" ]+)"></script>', lambda m: '<script>' + (
                ROOT / 'app' / m[1]).read_text().replace('</script>', '<\\/script>') + '</script>', html)
            html = re.sub(r'<link rel="stylesheet" href="/ui/([^" ]+)">', lambda m: '<style>' + (
                ROOT / 'app' / m[1]).read_text() + '</style>', html)
            shim = """<script>const st28=new Map();Object.defineProperty(window,'localStorage',{value:{getItem:k=>st28.get(k)||null,setItem:(k,v)=>st28.set(k,v),removeItem:k=>st28.delete(k)}});window.fetch=async(path,opts={})=>{let r=await window.bridge28({path:String(path),method:opts.method||'GET',body:opts.body||''});return new Response(Uint8Array.from(atob(r.body),x=>x.charCodeAt(0)),{status:r.status,headers:{'Content-Type':r.type}})};</script>"""
            page.set_content(html.replace('<head>', '<head>' + shim))
            page.wait_for_function("S!==null&&document.documentElement.dataset.theme==='ocean'")
            assert page.locator('#autoImportRefs').count() == 0
            assert not page.locator('#runtimeNote').is_visible()
            assert 'OFFICIAL' not in page.locator('#burnList').inner_text()
            page.evaluate("notify20('Test status message')")
            assert 'Test status message' in page.locator('#activityFeed22').inner_text()
            assert not page.locator('#notice20').is_visible()
            assert not dialogs
            page.get_by_role('button', name='Diagnose CD drive', exact=True).click()
            page.wait_for_function(
                "document.querySelector('#diag21').open&&document.querySelector('#burnDiagnosis').textContent.includes('PASS')")
            page.locator('#diag21 button', has_text='Close').click()
            page.get_by_role('button', name='Music Discovery', exact=True).click()
            page.get_by_role('button', name='Explore artist', exact=True).first.click()
            page.wait_for_function(
                "document.querySelector('#artistResults').textContent.includes('First album')")
            assert discover.call_args.args[0] == 'Actual Artist'
            page.locator('.disc-side button', has_text=re.compile('^Discover$')).click()
            page.get_by_role('button', name='Find / Import', exact=True).first.click()
            page.wait_for_function(
                "document.querySelector('#ytResults').textContent.includes('Track Two')")
            assert page.evaluate(
                'ytResults[0].url') == 'https://www.youtube.com/watch?v=b1234567890'
            assert page.locator('#ytSelectedCount').inner_text() == '1 selected'
            page.locator('.disc-side button', has_text=re.compile('^Discover$')).click()
            page.get_by_role('button', name='Find / Import', exact=True).nth(1).click()
            page.wait_for_function(
                "document.querySelector('#ytResults').textContent.includes('Missing ID song')")
            assert search.call_args.args[0] == 'Actual Artist Missing ID song'
            page.get_by_role('button', name='CD Studio').click()
            page.get_by_role('button', name='Scan Mix Audio').click()
            page.wait_for_function(
                "document.querySelector('#scanRows27').textContent.includes('File 0:07.00')")
            page.wait_for_function(
                "document.querySelector('#scanRows27').textContent.includes('Use selected metadata')")
            page.get_by_role('button', name='Use selected metadata').click()
            page.wait_for_function("S.tracks[0].recording_id==='recording-id'")
            assert state['tracks'][0]['reference_duration'] == 9
            page.locator('#scanDialog27 button', has_text='Close').click()
            page.evaluate('openSettings20()')
            assert page.locator('#theme26 option').count() == 10
            page.locator('#theme26').select_option('terminal')
            page.wait_for_function("document.documentElement.dataset.theme==='terminal'")
            page.wait_for_timeout(500)
            assert json.loads((p / 'library.json').read_text()
                              )['preferences']['theme'] == 'terminal'
            # A new browser page starts with empty storage, as after a different localhost port.
            page2 = browser.new_page(viewport={'width': 1600, 'height': 900})
            page2.expose_function('bridge28', bridge)
            page2.on('pageerror', lambda e: errors.append(str(e)))
            page2.set_content(html.replace('<head>', '<head>' + shim))
            page2.wait_for_function("S!==null&&document.documentElement.dataset.theme==='terminal'")
            assert not errors, errors
            print('v2.8: artist credit, Find/Import direct and fallback, scan results, recording approval, feed, diagnostic, 8 themes, restart persistence passed.')
            browser.close()
        http.shutdown()
