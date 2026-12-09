from playwright.sync_api import sync_playwright
from pathlib import Path
import json
APP = Path(__file__).resolve().parents[2] / 'app'
aid = '11111111-1111-1111-1111-111111111111'
bid = '22222222-2222-2222-2222-222222222222'
vid = 'a1234567890'
pid = 'PL_123456789'
artist = {'id': aid, 'name': 'Test Artist', 'albums': []}
album = {'id': bid, 'title': 'Test Album', 'year': '2020', 'artwork': 'https://coverartarchive.org/release-group/' + bid + '/front-250',
         'tracks': [{'title': 'Test Song', 'number': '1', 'artist': 'Test Artist', 'duration': 180, 'recording_id': 'r1', 'youtube_url': '', 'youtube_id': ''}]}
state = {'tracks': [], 'albums': [{'id': 'abcdef123456', 'title': 'AVALONian Mix', 'number': '01',
                                   'subtitle': 'Test Mix', 'tracks': []}], 'current': 'abcdef123456', 'library_sources': [], 'artist_library': []}
chart = {'source': 'Apple Music promotional RSS', 'country': 'US', 'reporting_date': '2026-12-07',
         'items': [{'title': 'Chart Song', 'artist': 'Test Artist', 'rank': 1, 'artwork': 'https://is1-ssl.mzstatic.com/example.jpg', 'url': 'https://music.apple.com/us/album/test/1', 'genre': 'Rock'}]}
ychart = {'source': 'YouTube Music charts', 'reporting_date': '2026-12-07', 'sections': [{'title': 'Top videos', 'items': [
    {'title': 'Chart Playlist', 'playlist_id': pid, 'type': 'playlist', 'url': 'https://music.youtube.com/playlist?list=' + pid}]}]}
playlist = {'source': 'YouTube Music playlist', 'title': 'Chart Playlist', 'url': 'https://music.youtube.com/playlist?list=' + pid,
            'items': [{'title': 'Test Song', 'artist': 'Test Artist', 'video_id': vid, 'duration': 180, 'url': 'https://www.youtube.com/watch?v=' + vid}]}
search = [{'id': vid, 'title': 'Test Song', 'channel': 'Test Artist', 'url': 'https://www.youtube.com/watch?v=' +
           vid, 'thumbnail': '', 'duration': 180, 'artist_match': True, 'imported': False}]
