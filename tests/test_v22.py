from pathlib import Path
import unittest
import sys
import threading
from urllib.request import urlopen
from isolated_studio import APP_PATH

sys.path.insert(0, str(APP_PATH))
import server
APP = Path(__file__).resolve().parents[1] / 'app'


class V22Integration(unittest.TestCase):
    def test_header_has_inline_player_and_feeds(self):
        h = (APP / 'index.html').read_text().split('</header>')[0]
        for s in ('id="headerPlayer22"', 'id="activityFeed22"', 'id="conversionFeed22"', 'Music Discovery'):
            self.assertIn(s, h)
        self.assertNotIn('openActivity21()', h)
        self.assertNotIn('openConversions21()', h)

    def test_discovery_nav_integrated(self):
        js = (APP / 'discovery20.js').read_text()
        for s in ("['youtube','YouTube Scanner']", "['artistlib','YouTube Artist Library']", "D20countryPicker22()", "page==='youtube'||page==='artistlib'"):
            self.assertIn(s, js)

    def test_docked_existing_tools_and_single_player(self):
        js = (APP / 'v22.js').read_text()
        for s in ('dock.appendChild(player)', "container.appendChild(tool)", "window.openYoutube=function()", "window.openArtistLibrary=function()"):
            self.assertIn(s, js)

    def test_static_routes(self):
        with server.ThreadingHTTPServer(('127.0.0.1', 0), server.Handler) as http:
            thread = threading.Thread(target=http.serve_forever, daemon=True)
            thread.start()
            try:
                for filename in ('v22.js', 'v22.css'):
                    with self.subTest(filename=filename):
                        url = f'http://127.0.0.1:{http.server_port}/ui/{filename}'
                        with urlopen(url, timeout=5) as response:
                            self.assertEqual(response.read(), (APP / filename).read_bytes())
            finally:
                http.shutdown()
                thread.join()
