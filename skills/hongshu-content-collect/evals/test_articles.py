"""Offline WeChat article cases."""
import contextlib
import io
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
from extract_weixin import extract
import weixin_collect as collect


class ArticleTests(unittest.TestCase):
    def test_cross_link_needs_same_article(self):
        url = 'https://mp.weixin.qq.com/s?__biz=news&mid=17&idx=2'
        page = extract('<meta property="og:url" content="https://mp.weixin.qq.com/s/example">'
                       '<script>var biz="news"; var mid="17"; var idx="2";</script>')
        self.assertFalse(collect._weixin_url_mismatch(url, page['canonical_url'], page['article_fields']))
        self.assertTrue(collect._weixin_url_mismatch(url.replace('17', '18'), page['canonical_url'], page['article_fields']))

    def test_same_filename_batch_resumes(self):
        with tempfile.TemporaryDirectory() as directory, contextlib.redirect_stdout(io.StringIO()):
            root = Path(directory)
            out = root / 'out'
            urls = ['https://mp.weixin.qq.com/s/' + key for key in ('articleA', 'articleB')]
            for i, url in enumerate(urls, 1):
                folder = root / f'item-{i:02d}'
                folder.mkdir()
                (folder / 'article.html').write_text(
                    f'<meta property="og:url" content="{url}"><h1 id="activity-name">读书</h1>'
                    f'<span id="publish_time">2026-01-10</span><div id="js_content">第{i}篇内容</div>', encoding='utf-8')
            parser = collect.build_parser()
            collect.prepare_command(parser.parse_args(['prepare', *urls, '--output-dir', str(out), '--work-dir', directory]))
            decisions = root / 'decisions.json'
            collect.write_json(decisions, {'items': [dict(index=i, tags=['读书']) for i in (1, 2)]})
            args = parser.parse_args(['finish', '--manifest', str(root / 'manifest.json'), '--decisions', str(decisions)])
            self.assertEqual(collect.finish_command(args), 0)
            paths = [item['output_path'] for item in collect.load_json(args.manifest)['items']]
            self.assertEqual(collect.finish_command(args), 0)
            items = collect.load_json(args.manifest)['items']
            self.assertEqual([item['output_path'] for item in items], paths)
            self.assertEqual(len(set(paths)), 2)
            for item, url in zip(items, urls):
                self.assertIn(url, Path(item['output_path']).read_text(encoding='utf-8'))


if __name__ == '__main__':
    unittest.main()
