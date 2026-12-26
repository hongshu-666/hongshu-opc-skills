"""Five isolated regression cases. No model or personal cache needed."""
import json
import os
import platform
import runpy
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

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
        self.assertEqual((vtt[0]["end_ms"],txt[0]["end_ms"]),(72000,72000))
        self.assertFalse(vtt[0]["estimated_end"])
        self.assertTrue(txt[0]["estimated_end"])
        self.assertFalse(txt[1]["end_known"])

    def test_backwards(self):
        for first,t in (("00:10","00:02"),("01:05:10","[00:00]")):
            with self.assertRaisesRegex(ValueError,"时间倒退"):
                self.cues("a.txt",f"{first} 示例\n{t} 后文")

    def test_window_coverage(self):
        rows = windows(self.cues("a.md","00:10-00:12 前句\n00:12-00:30 跨窗句"),"00:30")["windows"]
        self.assertEqual([r["coverage"] for r in rows[3:6]],["uncovered","partial","full"])
        self.assertEqual([r["cues"] for r in rows[3:6]],[[],[1,2],[2]])

    def test_reuse_preserves_independent_shared_proof(self):
        home = str(self.root)
        with patch.dict(os.environ, {"HOME":home, "USERPROFILE":home}, clear=True), \
                patch.object(platform, "system", return_value="Windows"), \
                patch.object(platform, "machine", return_value="AMD64"), \
                patch("subprocess.run", return_value=SimpleNamespace(returncode=0)):
            env = SimpleNamespace(**runpy.run_path(str(Path(__file__).with_name("asr_env.py"))))
            env.SHARED_ASR.parent.mkdir(parents=True)
            for name, dest in (("A", env.LOCAL), ("B", env.SHARED_ASR)):
                root = self.root / name
                for file in ("py", "vad", "ffmpeg", "ffprobe", *env.ONNX_FILES):
                    path = root / file
                    path.parent.mkdir(parents=True, exist_ok=True)
                    path.write_bytes(b"x")
                rt = dict(model=root, aux=root/"vad", asr_python=str(root/"py"),
                          os="Windows", arch="amd64", backend="sherpa-onnx")
                tools = {k:str(root/k) for k in ("ffmpeg", "ffprobe")}
                proof = env.asr_payload(rt, tools, dict(passed=True, text="环境测试通过"))
                if name == "B":
                    proof["diarization"] = {"model_path":str(root)}
                dest.write_text(json.dumps(proof), encoding="utf-8")
            before = env.SHARED_ASR.read_bytes()
            info = env.environment(SimpleNamespace(action="mark-ready", reuse_asr=True))
            self.assertEqual(info["model_path"], str((self.root/"A").resolve()))
            self.assertEqual(info["status"], "full_ready")
            self.assertEqual(env.SHARED_ASR.read_bytes(), before)


if __name__=="__main__":
    unittest.main()
