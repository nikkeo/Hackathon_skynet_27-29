"""Local integration checks with synthetic HTML; never uses chat contents."""
import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

from bs4 import BeautifulSoup
from export_chat import Exporter, discover_messages, png_check
from PIL import Image


def args(source, out, http=False):
    return SimpleNamespace(html=source, output=out, browser=None, http=http,
                           width=1440, scale=1, visual_selector=[])


class ExportTest(unittest.TestCase):
    def test_classic_layout_http_and_verbatim_content(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            Image.new('RGB',(12,12),'red').save(root/'attachment.png')
            source = root/'chat.html'
            source.write_text('''<!doctype html><html><head><title>Fixture</title>
            <style>.card{border:1px solid black;padding:16px;background:#eee}</style></head><body>
            <div data-message-author-role="user" data-message-id="u1"><div class="whitespace-pre-wrap">Line 1\nLine 2</div><img src="attachment.png" alt="attachment"></div>
            <div data-message-author-role="assistant" data-message-id="a1"><div class="markdown">
            <h2>Heading</h2><p>Before <strong>bold</strong> &amp; <em>italic</em>.</p>
            <div data-client-defined-widget="code_block"><div data-chatgpt-copy-code="def f():&#10;    return &quot;```&quot;&#10;">only a virtualized fragment</div></div>
            <div class="card" data-export-visual>Card text: one copy only</div>
            <p>After card.</p><table><tr><th>A</th><th>B</th></tr><tr><td>1</td><td>2</td></tr></table>
            <div data-d-component="math" data-d-block><span class="katex"><math><semantics><annotation encoding="application/x-tex">x^2</annotation></semantics></math><span>duplicate visual math</span></span></div>
            <p><a href="https://example.org">Link</a></p></div></div></body></html>''')
            exp = Exporter(args(source,root/'out',http=True))
            self.assertEqual(exp.run(),0)
            md = (root/'out/conversation.md').read_text()
            manifest = json.loads((root/'out/export-manifest.json').read_text())
            self.assertTrue(manifest['checks']['ordinary_text_exact'])
            self.assertTrue(manifest['checks']['code_exact'])
            self.assertEqual(manifest['checks']['math_count'],1)
            self.assertIn('````\ndef f():\n    return "```"\n````',md)
            self.assertNotIn('virtualized',md)
            self.assertNotIn('Card text',md)
            self.assertNotIn('duplicate visual math',md)
            self.assertLess(md.index('Before'),md.index('visual-001.png'))
            self.assertLess(md.index('visual-001.png'),md.index('After card'))
            self.assertEqual(len(manifest['images']),2)

    def test_unrecoverable_image_canvas_and_empty_png(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            source=root/'chat.html'
            source.write_text('''<html><title>Lost</title><body>
            <div data-message-author-role="user"><img src="blob:https://example.org/dead" alt="lost"></div>
            <div data-message-author-role="assistant"><p>Before.</p><canvas width="200" height="100"></canvas><p>After.</p></div>
            </body></html>''')
            exp=Exporter(args(source,root/'out'))
            self.assertEqual(exp.run(),2)
            self.assertEqual(len(exp.errors),2)
            self.assertEqual(len(exp.images),0)
            md=(root/'out/conversation.md').read_text()
            self.assertIn('Before.',md)
            self.assertIn('After.',md)
            self.assertNotIn('![]',md)
            Image.new('RGB',(10,10),'white').save(root/'blank.png')
            with self.assertRaises(ValueError):
                png_check(root/'blank.png')

    def test_heading_layout_order(self):
        soup=BeautifulSoup('<main><div><h4 data-conversation-role="user">You</h4><p>First</p></div><div><span hidden data-chatgpt-agent-turn-start></span><button>Processed in 3m</button></div><div><h4 data-conversation-role="assistant">GPT</h4><div data-markdown-text-style="assistant-message"><p>Second</p></div></div></main>','html.parser')
        for i,n in enumerate(soup.find_all()):n['data-export-node']=str(i)
        messages=discover_messages(soup)
        self.assertEqual([m['role'] for m in messages],['user','assistant'])
        self.assertIn('First',messages[0]['node'].get_text())
        self.assertEqual(messages[1]['node'].get_text(),'Second')
        self.assertEqual(messages[1]['prefix'],'Processed in 3m')


if __name__=='__main__':
    unittest.main()
