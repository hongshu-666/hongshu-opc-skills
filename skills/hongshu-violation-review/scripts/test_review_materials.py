"""Five isolated regression cases. No model or personal cache needed."""
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import asr_env as env
from review_materials import read_cues, windows


class Review(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)

    def cues(self, name, text):
        path = self.root / name
        path.write_text(text,encoding="utf-8")
        return read_cues(path)

    def test_countdown_source(self):
        timing = "00:15:50,000 --> 00:16:05,000"
        cues = self.cues("a.srt",f"1\n{timing}\n示例")
        row = windows(cues,"1100")["full_transcript"][0]
        self.assertEqual(row["distance_label"],"2分30秒—2分15秒")
        self.assertEqual(row["timing"],timing)
        self.assertNotIn("distance_label",cues[0])

    def test_time_formats(self):
        vtt = self.cues("a.vtt","WEBVTT\n\n01:10.000 --> 01:12.000\n文字")
        txt = self.cues("a.txt","[00:01:10] 文字\n00:01:12 说话人：内容")
        self.assertEqual(vtt[0]["end_ms"],txt[0]["end_ms"])
        self.assertFalse(vtt[0]["estimated_end"])
        self.assertTrue(txt[0]["estimated_end"])
        self.assertFalse(txt[1]["end_known"])
        self.assertEqual(windows(txt,"01:20")["cutoff_ms"],80000)

    def test_backwards(self):
        for t in ("00:02","00:00"):
            with self.assertRaisesRegex(ValueError,"时间倒退"):
                self.cues("a.txt",f"00:10 示例\n{t} 后文")

    def test_window_coverage(self):
        rows = windows(self.cues("a.md","00:10-00:30 片段"),"00:30")["windows"]
        self.assertEqual([r["coverage"] for r in rows[3:6]],["uncovered","partial","full"])
        self.assertEqual(rows[4]["cues"],rows[5]["cues"])
        self.assertTrue(rows[5]["cues"])

    def test_shared_asr_reuse(self):
        model = self.root / "model"
        for name in env.ONNX_FILES:
            p = model / name
            p.parent.mkdir(exist_ok=True, parents=True)
            p.write_bytes(b"x")
        aux, py, ff, fp = (self.root / n for n in ("vad", "py", "ffmpeg", "ffprobe"))
        for f in (aux, py, ff, fp):
            f.write_bytes(b"x")
        rt = dict(model=model.resolve(), aux=aux.resolve(), backend="sherpa-onnx", os="Windows",
                  arch="amd64", asr_python=str(py))
        shared_root = self.root / "hongshu-shared"
        shared_asr = shared_root / "state/asr-ready.json"
        local = shared_root / "state/hongshu-violation-review.json"
        legacy = self.root / "reach-tools/env-ready.json"
        shared_asr.parent.mkdir(parents=True)
        legacy.parent.mkdir(parents=True)
        shared_asr.write_text(json.dumps(dict(
            schema_version=1, os="Windows", arch="amd64", backend="sherpa-onnx",
            asr_python=str(py), model_path=str(model.resolve()), aligner_or_vad_path=str(aux.resolve()),
            ffmpeg=str(ff), ffprobe=str(fp), asr_smoke_verified=True,
            asr_smoke=dict(passed=True, text="ok"), updated_at="2026-12-15T00:00:00Z",
        )), encoding="utf-8")
        legacy.write_text("{}", encoding="utf-8")
        before = legacy.read_bytes()
        with patch.multiple(env, SHARED_ROOT=shared_root, SHARED_ASR=shared_asr, LOCAL=local,
                            LEGACY_LOCAL=self.root / "none.json", LEGACY_SHARED=legacy), \
                patch.object(env, "runtime", return_value=rt), \
                patch.object(env, "binaries", return_value=dict(ffmpeg=str(ff), ffprobe=str(fp))):
            self.assertEqual(env.status()["status"], "reuse_ready")
            aux.unlink()
            self.assertEqual(env.status()["status"], "text_ready")
            self.assertFalse(local.exists())
            self.assertEqual(legacy.read_bytes(), before)


if __name__=="__main__":
    unittest.main()
