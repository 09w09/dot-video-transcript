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
    def test_first_audio_stream_and_fallbacks(self):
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
                    self.assertFalse(dest.exists())
                    calls.append(args[args.index("-c:a")+1])
                    if calls[-1]=="copy" and expected[-1]=="aac":
                        dest.write_bytes(b"partial")
                        raise Failure("remux failed")
                pipeline=Pipeline(root,"auto",root/"model",False,lambda _:None)
                with patch.object(pipeline,"run",side_effect=run):
                    pipeline.archive(src,dest)
                self.assertEqual(calls,expected)
