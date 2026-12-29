"""Offline media cases do not certify external model accuracy."""
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import media_common as media
from douyin_collect import finalize, prepare_one


class MediaCases(unittest.TestCase):
    def test_denied_403_blocks_without_route_b(self):
        def curl(argv, **kwargs):
            Path(argv[argv.index("-o") + 1]).write_bytes(b"login required")
            return subprocess.CompletedProcess(argv, 22, "403", "curl: (22) The requested URL returned error: 403")

        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source = root / "source.json"
            media.write_json(source, {"url": "https://www.douyin.com/video/1000000000000000001",
                                      "output_dir": str(root / "out"), "title": "示例",
                                      "videos": [{"src": "https://test.douyinvod.com/video/tos/example"}]})
            with patch.object(media.subprocess, "run", curl), patch.object(media, "executable", return_value="curl"):
                result = prepare_one(source, work_dir=root / "work")
            self.assertEqual(result["status"], "blocked")
            self.assertNotEqual(result.get("route"), "B")

    def test_cleanup_stops_at_changed_note(self):
        with tempfile.TemporaryDirectory() as directory:
            work = Path(directory).resolve()
            note, video = work / "note.md", work / "media.mp4"
            video.write_bytes(b"video")
            note.write_text("old", encoding="utf-8")
            page = work / "visual/abcdef123456-1.jpg"
            page.parent.mkdir()
            page.write_bytes(b"example")
            path = work / "manifest.json"
            rel = page.relative_to(work).as_posix()
            data = dict(url="https://www.douyin.com/video/1000000000000000001", output=str(note),
                        output_sha256=media._sha256(note), media=str(video),
                        acquisition=dict(attempts=[dict(outcome="success", download_sig=media.media_signature(video))]),
                        visual=dict(files={rel: media._sha256(page)}, pages={rel: {}}))
            media.write_json(path, data)
            digest = media._sha256

            def audited(*args, audited):
                audited[path] = data
                return dict(media_hold=[], issues={})

            def changed(file):
                if file == page:
                    note.write_text("changed", encoding="utf-8")
                return digest(file)

            with patch.object(media, "audit_batch", audited), patch.object(media, "_sha256", changed), patch.object(media, "_trash") as trash:
                report = media.cleanup_batch(work, True)
            self.assertEqual(report["files"], [])
            self.assertTrue(report["media_hold"])
            trash.assert_not_called()

    def test_finalize_blocks_severe_truncation_summary(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            draft, reviewed, manifest = root / "draft.txt", root / "reviewed.txt", root / "manifest.json"
            sentences = (f"第{i}点原因在于执行过程中缺乏清晰的阶段里程碑与复盘机制，导致成员对结果预期不一致。" for i in range(1, 10))
            draft.write_text("".join(sentences), encoding="utf-8")
            reviewed.write_text("团队执行力上不去主要是目标不清。", encoding="utf-8")
            media.write_json(manifest, dict(id="7455642467472395559", title="执行力",
                url="https://www.douyin.com/video/7455642467472395559", content_type="视频",
                tags=["团队管理"], draft=str(draft)))
            with self.assertRaisesRegex(ValueError, "疑似实质删段"):
                finalize(manifest, reviewed, root / "notes")


if __name__ == "__main__":
    unittest.main()
