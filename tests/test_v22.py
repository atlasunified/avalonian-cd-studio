from pathlib import Path
import unittest
APP=Path(__file__).resolve().parents[1]/'app'
class V22Integration(unittest.TestCase):
 def test_header_has_inline_player_and_feeds(self):
  h=(APP/'index.html').read_text().split('</header>')[0]
  for s in ('id="headerPlayer22"','id="activityFeed22"','id="conversionFeed22"','Music Discovery'):
   self.assertIn(s,h)
  self.assertNotIn('openActivity21()',h)
  self.assertNotIn('openConversions21()',h)
 def test_discovery_nav_integrated(self):
  js=(APP/'discovery20.js').read_text()
  for s in ("['youtube','YouTube Scanner']","['artistlib','YouTube Artist Library']","D20countryPicker22()", "page==='youtube'||page==='artistlib'"):
   self.assertIn(s,js)
 def test_docked_existing_tools_and_single_player(self):
  js=(APP/'v22.js').read_text()
  for s in ('dock.appendChild(player)',"container.appendChild(tool)","window.openYoutube=function()", "window.openArtistLibrary=function()"):
   self.assertIn(s,js)
 def test_static_routes(self):
  s=(APP/'server.py').read_text()
  self.assertIn("'/ui/v22.js','/ui/v22.css'",s)
