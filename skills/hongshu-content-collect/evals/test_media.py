"""Offline media cases do not certify external model accuracy."""
from pathlib import Path
import json
import subprocess
import sys
import tempfile
import time
import unittest

from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import media_common as media
from media_common import merge_transcript


class MediaCases(unittest.TestCase):
    def test_unauthenticated_403_allows_route_b(self):
        from douyin_collect import prepare_one

        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source = root / "source.json"
            media.write_json(source, {"url": "https://www.douyin.com/video/1000000000000000001",
                                      "output_dir": str(root / "out"), "title": "示例",
                                      "videos": [{"src": "https://test.douyinvod.com/video/tos/example"}]})

            def curl(argv, **kwargs):
                self.assertIn("--fail-with-body", argv)
                self.assertEqual(argv[argv.index("-w") + 1], "%{http_code}")
                Path(argv[argv.index("-o") + 1]).write_bytes(body)
                return subprocess.CompletedProcess(argv, 22, "403", "curl: (22) The requested URL returned error: 403")

            with patch("media_common.subprocess.run", curl), patch("media_common.executable", return_value="curl"):
                body = b"login required"
                denied = prepare_one(source, work_dir=root / "denied")
                self.assertEqual(denied["status"], "blocked")
                self.assertTrue(denied["acquisition"]["blocked"])
                body = b"403 Forbidden"
                result = prepare_one(source, work_dir=root / "work")
            self.assertEqual((result["status"], result["route"]), ("needs_media", "B"))
            self.assertTrue(Path(result["media_script"]).is_file())
            state = media.acquisition(result["manifest"], "begin", route="B")["acquisition"]
            self.assertEqual([(a["route"], a["outcome"]) for a in state["attempts"]],
                             [("A", "failed"), ("B", "pending")])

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

    def test_finalize_blocks_unpunctuated_wall_of_text(self):
        from douyin_collect import finalize

        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            manifest = root / "manifest.json"
            reviewed = root / "reviewed.txt"
            clauses = [
                f"第{i}步先梳理团队当前卡住的核心流程并明确责任边界与交接节点，"
                for i in range(1, 16)
            ]
            reviewed.write_text("".join(clauses), encoding="utf-8")
            manifest.write_text(
                json.dumps(
                    {
                        "id": "7455642467472395558",
                        "url": "https://www.douyin.com/video/7455642467472395558",
                        "title": "如何搞定不配合的同事？",
                        "published": "2025-01-03",
                        "author": "夏鹏",
                        "like_count": "26.1万",
                        "content_type": "视频",
                        "tags": ["职场沟通"],
                        "started_at_epoch": time.time(),
                        "timings": {"prepare_total": 0},
                    },
                    ensure_ascii=False,
                ),
                encoding="utf-8",
            )
            with self.assertRaisesRegex(ValueError, "无句末标点"):
                finalize(manifest, reviewed, root / "notes")

    def test_finalize_blocks_severe_truncation_summary(self):
        from douyin_collect import finalize

        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            draft = root / "draft.txt"
            sentences = [
                f"第{i}点原因在于执行过程中缺乏清晰的阶段里程碑与复盘机制，导致成员对结果预期不一致。"
                for i in range(1, 10)
            ]
            draft.write_text("".join(sentences), encoding="utf-8")
            reviewed = root / "reviewed.txt"
            reviewed.write_text("团队执行力上不去主要是目标不清。", encoding="utf-8")
            manifest = root / "manifest.json"
            manifest.write_text(
                json.dumps(
                    {
                        "id": "7455642467472395559",
                        "url": "https://www.douyin.com/video/7455642467472395559",
                        "title": "为什么团队执行力上不去",
                        "published": "2025-01-04",
                        "author": "夏鹏",
                        "like_count": "1.2万",
                        "content_type": "视频",
                        "tags": ["团队管理"],
                        "draft": str(draft),
                        "started_at_epoch": time.time(),
                        "timings": {"prepare_total": 0},
                    },
                    ensure_ascii=False,
                ),
                encoding="utf-8",
            )
            with self.assertRaisesRegex(ValueError, "疑似实质删段"):
                finalize(manifest, reviewed, root / "notes")

    def test_three_speakers_word_alignment(self):
        asr = {
            "text": "甲乙丙",
            "segments": [
                {
                    "start": 0,
                    "end": 3,
                    "text": "甲乙丙",
                    "words": [{"start": i, "end": i + 1, "word": word} for i, word in enumerate("甲乙丙")],
                }
            ],
        }
        rows = [{"start": i, "end": i + 1, "speaker": str(i)} for i in range(3)]
        body, count = merge_transcript(asr, rows, 3)
        self.assertEqual(count, 3)
        self.assertEqual(body, "说话人1：甲\n\n说话人2：乙\n\n说话人3：丙")


if __name__ == "__main__":
    unittest.main()
