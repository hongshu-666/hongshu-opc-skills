"""Five independent checks. Run with the picture and local illustration environment."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT/'scripts'))
import render as r
import skill_tools as tools


class Checks(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name).resolve()
        self.file = self.home/'input.json'

    def save(self, name, obj):
        path = self.home/name
        path.write_text(json.dumps(obj, ensure_ascii=False), encoding='utf-8')
        return str(path)

    def test_T1_reject_cross_layout(self):
        self.save('制作记录.json', {'mode':'备忘录'})
        self.save(self.file, dict(mode='刊物',reuse_body=['02.png'],cover='new.png'))
        with self.assertRaisesRegex(ValueError, '跨版式'):
            r.prepare_spec(self.file)

    def test_T2_restored_pixels_preserve_lock(self):
        def replace(color):
            im = r.Image.new('RGB', (2160,2880),color)
            src = self.home/'cover.png'
            im.save(src)
            box = [0,1600,2160,2880]
            digest = tools.sha(src.read_bytes())
            page = dict(kind='cover',physical_page=1,file=str(src),photo_box=box,
                        pixels=list(im.size),file_sha256=digest,cover_file_sha256=digest,
                        cover_rgb_sha256=tools.sha(im.crop(box).tobytes()))
            self.save('record.json', dict(mode='刊物',cover_origin='ai_image',
                                          cover=str(src),result=dict(pages=[page])))
        replace('grey')
        text = '溪水从山间穿过，流向山脚的农田。'
        self.save(self.file, dict(mode='刊物',reuse_record='record.json',personal_config='config.json',
                  title='山间',title_lines=['山间'],theme='山间',version='样稿',footer='@读者',
                  source_text=text,blocks=[dict(text=text,marks=['溪水从山间穿过'])]))
        r.render(self.file, self.home/'preview',preview=True)
        paths = r._cover_cache_paths(self.file)
        before = [p.read_bytes() for p in paths]
        replace('navy')
        with self.assertRaisesRegex(ValueError, '预览锁'):
            r.render(self.file, self.home/'output')
        self.assertEqual(before, [p.read_bytes() for p in paths])

    def test_T3_fake_chinese_fonts(self):
        paths = [Path('/System/Library/Fonts/Supplemental/Arial.ttf'),r.WIN_FONTS/'arial.ttf',
                 Path('/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf')]
        latin = next((p for p in paths if p.is_file()), None)
        if not latin:
            self.skipTest('需要本机 Arial 或 DejaVu Sans 字体')
        for name in tools.FONTS:
            shutil.copyfile(latin,self.home/name)
        found = r.discover_fonts(self.home, [], self.home, self.home)
        report = r.env_check(fonts=found,user_fonts=self.home)
        self.assertFalse(report['ready'] or report['chinese_trial_ok'])
        self.assertEqual(len(report['font_trial_errors']),len(tools.FONTS))

    def test_T4_reject_zero_lane_before_sampling(self):
        from art import Drybrush
        brush = Drybrush(128,128)
        shape = brush.poly([(10,10),(90,10),(30,90)])
        with patch('art.drybrush._rot',side_effect=AssertionError('已进入采样')):
            with self.assertRaisesRegex(ValueError, 'lane'):
                brush.slab(shape,'ink',lane=0)

    def test_T5_cold_student_info(self):
        root = self.home/tools.NAME
        shutil.copytree(ROOT/'assets/examples',root/'assets/examples')
        entry = (ROOT/'SKILL.md').read_text(encoding='utf-8').replace('edition: "personal"','edition: "student"')
        (root/'SKILL.md').write_text(entry,encoding='utf-8')
        (root/'scripts').mkdir()
        app = root/'scripts/skill_tools.py'
        shutil.copyfile(ROOT/'scripts/skill_tools.py',app)
        raw = subprocess.check_output([sys.executable,'-I','-S','-B',str(app),'--info','--offline'],
                 env=dict(os.environ, HOME=str(self.home), USERPROFILE=str(self.home)))
        info = json.loads(raw)
        self.assertEqual((info['edition'],info['articles'],info['gallery_count']),('student',0,0))
        for row in info['styles']:
            self.assertTrue(Path(row.pop('preview')).resolve().is_relative_to(root))
        self.assertEqual(info.pop('version'),tools.metadata(ROOT)['version'])
        self.assertNotRegex(json.dumps(info,ensure_ascii=False),r'(?<!\d)\d{3}(?!\d)|[/\\]Users[/\\]|/home/')
        self.assertNotIn(str(Path.home()),json.dumps(info,ensure_ascii=False))


if __name__ == '__main__':
    unittest.main()
