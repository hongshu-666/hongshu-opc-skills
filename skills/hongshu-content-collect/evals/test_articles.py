"""Offline WeChat article cases."""
import argparse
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

    def test_personal_byline_stays_in_body(self):
        html = ('<meta property="og:title" content="阅读分享">'
                '<meta name="author" content="张三"><span id="js_name">读书号</span>'
                '<div id="js_content"><p>作者：张三</p><p>今天分享一本好书。</p>'
                '</div>')
        item = extract(html)
        with tempfile.TemporaryDirectory() as directory:
            body = Path(directory) / 'body.md'
            body.write_text(item['body'], encoding='utf-8')
            item.update(index='01', body_path=str(body), input_url='https://mp.weixin.qq.com/s/fixture')
            saved = collect.note_text(item, {'tags': ['阅读']})
        self.assertEqual(saved.split('---', 2)[2].strip(), '作者：张三\n\n今天分享一本好书。')

    def test_blocked_item_does_not_block_ready_save(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            output = root / 'notes'
            body = root / 'body.md'
            article = extract('<h1 id="activity-name">阅读分享</h1><div id="js_content">今天分享一本好书。</div>')
            body.write_text(article.pop('body'), encoding='utf-8')
            ready = {**article, 'index': '01', 'status': 'ready', 'body_path': str(body),
                     'source_title': '阅读分享', 'account': '读书号', 'published_at': '2026-11-12',
                     'canonical_url': 'https://mp.weixin.qq.com/s/fixture',
                     'input_url': 'https://mp.weixin.qq.com/s/fixture'}
            manifest = root / 'manifest.json'
            decisions = root / 'decisions.json'
            collect.write_json(manifest, {'vault_root': str(output), 'output_dir': str(output),
                                         'items': [ready, {'index': '02', 'status': 'needs_chrome'}]})
            collect.write_json(decisions, {'items': [{'index': '01', 'tags': ['阅读']}]})
            args = argparse.Namespace(manifest=manifest, vault_root=None,
                                      decisions=decisions, feedback_out=None)
            with contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(collect.finish_command(args), 2)
            result = collect.load_json(manifest)
            self.assertEqual(result['status'], 'partial')
            self.assertEqual(result['items'][1], {'index': '02', 'status': 'needs_chrome'})
            self.assertEqual(list(output.glob('*.md')), [output / '26.11.12-阅读分享.md'])
            self.assertEqual(Path(result['items'][0]['output_path']).read_text(encoding='utf-8'),
                             collect.note_text(ready, {'tags': ['阅读']}))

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
            self.assertEqual(collect.finish_command(args), 0)
            items = collect.load_json(args.manifest)['items']
            self.assertEqual(len({i['output_path'] for i in items}), 2)
            for item, url in zip(items, urls):
                self.assertEqual(item['validation']['status'], 'passed')
                self.assertIn(url, Path(item['output_path']).read_text(encoding='utf-8'))


if __name__ == '__main__':
    unittest.main()