from urllib.parse import urlparse, parse_qs
with sync_playwright() as p:
    b = p.chromium.launch(executable_path='/usr/bin/chromium', headless=True, args=['--no-sandbox'])
    page = b.new_page(viewport={'width': 1600, 'height': 900})
    errs = []
    page.on('pageerror', lambda e: errs.append(str(e)))

    def route(r):
        u = urlparse(r.request.url)
        path = u.path
        q = parse_qs(u.query)
        data = {}
        if path == '/':
            return r.fulfill(body=(APP / 'index.html').read_text(), content_type='text/html')
        if path.startswith('/ui/'):
            f = APP / path.rsplit('/', 1)[-1]
            return r.fulfill(body=f.read_bytes(), content_type='text/css' if f.suffix == '.css' else 'image/svg+xml' if f.suffix == '.svg' else 'application/javascript')
        if path.startswith('/api/artist-cover/') or path.startswith('/api/discovery/artwork') or path.startswith('/api/mix-cover/'):
            return r.fulfill(status=404, body='')
        if path == '/api/state':
            data = {'state': state}
        elif path == '/api/jobs':
            data = {'jobs': []}
        elif path == '/api/discovery/charts':
            data = {**chart, 'kind': q.get('kind', ['songs'])[0]}
        elif path == '/api/discovery/music/charts' or path == '/api/discovery/music/home':
            data = ychart
        elif path == '/api/discovery/music/playlist':
            data = playlist
        elif path == '/api/discovery/music/search':
            data = {'source': 'YouTube Music', 'items': ychart['sections'][0]['items']}
        elif path == '/api/discovery/music/directory':
            data = {'billboard': [
                {'title': 'Hot 100', 'url': 'https://www.billboard.com/charts/hot-100/'}], 'spotify': [], 'samsung': [], 'other': []}
        elif path == '/api/discovery/new':
            data = {'source': 'MusicBrainz', 'items': [
                {**album, 'artist': 'Test Artist', 'date': '2026-12-07', 'url': 'https://musicbrainz.org/'}], 'period_days': 30}
        elif path == '/api/artist-library':
            data = {'artists': state['artist_library']}
        elif path == '/api/discovery/search':
            data = {'artists': [artist]}
        elif path in ['/api/discovery/artist', '/api/artist/discover']:
            data = {'artist': artist, 'albums': [album]}
        elif path == '/api/artist/album-tracks':
            data = {'tracks': album['tracks']}
        elif path == '/api/artist/save':
            state['artist_library'] = [artist]
            data = {'ok': True}
        elif path == '/api/artist/import-album':
            artist['albums'] = [{**album, 'imported': True}]
            data = {'album': artist['albums'][0]}
        elif path == '/api/artist/link':
            artist['albums'][0]['tracks'][0]['youtube_url'] = search[0]['url']
            data = {'ok': True}
        elif path == '/api/youtube/search':
            data = {'results': search}
        elif path == '/api/youtube/import-batch':
            data = {'count': 1, 'skipped': 0, 'job': 'job'}
        return r.fulfill(body=json.dumps(data), content_type='application/json')
    # Inline the shipped scripts/styles and simulate network responses inside the browser.
    html = (APP / 'index.html').read_text()
    import re
    html = re.sub(r'<script src="/ui/([^"]+)"></script>', lambda m: '<script>' +
                  (APP / m.group(1)).read_text() + '</script>', html)
    html = re.sub(r'<link rel="stylesheet" href="/ui/([^"]+)">', lambda m: '<style>' + (
        APP / m.group(1)).read_text() + '</style>', html)
    fixtures = {'artist': artist, 'album': album, 'state': state,
                'chart': chart, 'ychart': ychart, 'playlist': playlist, 'search': search}
    mock = """<script>const F=FIXTURES; Object.defineProperty(window,"localStorage",{value:{getItem:()=>null,setItem:()=>{},removeItem:()=>{}}}); window.alert=console.log; window.confirm=()=>true;window.fetch=async function(path,opts={}){let p=String(path).split('?')[0],q=new URLSearchParams(String(path).split('?')[1]||''),data={};if(p==='/api/state')data={state:F.state};else if(p==='/api/jobs')data={jobs:[]};else if(p==='/api/discovery/charts')data={...F.chart,kind:q.get('kind')||'songs'};else if(p==='/api/discovery/music/charts'||p==='/api/discovery/music/home')data=F.ychart;else if(p==='/api/discovery/music/playlist')data=F.playlist;else if(p==='/api/discovery/music/search')data={source:'YouTube Music',items:F.ychart.sections[0].items};else if(p==='/api/discovery/music/directory')data={billboard:[{title:'Hot 100',url:'https://www.billboard.com/charts/hot-100/'}],spotify:[],samsung:[],other:[]};else if(p==='/api/discovery/new')data={source:'MusicBrainz',items:[{...F.album,artist:'Test Artist',date:'2026-12-07',url:'https://musicbrainz.org/'}],period_days:30};else if(p==='/api/artist-library')data={artists:F.state.artist_library};else if(p==='/api/discovery/search')data={artists:[F.artist]};else if(p==='/api/discovery/artist'||p==='/api/artist/discover')data={artist:F.artist,albums:[F.album]};else if(p==='/api/artist/album-tracks')data={tracks:F.album.tracks};else if(p==='/api/artist/save'){F.state.artist_library=[F.artist];data={ok:true}}else if(p==='/api/artist/import-album'){F.artist.albums=[{...F.album,imported:true}];data={album:F.artist.albums[0]}}else if(p==='/api/artist/link'){F.artist.albums[0].tracks[0].youtube_url=F.search[0].url;data={ok:true}}else if(p==='/api/youtube/search')data={results:F.search};else if(p==='/api/youtube/import-batch')data={count:1,skipped:0,job:'job'};return {ok:true,json:async()=>JSON.parse(JSON.stringify(data))}};</script>""".replace('FIXTURES', json.dumps(fixtures))
    html = html.replace('<head>', '<head>' + mock, 1)
    page.set_content(html, wait_until='domcontentloaded')
    page.set_default_timeout(4000)
    page.wait_for_timeout(400)
    print("errors", errs, flush=True)
    page.wait_for_function('S!==null', timeout=2000)
    height = page.locator('header.studio22-header').bounding_box()['height']
    print('header height', height)
    assert height < 150
    page.get_by_role('button', name='Music Discovery', exact=True).click()
    page.get_by_text('Chart Playlist', exact=True).first.wait_for()
    page.locator('.disc-side').get_by_role('button', name='Charts', exact=True).click()
    page.get_by_role('button', name='Open playlist', exact=True).first.click()
    page.get_by_text('1. Test Song').wait_for()
    page.get_by_role('button', name='Select all', exact=True).click()
    page.get_by_role('button', name='Import selected (1)', exact=True).wait_for()
    page.get_by_role('button', name='Open in scanner', exact=True).click()
    page.get_by_text('Test Song', exact=True).first.wait_for()
    page.locator('.disc-side').get_by_role('button', name='My Artists', exact=True).click()
    page.get_by_text('No artists imported yet.', exact=False).wait_for()
    page.locator('#d20query').fill('Test Artist')
    page.locator('#d20query').press('Enter')
    page.get_by_role('button', name='View songs', exact=True).first.click()
    page.get_by_role('button', name='Import Album', exact=True).first.click()
    page.get_by_role('button', name='Find Video', exact=True).first.click()
    page.get_by_role('button', name='Link to album track', exact=True).first.click()
    page.get_by_role('button', name='Find Video', exact=True).first.wait_for()
    page.get_by_text('Video linked', exact=False).first.wait_for()
    page.locator('.disc-side').get_by_role('button', name='My Albums', exact=True).click()
    page.get_by_text('Test Album', exact=True).first.wait_for()
    page.locator('.disc-side').get_by_role('button',
                                           name='YouTube Artist Library', exact=True).click()
    page.locator('#artistDialog').wait_for()
    page.get_by_role('button', name='CD Studio', exact=True).click()
    assert page.locator('#integratedPlayer').is_visible()
    assert not errs, errs
    print('UI test passed', len(errs), 'JS errors')
    b.close()
