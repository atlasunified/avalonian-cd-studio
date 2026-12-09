from playwright.sync_api import sync_playwright
from pathlib import Path
import re
import json
app = Path(__file__).resolve().parents[2] / 'app'
root = 'C:/Studio/Data/Online Music Library'
state = {'library_sources': [root, 'D:/Music'], 'artist_library': [], 'current': 'abcdef123456', 'albums': [{'id': 'abcdef123456', 'title': 'AVALONian Mix', 'subtitle': 'Saved Mix', 'number': '01', 'tracks': ['song1', 'song2']}], 'tracks': [{'id': 'song1', 'title': 'Assigned online song', 'artist': 'Artist', 'duration': 180, 'source_path': root + '/Artist/Singles/song1.wav',
                                                                                                                                                                                                                                                  'file': 'song1.wav', 'status': 'ready'}, {'id': 'song2', 'title': 'Second song', 'artist': 'Artist', 'duration': 180, 'source_path': root + '/Artist/Singles/song2.wav', 'file': 'song2.wav', 'status': 'ready'}, {'id': 'song3', 'title': 'Unassigned song', 'artist': 'Artist', 'duration': 180, 'source_path': root + '/Artist/Singles/song3.wav', 'file': 'song3.wav', 'status': 'ready'}]}
html = (app / 'index.html').read_text()
html = re.sub(r'<script src="/ui/([^\"]+)"></script>',
              lambda m: '<script>' + (app / m.group(1)).read_text() + '</script>', html)
html = re.sub(r'<link rel="stylesheet" href="/ui/([^\"]+)">',
              lambda m: '<style>' + (app / m.group(1)).read_text() + '</style>', html)
mock = '''<script>const st=STATE;Object.defineProperty(window,'localStorage',{value:{getItem:()=>null,setItem:()=>{},removeItem:()=>{}}});window.alert=console.log;window.fetch=async function(path,opts={}){let p=String(path).split('?')[0],d={};if(p==='/api/state')d={state:st};if(p==='/api/jobs')d={jobs:[]};if(p==='/api/burn/drives')d={drives:[]};if(p==='/api/albums/shuffle'){st.albums[0].tracks.reverse();d={ok:true}}return {ok:true,json:async()=>JSON.parse(JSON.stringify(d))}};</script>'''.replace(
    'STATE', json.dumps(state))
html = html.replace('<head>', '<head>' + mock, 1)
with sync_playwright() as p:
    b = p.chromium.launch(executable_path='/usr/bin/chromium', headless=True, args=['--no-sandbox'])
    page = b.new_page(viewport={'width': 1600, 'height': 900})
    errors = []
    page.on('pageerror', lambda e: errors.append(str(e)))
    page.set_content(html)
    page.wait_for_function('S!==null')
    page.locator('#modeSongs').click()
    assert 'Unassigned song' in page.locator('#library').inner_text()
    assert 'Assigned online song' not in page.locator('#library').inner_text()
    page.evaluate("openMixFolder25('')")
    page.locator('#library .music-album').first.click()
    assert 'Assigned online song' in page.locator('#library').inner_text()
    assert 'Second song' in page.locator('#library').inner_text()
    page.get_by_role('button', name='Shuffle', exact=True).last.click()
    page.wait_for_function("album().tracks[0]==='song2'")
    assert page.locator('#burnList .burnrow').first.inner_text().find('Second song') >= 0
    assert page.get_by_text('EXPORT WAV BURN FOLDER', exact=True).count() == 0
    assert not errors, errors
    print('Mix folder, hidden assigned tracks and shuffle UI passed; no JS errors')
    b.close()
