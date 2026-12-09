"""Release 2.1 regression checks. Physical Windows burning needs optical hardware."""
from pathlib import Path
import unittest
import json
import tempfile
from unittest.mock import patch
import sys
from isolated_studio import APP_PATH
sys.path.insert(0, str(APP_PATH))
import discovery_feeds

APP = Path(__file__).resolve().parents[1] / 'app'


class LayoutTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.html = (APP / 'index.html').read_text(encoding='utf-8')
        cls.js = (APP / 'v21.js').read_text(encoding='utf-8')
        cls.discovery = (APP / 'discovery20.js').read_text(encoding='utf-8')

    def test_header_navigation(self):
        h = self.html.split('</header>')[0]
        self.assertIn('>Music Discovery</button>', h)
        self.assertIn('id="activityFeed22"', h)
        self.assertIn('id="conversionFeed22"', h)
        self.assertNotIn('Open Media Player</button>', h)
        self.assertNotIn('Open exported CDs</button>', h)

    def test_discovery_houses_youtube_tools(self):
        self.assertNotIn('>Open YouTube Scanner</button>', self.html)
        self.assertIn("['youtube','YouTube Scanner']", self.discovery)
        self.assertIn("['artistlib','YouTube Artist Library']", self.discovery)

    def test_mix_information_not_a_playlist(self):
        self.assertIn('03 / Mix information', self.html)
        self.assertNotIn('id="mixCards20"', self.html)
        self.assertIn('id="mixArtwork21"', self.html)

    def test_diag_is_modal(self):
        self.assertIn('<dialog id="diag21"', self.html)
        self.assertIn('diag21', self.js)
        self.assertIn("result.stages", self.js)

    def test_three_column_defaults(self):
        self.assertIn('[60,25]', self.js)
        self.assertIn("const storageKey='avalonian-columns-v21'", self.js)
        self.assertIn('widths[0]=60;widths[1]=25', self.js)

    def test_feed_navigation_allows_inflight_other_page(self):
        self.assertIn('loadToken', self.discovery)
        self.assertNotIn('if(D20.busy)return', self.discovery)


class ChartTests(unittest.TestCase):
    def test_chart_can_fallback_to_second_provider(self):
        fake = {'feed': {'results': [
            {'id': '12', 'name': 'Test', 'artistName': 'Artist', 'genres': []}]}}
        with tempfile.TemporaryDirectory() as directory:
            with patch.object(discovery_feeds, '_fetch', side_effect=[OSError('first failed'), fake]):
                result = discovery_feeds.chart('us', 'songs', 10)
            self.assertEqual(result['items'][0]['title'], 'Test')
            self.assertEqual(result['items'][0]['rank'], 1)

    def test_chart_ranking_not_synthesized(self):
        fake = {'feed': {'results': []}}
        with patch.object(discovery_feeds, '_fetch', return_value=fake):
            result = discovery_feeds.chart('us', 'songs', 10)
        self.assertEqual(result['items'], [])


if __name__ == '__main__':
    unittest.main()
