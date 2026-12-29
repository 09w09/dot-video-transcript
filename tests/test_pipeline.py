"""Routing tests with controlled downloader responses and optional real speech."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

SCRIPTS=Path(__file__).resolve().parents[1]/"video-transcript/scripts"
sys.path.insert(0,str(SCRIPTS))
from pipeline import Pipeline, Document, select_track
from subtitles import Cue, Failure

class Routing(unittest.TestCase):
    def test_multiline_error_retains_download_details_and_redacts_urls(self):
        with tempfile.TemporaryDirectory() as tmp:
            p=Pipeline(tmp,"auto",Path(tmp)/"model",False,lambda _:None)
            message="ERROR: \n[download] Got error: 1024 bytes read, 2584951 more expected. Giving up after 1 retries\nhttps://example.com/signed?token=private"
            code="import sys; sys.stderr.write("+repr(message)+"); sys.exit(1)"
            with patch("pipeline.tool",return_value=sys.executable):
                with self.assertRaises(Failure) as caught:
                    p.run("fixture",["-c",code])
            error=str(caught.exception)
            self.assertIn("ERROR:",error)
            self.assertIn("1024 bytes read, 2584951 more expected",error)
            self.assertIn("[链接]",error)
            self.assertNotIn("token=private",error)
    def test_bounded_download_retries(self):
        with tempfile.TemporaryDirectory() as tmp:
            t=Path(tmp); model=t/"model.bin"; model.write_bytes(b"lmggfixture")
            p=Pipeline(t,"auto",model,False,lambda _:None)
            def run(name,args,timeout=None):
                self.assertEqual(args[args.index("--retries")+1],"4")
                self.assertEqual(args[args.index("--fragment-retries")+1],"4")
                self.assertIn("http:exp=1:8",args)
                self.assertIn("fragment:exp=1:8",args)
                self.assertIn("--abort-on-unavailable-fragments",args)
                self.assertEqual(timeout,600)
                raise Failure("fixture: exhausted retries")
            with patch.object(p,"run",side_effect=run),patch("pipeline.tool",return_value="fixture"):
                with self.assertRaisesRegex(Failure,"exhausted retries"):
                    p.online("https://www.bilibili.com/video/BV1aBC23De45",True)
    def test_track(self):
        meta={"subtitles":{"danmaku":[{"ext":"xml"}],"zh":[{"ext":"srt"}]},"automatic_captions":{"en-orig":[{"ext":"vtt"}],"zh":[{"ext":"vtt"}]}}
        self.assertEqual(select_track(meta,"auto"),("en-orig",True))
        self.assertEqual(select_track(meta,"zh"),("zh",False))
    def test_online_routes(self):
        with tempfile.TemporaryDirectory() as tmp:
            t=Path(tmp); model=t/"model.bin"; model.write_bytes(b"lmggfixture")
            p=Pipeline(t,"zh",model,False,lambda _:None)
            calls=[]
            def run(name,args,timeout=None):
                self.assertEqual(name,"yt-dlp")
                self.assertIn("--no-cookies",args); self.assertIn("--no-cookies-from-browser",args); self.assertIn("--ignore-config",args); self.assertNotIn("--proxy",args)
                out=t/"meta.json"
                if "--simulate" in args:
                    calls.append("meta"); out.write_text(json.dumps({"title":"fixture","duration":30,"subtitles":{"danmaku":[{"ext":"xml"}]}}))
                else:
                    calls.append("direct" if "--no-simulate" in args else "audio"); (t/"clip.wav").write_bytes(b"fixture")
                    out.write_text('{"title":"fixture","duration":30}')
                return out
            def transcribe(inp,title,online=False,duration=None):
                self.assertEqual(inp,t/"clip.wav")
                return Document(title,"Whisper",[Cue(1,0,1,"fixture")],duration,1,inp)
            with patch.object(p,"run",side_effect=run),patch.object(p,"transcribe",side_effect=transcribe),patch("pipeline.tool",return_value="fixture"):
                self.assertEqual(p.online("https://www.bilibili.com/video/BV1aBC23De45",False).duration,30)
                self.assertEqual(calls,["meta","audio"])
                calls.clear()
                self.assertEqual(p.online("https://www.bilibili.com/video/BV1aBC23De45",True).decoded,1)
                self.assertEqual(calls,["direct"])
    def test_douyin_redirect_rejects_foreign(self):
        from subtitles import resolve_short
        from urllib.error import HTTPError
        from email.message import Message
        for target,expected in [("https://www.iesdouyin.com/share/video/7722064203745479972","https://www.douyin.com/video/7722064203745479972"),("https://evil.example/video/7722064203745479972",None)]:
            headers=Message(); headers["Location"]=target
            with patch("subtitles.build_opener") as opener:
                opener.return_value.open.side_effect=HTTPError("https://v.douyin.com/test/",302,"redirect",headers,None)
                if expected: self.assertEqual(resolve_short("https://v.douyin.com/test/"),expected)
                else:
                    with self.assertRaises(Failure): resolve_short("https://v.douyin.com/test/")
    @unittest.skipUnless(os.environ.get("VIDEO_TRANSCRIPT_TEST_AUDIO"),"real media fixture not configured")
    def test_real_audio(self):
        source=Path(os.environ["VIDEO_TRANSCRIPT_TEST_AUDIO"]).resolve()
        with tempfile.TemporaryDirectory() as tmp:
            cmd=[sys.executable,str(SCRIPTS/"read_video.py"),"--file",str(source),"--lang","en","--output",tmp]
            p=subprocess.run(cmd,capture_output=True,encoding="utf-8",timeout=90)
            self.assertEqual(p.returncode,0,p.stderr)
            data=json.loads(p.stdout)
            for k in ("txt","md","srt","audio"): self.assertGreater(Path(data[k]).stat().st_size,0)
            self.assertIn("country",Path(data["txt"]).read_text(encoding="utf-8").lower())
            self.assertGreater(data["segments"],0)
            self.assertAlmostEqual(data["mediaSeconds"],11,delta=1)
            hit=json.loads(subprocess.check_output(cmd+["--offline"],encoding="utf-8"))
            self.assertTrue(hit["cached"])
