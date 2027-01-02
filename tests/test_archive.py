"""Archive routing without requiring FFmpeg or ffprobe."""
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"video-transcript/scripts"))
from pipeline import Pipeline
from subtitles import Failure


class Archive(unittest.TestCase):
    def test_optional_audio_key(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            pipeline=Pipeline(root,"auto",root/"model",False,lambda _:None)
            audio=root/"sample.m4a"
            out=root/"ffprobe.out"
            key="sha256:"+"a"*64
            out.write_text(key+"\n",encoding="utf-8")
            with patch.object(pipeline,"run",return_value=out) as run:
                self.assertEqual(pipeline.audio_key(audio),key)
                name,args=run.call_args.args
                self.assertEqual(name,"ffprobe")
                self.assertEqual(args[args.index("-protocol_whitelist")+1],"file")
                self.assertEqual(args[args.index("-i")+1],audio)
                self.assertIn("format_tags=comment",args)
                out.write_bytes(b"")
                self.assertIsNone(pipeline.audio_key(audio))
                run.side_effect=Failure("missing ffprobe")
                self.assertIsNone(pipeline.audio_key(audio))

    def test_first_audio_stream_and_fallbacks(self):
        key="https://www.bilibili.com/video/BV1aBC23De45?p=2"
        cases=[
            (".m4a",None,["copy"]),
            (".MP4",b"aac\r\n",["probe","copy"]),
            (".mkv",b"opus\n",["probe","aac"]),
            (".mov",None,["probe","aac"]),
            (".mp4",b"aac\n",["probe","copy","aac"]),
        ]
        for ext,codec,expected in cases:
            with self.subTest(ext=ext,expected=expected),tempfile.TemporaryDirectory() as tmp:
                root=Path(tmp)
                src=root/("source"+ext)
                dest=root/"audio.m4a"
                calls=[]
                def run(name,args,timeout=None):
                    self.assertEqual(args[args.index("-protocol_whitelist")+1],"file")
                    self.assertEqual(args[args.index("-i")+1],src)
                    if name=="ffprobe":
                        self.assertEqual(args[args.index("-select_streams")+1],"a:0")
                        calls.append("probe")
                        if codec is None: raise Failure("missing ffprobe")
                        probe=root/"probe"
                        probe.write_bytes(codec)
                        return probe
                    self.assertEqual(name,"ffmpeg")
                    self.assertEqual(args[args.index("-map")+1],"0:a:0")
                    self.assertEqual(args[args.index("-metadata")+1],"comment="+key)
                    self.assertFalse(dest.exists())
                    calls.append(args[args.index("-c:a")+1])
                    if calls[-1]=="copy" and expected[-1]=="aac":
                        dest.write_bytes(b"partial")
                        raise Failure("remux failed")
                pipeline=Pipeline(root,"auto",root/"model",False,lambda _:None)
                with patch.object(pipeline,"run",side_effect=run):
                    pipeline.archive(src,dest,key)
                self.assertEqual(calls,expected)
