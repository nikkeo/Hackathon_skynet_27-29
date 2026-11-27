"""Exercise the URL workflow against loopback fixtures, without real accounts."""
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import threading
import unittest


class Quiet(SimpleHTTPRequestHandler):
    def log_message(self,*args):
        pass


class UrlTest(unittest.TestCase):
    def test_live_canvas_blob_and_access_failure(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            (root/'chat.html').write_text('''<!doctype html><html><head><title>Live fixture</title>
            <style>.card {padding:20px;border:2px solid #333;background:#def} canvas{display:block}</style>
            </head><body><div data-message-author-role="user" data-message-id="u1"><p>Question.</p><img id="pic" alt="blob image"></div>
            <div data-message-author-role="assistant" data-message-id="a1"><div class="markdown"><p>Before canvas.</p>
            <canvas id="chart" width="240" height="100"></canvas>
            <div data-export-visual class="card">A card. Keep only its screenshot.</div><p>After card.</p>
            <pre><code>print("exact")\n</code></pre></div></div>
            <script>const c=document.getElementById('chart'); const x=c.getContext('2d');
            x.fillStyle='#eee';x.fillRect(0,0,240,100);x.fillStyle='blue';x.fillRect(15,20,150,35);
            c.toBlob(b=>document.getElementById('pic').src=URL.createObjectURL(b));</script></body></html>''')
            (root/'login.html').write_text('<html><body><h1>Sign in</h1></body></html>')
            server=ThreadingHTTPServer(('127.0.0.1',0),partial(Quiet,directory=str(root)))
            threading.Thread(target=server.serve_forever,daemon=True).start()
            try:
                helper=Path(__file__).with_name('export_url.py')
                result=subprocess.run([sys.executable,str(helper),f'http://127.0.0.1:{server.server_port}/chat.html',
                    '--output',str(root/'out'),'--scale','1'],capture_output=True,text=True,timeout=60)
                self.assertEqual(result.returncode,0,result.stdout+result.stderr)
                manifest=json.loads((root/'out/export-manifest.json').read_text())
                self.assertEqual(len(manifest['messages']),2)
                self.assertEqual(len(manifest['visuals']),2)
                self.assertEqual(len(manifest['images']),3)
                self.assertTrue(all(v['status']=='ok' for v in manifest['visuals']))
                self.assertFalse(manifest['history']['scroll_limit_reached'])
                self.assertEqual(manifest['history']['messages_unmounted'],0)
                md=(root/'out/conversation.md').read_text()
                self.assertNotIn('A card.',md)
                self.assertNotIn('blob:',md)
                self.assertIn('Before canvas.',md)
                self.assertIn('After card.',md)
                self.assertNotIn('JavaScript исходной страницы и service workers отключены',(root/'out/export-report.md').read_text())
                failed=subprocess.run([sys.executable,str(helper),f'http://127.0.0.1:{server.server_port}/login.html',
                    '--output',str(root/'blocked'),'--timeout','1'],capture_output=True,text=True,timeout=20)
                self.assertEqual(failed.returncode,1)
                self.assertTrue((root/'blocked/export-report.md').is_file())
                self.assertFalse((root/'blocked/conversation.md').exists())
            finally:
                server.shutdown()
                server.server_close()


if __name__=='__main__':
    unittest.main()
